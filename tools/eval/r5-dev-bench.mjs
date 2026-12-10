import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {configured,leakGroup,loadCore} from './release-replay.mjs';
import {developmentRows,developmentStressRows} from './r4-dev-data.mjs';
import {wetTimeline} from './r5-truth.mjs';
import {candidateB} from './r5-candidate.mjs';

// An engineering bench on previous development recordings only. No natural
// r5 files, blind labels or historical holdout manifests can enter this path.
const core=await loadCore(),{rows,labelsHash}=await developmentRows(core),mixed=await developmentStressRows(core);
const support={fraction:.5,required:5};
const options=[{name:'r4'},{name:'support',support}];
for(const minDbfs of [-18,-24]) {
  for(const [immediateShare,decayShare] of [[.90,null],[.85,null],[.75,null],[.90,.75],[.90,.70]]) {
    const spectral={minDbfs,immediateShare};
    if(decayShare!==null)Object.assign(spectral,{decayShare,decayDb:6});
    const name=JSON.stringify(spectral)===JSON.stringify(candidateB.spectralImpulse)?'B':'combined';
    options.push({name:'spectral',spectral},{name,support,spectral});
  }
}
function config(row,option,guard) {
  const cfg=configured(core,row.id==='negative'?core.CLASS_IDS:[row.id],guard);
  cfg.transientGuard.spectralImpulse=option.spectral;
  cfg.confirmation.priorSupport=option.support;
  return cfg;
}

function exposure(core,row,cfg) {
  const engine=new core.Engine(cfg);
  let wet=1,index=0,quiet=0,duration=0,longest=0,episodes=0;
  for(const t of row.ticks) {
    const cmd=engine.gainTarget(),dt=t.end-t.start;
    wet=cmd.value+(wet-cmd.value)*Math.exp(-dt/cmd.timeConstantMs);
    if(wet<.95) {
      if(duration===0)episodes++;
      duration+=dt;quiet+=dt;longest=Math.max(longest,duration);
    } else duration=0;
    engine.pushAnalyzedFrames(t.features,t.start,t.end);
    while(index<row.detections.length&&row.detections[index].arrives<=t.end)engine.pushDetection(row.detections[index++]);
  }
  return {episodes,quiet,longest};
}

function negatives(neg,option,enabled) {
  const files=neg.map(r=>({file:r.file,...exposure(core,r,config(r,option,enabled))}));
  const seconds=neg.reduce((s,r)=>s+r.durationMs/1000,0);
  const episodes=files.reduce((s,r)=>s+r.episodes,0),quietMs=files.reduce((s,r)=>s+r.quiet,0);
  return {episodes,per10min:600*episodes/seconds,quietMs,quietPercent:quietMs/(10*seconds),
    longest:Math.max(...files.map(f=>f.longest)),files};
}
function positives(rows,option) {
  const candidate={...core,defaultConfig() {
    const cfg=core.defaultConfig();
    cfg.transientGuard.spectralImpulse=option.spectral;
    cfg.confirmation.priorSupport=option.support;
    return cfg;
  }};
  const records=rows.map(r=>{
    const physical=wetTimeline(candidate,r,[r.id],true,true);
    return {file:r.file,id:r.id,leakMs:physical.firstEndpointMs===null?null:physical.firstEndpointMs-r.onsetMs,
      newLeakMs:physical.firstNewEndpointMs===null?null:physical.firstNewEndpointMs-r.onsetMs,
      onsetGain:physical.onsetWet,atTargetMs:physical.atTargetMs,duration:r.offsetMs-r.onsetMs};
  });
  function group(files) {
    return {...leakGroup(files),newEndpoint:files.filter(f=>f.newLeakMs!==null).length,
      newWithin150:files.filter(f=>f.newLeakMs!==null&&f.newLeakMs<=150).length,
      atTargetPercent:100*files.reduce((s,f)=>s+f.atTargetMs,0)/files.reduce((s,f)=>s+f.duration,0)};
  }
  return {pooled:group(records.filter(r=>core.TRANSIENT_IDS.includes(r.id))),
    byClass:Object.fromEntries([...new Set(records.map(r=>r.id))].map(id=>[id,group(records.filter(r=>r.id===id))])),files:records};
}
const trials=[];
for(const option of options) {
  const clean=positives(rows.filter(r=>r.id!=='negative'),option),mix=positives(mixed,option);
  const on=negatives(rows.filter(r=>r.id==='negative'),option,true),off=negatives(rows.filter(r=>r.id==='negative'),option,false);
  trials.push({option,clean,mix,on,off});
  console.log(option.name,JSON.stringify(option.spectral??''),on.episodes,off.episodes,clean.pooled.medianAllMs,
    mix.pooled.reached,mix.pooled.within150,mix.pooled.newEndpoint);
}
const prior=trials[0];
assert.equal(prior.clean.pooled.medianAllMs,96.5);
assert.equal(prior.on.episodes,5);
assert.equal(prior.mix.pooled.reached,34);
await mkdir('eval/r5',{recursive:true});
await writeFile('eval/r5/previous-dev-engine.json',JSON.stringify({split:'previous-r4-dev-only',labelsHash,trials})+'\n');
