import {mkdir,writeFile} from 'node:fs/promises';
import {loadCore,leakGroup,maxOverlapping} from './release-replay.mjs';
import {loadEngineAt} from './freeze-utils.mjs';
import {developmentRows,developmentStressRows} from './r4-dev-data.mjs';
import {cachedPositiveRows,cachedPriorityPositiveRows} from './r5-positive-cache.mjs';
import {rules,versionRow,wetTimeline} from './r5-truth.mjs';
import {applyCandidateB,candidateB} from './r5-candidate.mjs';
import {applyCandidateC,candidateC} from './r5-candidate-c.mjs';

// This entry point can access only earlier development scenes/mixes and approved,
// source-pinned, isolated r5 development positives. No unreviewed natural scene.
const candidate=await loadCore();
const cores={r3:await loadEngineAt(rules.backgroundReference),r4:await loadEngineAt(rules.reference),
  candidateB:{...candidate,defaultConfig:()=>applyCandidateB(candidate.defaultConfig())},
  candidateC:{...candidate,defaultConfig:()=>applyCandidateC(candidate.defaultConfig())},
  precision:{...candidate,defaultConfig:()=>{
    const c=applyCandidateB(candidate.defaultConfig());c.confirmation.otherWindows=2;return c;
  }}};
const {rows:older,labelsHash}=await developmentRows(candidate),mix=await developmentStressRows(candidate);
const all=process.argv.includes('--all-positives');
const positive=all?await cachedPositiveRows():await cachedPriorityPositiveRows();

function positives(core,arr) {
  const fs=arr.map(r=>{
    const result=wetTimeline(core,r,[r.id],true,true);
    const score=maxOverlapping(r),cut=core.defaultConfig().rules[r.id].threshold;
    return {file:r.file,id:r.id,sha256:r.sha256,score,cut,detected:score>=cut,
      leakMs:result.firstEndpointMs===null?null:result.firstEndpointMs-r.onsetMs,
      newLeakMs:result.firstNewEndpointMs===null?null:result.firstNewEndpointMs-r.onsetMs,
      onsetWet:result.onsetWet,atTargetMs:result.atTargetMs,eventMs:r.offsetMs-r.onsetMs};
  });
  function group(files) {
    return {total:files.length,A2:files.filter(f=>f.detected).length,conventional:leakGroup(files),
      strict:leakGroup(files.map(f=>({...f,leakMs:f.newLeakMs}))),
      atTargetPercent:100*files.reduce((s,f)=>s+f.atTargetMs,0)/files.reduce((s,f)=>s+f.eventMs,0)};
  }
  return {transient:group(fs.filter(f=>core.TRANSIENT_IDS.includes(f.id))),
    perClass:Object.fromEntries([...new Set(fs.map(f=>f.id))].map(id=>[id,group(fs.filter(f=>f.id===id))])),files:fs};
}
function negatives(core,arr,guard) {
  const byReason={},files=[];let n=0,quiet=0;
  for(const r of arr) {
    const v=wetTimeline(core,r,core.CLASS_IDS,guard,true);
    for(const e of v.episodes)byReason[e.reason]=(byReason[e.reason]??0)+1;
    n+=v.episodes.length;quiet+=v.reducedMs;
    files.push({file:r.file,episodes:v.episodes});
  }
  return {episodes:n,per10min:n/4,byStartReason:byReason,attenuatedMs:quiet,files};
}
const summaries={};
for(const [name,core] of Object.entries(cores)) {
  const versioned=rs=>rs.map(row=>versionRow(core,row));
  const neg=versioned(older.filter(r=>r.id==='negative'));
  const oldMixed=positives(core,versioned(mix)), fresh=positives(core,versioned(positive));
  const on=negatives(core,neg,true),off=negatives(core,neg,false);
  summaries[name]={oldMixed,newIsolated:fresh,negativeOn:on,negativeOff:off};
  console.log(name,JSON.stringify({on:on.byStartReason,off:off.byStartReason,mix:oldMixed.transient.strict,
    a4:fresh.transient.conventional,a2:Object.fromEntries(Object.entries(fresh.perClass).map(([id,x])=>[id,[x.A2,x.total]]))}));
}
await mkdir('eval/r5',{recursive:true});
await writeFile('eval/r5/preview-development.json',JSON.stringify({researchOnly:true,candidateB,candidateC,precision:'B plus confirmation.otherWindows=2',
  previousLabelsHash:labelsHash,newIsolatedCount:positive.length,newIsolatedComplete:all,
  freshNaturalScenesRead:0,strictDefinition:'r5 wetTimeline.firstNewEndpointMs',summaries},null,2)+'\n');
