import { readFile, writeFile } from 'node:fs/promises';
import {
  average, configured, devCacheDirectory, frozenTextHash, leakGroup, loadCore, maxOverlapping, measureRow, median, modelPath,
  nativeBackend, negativeGroup, overrunGroup, prepare, protocol, readLabels, replay, sha256, summarize
} from './release-replay.mjs';

const devRoot='fixtures/dev';
const transient=['scream','gunshot','explosion','glass_break'];
const calibrationPath='packages/engine/src/calibration.json';
function nextNumber(x) {
  if (x===0) return Number.MIN_VALUE;
  const bytes=new DataView(new ArrayBuffer(8));
  bytes.setFloat64(0,x);
  bytes.setBigUint64(0,bytes.getBigUint64(0)+1n);
  return bytes.getFloat64(0);
}
function compare(a,b) {
  for (let i=0;i<a.length;i++) {
    if (a[i]!==b[i]) return a[i]<b[i] ? -1 : 1;
  }
  return 0;
}
function lowerBound(scores, x) {
  let lo=0, hi=scores.length;
  while (lo<hi) {
    const m=(lo+hi)>>>1;
    if (scores[m]<x) lo=m+1; else hi=m;
  }
  return lo;
}

function calibrateClass(core, id, rows, base) {
  const pos=rows.filter(r=>r.id===id).map(maxOverlapping);
  const negatives=rows.filter(r=>r.id==='negative');
  const negMs=negatives.reduce((n,r)=>n+r.durationMs,0);
  const keyScores=new Set(pos.filter(Number.isFinite));
  const memo=negatives.map(row=>{
    const scores=[...new Set(row.detections.map(d=>d.scores[id]))].sort((a,b)=>a-b);
    for (const s of scores) keyScores.add(s);
    return {row,scores,counts:new Map()};
  });
  // >= makes score equality a hit. The next representable double marks the
  // least restrictive cutoff in the next decision regime.
  const cutoffs=new Set([protocol.medMin,0.05,0.90,protocol.medMax]);
  for (const score of keyScores) {
    if (score>=protocol.medMin && score<=protocol.medMax) cutoffs.add(score);
    const after=nextNumber(score);
    if (after>=protocol.medMin && after<=protocol.medMax) cutoffs.add(after);
  }
  const curve=[];
  let best=null, rank=null;
  for (const threshold of [...cutoffs].sort((a,b)=>a-b)) {
    const cfg=configured(core,[id],false,base);
    cfg.rules[id].threshold=threshold;
    let episodes=0;
    for (const {row,scores,counts} of memo) {
      const regime=lowerBound(scores,threshold);
      if (!counts.has(regime)) counts.set(regime,replay(core,row,cfg).episodes);
      episodes+=counts.get(regime);
    }
    const hits=pos.filter(s=>s>=threshold).length;
    const per10min=episodes*600000/negMs, feasible=per10min<=protocol.maxClassFalsePer10Min;
    curve.push({threshold,hits,episodes,per10min,feasible});
    if (!feasible) continue;
    const quality=[-hits,episodes,threshold>=0.05 && threshold<=0.90 ? 0 : 1,threshold];
    if (best===null || compare(quality,rank)<0) {
      best={threshold,hits,positiveClips:pos.length,recall:hits/pos.length,episodes,per10min,negativeMs:negMs};
      rank=quality;
    }
  }
  if (!best) throw Error('No feasible Med operating point on dev for '+id);
  return {selected:best,curve};
}

function guardSearch(core, rows, params) {
  const neg=rows.filter(r=>r.id==='negative'), pos=rows.filter(r=>transient.includes(r.id));
  const grid=protocol.guardGrid, trials=[];
  let best=null, rank=null;
  for (const [i,riseDb] of grid.riseDb.entries()) {
    for (const [j,hfRatio] of grid.hfRatio.entries()) {
      for (const [k,minDbfs] of grid.minDbfs.entries()) {
        const candidate={...params,riseDb,hfRatio,minDbfs};
        const cfg=configured(core,core.CLASS_IDS,true,candidate);
        const n=negativeGroup(neg.map(r=>({...replay(core,r,cfg),durationMs:r.durationMs})));
        const g=leakGroup(pos.map(r=>replay(core,r,configured(core,[r.id],true,candidate))));
        const trial={riseDb,hfRatio,minDbfs,A3:n,A4:g};
        trials.push(trial);
        const feasible=n.per10min<=2;
        const distance=i+Math.abs(j-1)+Math.abs(k-1);
        const quality=[feasible?0:1,feasible?0:n.episodes,-g.within150,g.medianAllMs??Infinity,n.episodes,distance];
        if (best===null || compare(quality,rank)<0) {
          best=trial;
          rank=quality;
        }
      }
    }
  }
  return {selected:best,trials};
}

async function main() {
  if (process.argv.length!==2) throw Error('Dev calibration takes no paths or split arguments');
  const old=await loadCore(true), core=await loadCore();
  if (old.HOP_SAMPLES!==4000 || core.HOP_SAMPLES!==1600 || core.WINDOW_SAMPLES!==15600) throw Error('Unexpected detector cadence');
  const model=sha256(await readFile(modelPath));
  const cache=await devCacheDirectory();
  const labels=await readLabels(devRoot,core.CLASS_IDS), all=[];
  for (const id of core.CLASS_IDS) if (labels.rows.filter(r=>r.id===id).length<10) throw Error('Need at least ten dev positives for '+id);
  const backend=nativeBackend();
  try {
    for (const label of labels.rows) all.push(await prepare(devRoot,label,core,backend,old,cache));
    backend.close();
  } catch (error) { backend.abort(); throw error; }
  const positive=all.filter(r=>r.id!=='negative');
  const negMs=all.filter(r=>r.id==='negative').reduce((sum,r)=>sum+r.durationMs,0);
  if (negMs<1200000) throw Error('Dev negatives must total at least twenty minutes');
  const legacy250=overrunGroup(positive.map(r=>replay(old,r,configured(old,[r.id],true),r.legacyDetections,true)));
  const hopOnly100=overrunGroup(positive.map(r=>replay(old,r,configured(old,[r.id],true),r.detections,true)));
  const params={med:Object.fromEntries(core.CLASS_IDS.map(id=>[id,0.45])),riseDb:12,hfRatio:0.35,minDbfs:-30,
    holdMs:250,detectionEndOffsetMs:hopOnly100.meanMs>700?500:0};
  const classSearch={};
  for (const id of core.CLASS_IDS) {
    classSearch[id]=calibrateClass(core,id,all,params);
    params.med[id]=classSearch[id].selected.threshold;
  }
  const guard=guardSearch(core,all,params);
  for (const key of ['riseDb','hfRatio','minDbfs']) params[key]=guard.selected[key];
  const uncompensated=overrunGroup(positive.map(r=>replay(core,r,configured(core,[r.id],true,{...params,detectionEndOffsetMs:0}))));
  const files=all.map(row=>measureRow(core,row,params));
  const metrics=summarize(core,files);
  const incursions=Object.fromEntries(core.CLASS_IDS.map(id=>[id,classSearch[id].selected]));
  const times=all.flatMap(r=>r.detections.map(d=>d.ms));
  const output={split:'dev',protocol:protocol.protocol,baselineCommit:protocol.baselineCommit,
    createdAt:new Date().toISOString(),labelsSha256:labels.hash,modelSha256:model,thresholdCalibration:incursions,config:params,
    selectedGuard:guard.selected,overrunComparison:{legacy250,hopOnly100,newPipelineBeforeCorrection:uncompensated,newPipelineAfterCorrection:metrics.overrun},
    metrics,inference:{windows:times.length,medianMs:median(times),meanMs:average(times)},files};
  await writeFile('eval/dev-results.json',JSON.stringify(output,null,2)+'\n');
  await writeFile('eval/calibration-search.json',JSON.stringify({protocol,classSearch,guard},null,2)+'\n');
  await writeFile(calibrationPath,JSON.stringify(params,null,2)+'\n');
  const frozen={protocol:protocol.protocol,baselineCommit:protocol.baselineCommit,
    devLabelsSha256:labels.hash,modelSha256:model,devAudioFingerprint:sha256(Buffer.from(all.map(r=>r.sha256).join('\n'))),
    frozenHashMode:'SHA-256 over UTF-8 with LF line endings',frozenFiles:{}};
  for (const p of ['tools/eval/release-protocol.json','tools/eval/release-replay.mjs','tools/eval/run.mjs','tools/eval/calibrate.mjs',
                    calibrationPath,'eval/dev-results.json','eval/calibration-search.json']) frozen.frozenFiles[p]=frozenTextHash(await readFile(p));
  await writeFile('eval/calibration.freeze.json',JSON.stringify(frozen,null,2)+'\n');
  console.log(JSON.stringify({config:params,overruns:output.overrunComparison,dev:metrics},null,2));
}
await main();

