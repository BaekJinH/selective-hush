import {writeFile} from 'node:fs/promises';
import {loadCore,leakGroup,maxOverlapping} from './release-replay.mjs';
import {developmentRows,developmentStressRows} from './r4-dev-data.mjs';
import {cachedPriorityPositiveRows} from './r5-positive-cache.mjs';
import {versionRow,wetTimeline} from './r5-truth.mjs';
import {applyCandidateB} from './r5-candidate.mjs';

// Prespecified follow-up after observing B's 155 ms isolated result. No natural r5
// input, historical holdout, metadata-defined per-work switch or class exception.
const core=await loadCore(),{rows}=await developmentRows(core);
const neg=rows.filter(r=>r.id==='negative'),mix=await developmentStressRows(core);
const fresh=(await cachedPriorityPositiveRows()).map(r=>versionRow(core,r));
const options=[];
for(const otherWindows of [1,3,5]) for(const spectral of ['B','loud-wide','louder-wide']) {
  for(const narrow of [false,true])options.push({otherWindows,spectral,narrow,attackMs:5});
}
for(const otherWindows of [3,5])for(const spectral of ['B','loud-wide','louder-wide']) {
  options.push({otherWindows,spectral,narrow:true,contextSupportOnly:true,attackMs:5});
}
for(const contextSupportOnly of [false,true])for(const loudException of [false,true]) {
  options.push({otherWindows:1,spectral:'B',narrow:true,contextSupportOnly,loudException,
    recentFamilyMs:500,attackMs:5});
}
const finalRange=process.argv.includes('--loud-range');
if(finalRange) {
  options.length=0;
  for(const loudFloor of [-18,-15,-12]) options.push({otherWindows:1,spectral:'B',narrow:true,
    contextSupportOnly:true,loudException:true,loudFloor,recentFamilyMs:500,attackMs:5});
}
function processor(p) {
  return {...core,defaultConfig() {
    const cfg=applyCandidateB(core.defaultConfig());
    cfg.transientGuard.attackMs=p.attackMs;
    cfg.confirmation.otherWindows=p.otherWindows;
    if(p.spectral!=='B') cfg.transientGuard.spectralImpulse={
      minDbfs:p.spectral==='loud-wide'?-18:-12,immediateShare:.75};
    return cfg;
  },Engine:class extends core.Engine {
    family='other';
    lastFamilyEnd=-Infinity;
    constructor(config){super(config);this.cfg=config;}
    pushAnalyzedFrames(frames,start,end) {
      if(!frames.length)return super.pushAnalyzedFrames(frames,start,end);
      const narrow=p.narrow && this.family!=='other';
      const corrected=frames.map(f=>({...f,
        // Bright rises must also clear a recent high-band reference. Distributed
        // novel energy must support a low-band hit competing with speech/music.
        hfRatio:!narrow||f.highRiseDb>=12?f.hfRatio:0,
        impactRiseDb:!narrow||f.novelBinShare>=.25?f.impactRiseDb:-Infinity,
        novelBinShare:p.loudException&&f.rmsDbfs>=(p.loudFloor??-12)&&f.novelBinShare>=.75?1:f.novelBinShare}));
      return super.pushAnalyzedFrames(corrected,start,end);
    }
    pushDetection(d) {
      this.family=d.topFamily??'other';
      const prior=this.cfg.confirmation.priorSupport, count=prior.required;
      const other=this.cfg.confirmation.otherWindows;
      if(this.family!=='other')this.lastFamilyEnd=d.tEndMs;
      if(p.recentFamilyMs && d.tEndMs-this.lastFamilyEnd<=p.recentFamilyMs)this.cfg.confirmation.otherWindows=this.cfg.confirmation.familyWindows;
      if(p.contextSupportOnly&&this.family==='other')prior.required=9; // no eight-bit history can qualify
      super.pushDetection(d);prior.required=count;this.cfg.confirmation.otherWindows=other;
    }
  }};
}
function measure(c) {
  const trials={};
  for(const [name,group] of [['oldMixed',mix],['newIsolated',fresh]]) {
    const files=group.map(r=>{
      const v=wetTimeline(c,r,[r.id],true,true);
      return {id:r.id,file:r.file,detected:maxOverlapping(r)>=c.defaultConfig().rules[r.id].threshold,
        strict:v.firstNewEndpointMs!==null,strictTimely:v.firstNewEndpointMs!==null&&v.firstNewEndpointMs-r.onsetMs<=150,
        leakMs:v.firstEndpointMs===null?null:v.firstEndpointMs-r.onsetMs,atTargetMs:v.atTargetMs,eventMs:r.offsetMs-r.onsetMs};
    });
    const transient=files.filter(f=>core.TRANSIENT_IDS.includes(f.id));
    trials[name]={A4:leakGroup(transient),newEndpoints:transient.filter(f=>f.strict).length,
      strictTimely:transient.filter(f=>f.strictTimely).length,atTargetPercent:100*transient.reduce((s,f)=>s+f.atTargetMs,0)/transient.reduce((s,f)=>s+f.eventMs,0),
      classes:Object.fromEntries([...new Set(files.map(f=>f.id))].map(id=>{
        const cl=files.filter(f=>f.id===id);
        return [id,{rawHits:cl.filter(f=>f.detected).length,...leakGroup(cl)}];
      }))};
  }
  for(const [name,guard] of [['on',true],['off',false]]) {
    const reasons={};let quiet=0;
    for(const r of neg){
      const m=wetTimeline(c,r,core.CLASS_IDS,guard,true);
      for(const e of m.episodes)reasons[e.reason]=(reasons[e.reason]??0)+1;
      quiet+=m.reducedMs;
    }
    trials[name]={reasons,episodes:Object.values(reasons).reduce((s,a)=>s+a,0),quiet};
  }
  return trials;
}
const trials=[];
for(const option of options) {
  const outcome=measure(processor(option));trials.push({option,...outcome});
  console.log(option.otherWindows,option.spectral,option.narrow,outcome.on.episodes,outcome.off.episodes,
    outcome.oldMixed.newEndpoints,outcome.oldMixed.strictTimely,outcome.newIsolated.A4.medianAllMs,outcome.newIsolated.A4.reached);
}
await writeFile('eval/r5/precision-'+(finalRange?'loud-range':'screen')+'.json',JSON.stringify({newNaturalScenesRead:0,trials},null,2)+'\n');
