import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { execFileSync } from 'node:child_process';
import { configured, loadCore, nativeBackend, prepare, readLabels, replay, leakGroup, measureRow, summarize } from './release-replay.mjs';
import { BASELINE, devRows, trace } from './r3-dev-diagnose.mjs';

const core=await loadCore(), transient=core.TRANSIENT_IDS;
const rows=await devRows(core);
const negatives=rows.filter(r=>r.id==='negative');
const positives=rows.filter(r=>transient.includes(r.id));
const mixRoot='work/r3-dev-beds';
execFileSync(process.env.HUSH_PYTHON || 'python',['tools/eval/r3-dev-mix.py']);
const mixLabels=await readLabels(mixRoot,core.CLASS_IDS), backend=nativeBackend(), mixes=[];
try {
  for (const row of mixLabels.rows) mixes.push(await prepare(mixRoot,row,core,backend));
} finally {backend.close();}

function config(id, impact, attackMs) {
  const cfg=configured(core,id==='negative'?core.CLASS_IDS:[id],true);
  cfg.transientGuard.impact=impact;
  cfg.transientGuard.attackMs=attackMs;
  return cfg;
}
function negStats(impact,attackMs) {
  const measured=negatives.map(r=>trace(core,r,config(r.id,impact,attackMs)));
  const total=measured.reduce((sum,r)=>sum+r.durationMs,0);
  const episodes=measured.reduce((sum,r)=>sum+r.episodes,0);
  const duty=measured.reduce((sum,r)=>sum+r.quietMs,0)/total;
  return {episodes,per10min:episodes*600000/total,duty,maxClipDuty:Math.max(...measured.map(r=>r.quietMs/r.durationMs))};
}
function positiveStats(input,impact,attackMs) {
  const samples=input.map(r=>({id:r.id,...replay(core,r,config(r.id,impact,attackMs))}));
  return {pooled:leakGroup(samples),byClass:Object.fromEntries(transient.map(id=>[id,leakGroup(samples.filter(r=>r.id===id))]))};
}
function evaluate(impact,attackMs) {
  return {impact,attackMs,negative:negStats(impact,attackMs),clean:positiveStats(positives,impact,attackMs),
    mixed:positiveStats(mixes,impact,attackMs)};
}
function rank(trial) {
  const {clean,mixed,negative,impact}=trial;
  const maxClass=Math.max(clean.pooled.medianAllMs??Infinity,clean.byClass.gunshot.medianAllMs??Infinity,clean.byClass.explosion.medianAllMs??Infinity);
  const gateFailure=Number(maxClass>150 || negative.per10min>2 || negative.duty>.01);
  // Select a safety margin of <=3 episodes per 24 min if any candidate satisfies the timing objectives there.
  return [gateFailure,Number(negative.per10min>1.25),-(clean.pooled.within150+mixed.pooled.within150),
    -mixed.pooled.within150,negative.episodes,negative.duty,clean.pooled.medianAllMs??Infinity,-impact.riseDb,-impact.minDbfs];
}
function compare(a,b) {
  const left=rank(a),right=rank(b);
  for (let i=0;i<left.length;i++) if (left[i]!==right[i]) return left[i]<right[i]?-1:1;
  return 0;
}
const baseline=evaluate(undefined,15), attackOnly=evaluate(undefined,7);
const trials=[];
for (const minDbfs of [-18,-16,-14,-12,-10,-8]) {
  for (const riseDb of [6,9,12,15,18,21]) trials.push(evaluate({minDbfs,riseDb},7));
}
const selected=[...trials].sort(compare)[0];
await mkdir('eval/r3',{recursive:true});
const search={baseline,attackOnly,selected,trials,mixSources:JSON.parse(await readFile(mixRoot+'/mixes.json','utf8'))};
await writeFile('eval/r3/dev-search.json',JSON.stringify(search,null,2)+'\n');
console.log('baseline',JSON.stringify(baseline));console.log('selected',JSON.stringify(selected));
const calibration=JSON.parse(await readFile('packages/engine/src/calibration.json','utf8'));
if (calibration.impact.minDbfs!==selected.impact.minDbfs || calibration.impact.riseDb!==selected.impact.riseDb
    || calibration.transientAttackMs!==selected.attackMs) {
  throw new Error('Dev recommendation differs from the checked-in configuration. Production settings have not been modified.');
}
const files=rows.map(row=>measureRow(core,row,calibration));
const metrics=summarize(core,files);
const mixedFiles=mixes.map(row=>measureRow(core,row,calibration));
const evidence={split:'dev',baseline:BASELINE,config:calibration,metrics,
  negativeDuty:selected.negative,baselineNegativeDuty:baseline.negative,
  mixed:leakGroup(mixedFiles),mixedBaseline:baseline.mixed,files,mixedFiles};
await writeFile('eval/r3/dev-results.json',JSON.stringify(evidence,null,2)+'\n');
