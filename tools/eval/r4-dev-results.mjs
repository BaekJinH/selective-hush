import assert from 'node:assert/strict';
import {readFile,writeFile} from 'node:fs/promises';
import {average,loadCore,median} from './release-replay.mjs';
import {engineSourceHash} from './freeze-utils.mjs';
import {developmentRows,R3} from './r4-dev-data.mjs';
import {diagnosis} from './r4-dev-diagnose.mjs';

const baseline=JSON.parse(await readFile('eval/r4/dev-diagnosis.json','utf8'));
const core=await loadCore(), {rows,labelsHash}=await developmentRows(core);
assert.equal(labelsHash,baseline.labelsHash);
assert.equal(baseline.baseline,R3);
const measured=diagnosis(core,rows);
const paired=core.CLASS_IDS.map(id=>{
  const before=baseline.files.filter(f=>f.id===id),after=measured.files.filter(f=>f.id===id);
  const gains=[],lost=[],changed=[],advanced=[],delayed=[];
  for(let i=0;i<before.length;i++) {
    const old=before[i], current=after[i];
    assert.equal(old.sha256,current.sha256);
    assert.equal(old.windows,current.windows);
    assert.equal(old.maxScore,current.maxScore);
    if(old.detected!==current.detected) changed.push(current.file);
    if(old.leakMs===null && current.leakMs!==null) gains.push(current.file);
    if(old.leakMs!==null && current.leakMs===null) lost.push(current.file);
    if(old.leakMs!==null && current.leakMs!==null) {
      if(current.leakMs<old.leakMs)advanced.push(current.file);
      if(current.leakMs>old.leakMs)delayed.push(current.file);
    }
  }
  const coverage=g=>({endpoint:g.filter(f=>f.leakMs!==null).length,anyWet:g.filter(f=>f.realized.msReduced>0).length,
    meanFractionAtTarget:average(g.map(f=>f.realized.fractionAtTarget)),medianFractionAtTarget:median(g.map(f=>f.realized.fractionAtTarget))});
  return [id,{clips:before.length,rawDecisionsChanged:changed,gainedEndpoint:gains,lostEndpoint:lost,advanced,delayed,
    baseline:coverage(before),current:coverage(after)}];
});
const m=measured.metrics;
const gate={unchangedRawDecisions:paired.every(([,p])=>p.rawDecisionsChanged.length===0),
  A2:['scream','gunshot','explosion','chewing'].every(id=>m.perClass[id].recall>=.70),
  A3:m.A3On.per10min<=2,A4:m.A4.medianAllMs!==null && m.A4.medianAllMs<=150,
  preservedClassEndpointCounts:paired.every(([,p])=>p.current.endpoint>=p.baseline.endpoint)};
const output={split:'r4-dev',labelsHash,baseline:R3,engineSourceSha256:await engineSourceHash(),config:core.defaultConfig(),
  metrics:m,baselineMetrics:baseline.metrics,gate,paired:Object.fromEntries(paired),negative:measured.negative,files:measured.files};
await writeFile('eval/r4/dev-results.json',JSON.stringify(output,null,2)+'\n');
console.log(JSON.stringify({gate,A3:m.A3On,A3Off:m.A3Off,A4:m.A4,paired:Object.fromEntries(paired.map(([id,p])=>[id,[p.gainedEndpoint.length,p.lostEndpoint.length]]))}));
