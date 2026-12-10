// Isolated diagnostic only. No registered r5 dev/holdout scene may enter this path.
import assert from 'node:assert/strict';
import { readFile, writeFile, mkdir } from 'node:fs/promises';
import { loadCore, nativeBackend, prepare, sha256, frozenTextHash, modelPath } from './release-replay.mjs';
import { engineSourceHash,loadEngineAt } from './freeze-utils.mjs';
import { rules,versionRow,wetTimeline } from './r5-truth.mjs';
import { applyCandidateB,candidateB } from './r5-candidate.mjs';
import { applyCandidateC } from './r5-candidate-c.mjs';

const root='fixtures/r5-supplement';
const evidence='eval/r5';
const lockBytes=await readFile(root+'/lock.json'), lock=JSON.parse(lockBytes);
const lockSha=frozenTextHash(lockBytes);
assert.equal(process.argv[2],lockSha,'Supply the independently recorded source/label lock SHA before scoring');
for(const [key,name] of [['policySha256LF','policy.md'],['sourcesSha256LF','sources.json'],['selectionSha256LF','selection.json']])
  assert.equal(frozenTextHash(await readFile(root+'/'+name)),lock[key]);
const primaryFiles=new Set(JSON.parse(await readFile(root+'/sources.json','utf8')).map(s=>s.file));
const allLockBytes=await readFile(root+'/all-lock.json'),allLock=JSON.parse(allLockBytes);
const allLockSha=frozenTextHash(allLockBytes);
assert.equal(process.argv[3],allLockSha,'Supply the recorded secondary source/label lock SHA');
assert.equal(lockSha,allLock.primaryLockSha256LF);
assert.equal(frozenTextHash(await readFile(root+'/all-policy.md')),allLock.allPolicySha256LF);
const allSources=await readFile(root+'/all-sources.json');
assert.equal(frozenTextHash(allSources),allLock.allSourcesSha256LF);
const source=JSON.parse(allSources);
for(const r of source) assert.equal(sha256(await readFile(root+'/'+r.file)),r.sha256);
assert.equal(sha256(Buffer.from(source.map(r=>r.sha256).join('\n'))),allLock.audioListSha256);
const current=await loadCore(), r4=await loadEngineAt(rules.reference);
const candidate={...current,defaultConfig:()=>applyCandidateB(current.defaultConfig())};
const c={...current,defaultConfig:()=>applyCandidateC(current.defaultConfig())};
const stamp={scope:'auxiliary development conversation only',startedAt:new Date().toISOString(),sourceLockSha256LF:lockSha,
  secondaryLockSha256LF:allLockSha, reference:rules.reference,engineSourceSha256:await engineSourceHash(),candidateB,
  candidateCConfig:c.defaultConfig(),candidateCSourceSha256LF:frozenTextHash(await readFile('tools/eval/r5-candidate-c.mjs')),
  modelSha256:sha256(await readFile(modelPath))};
await mkdir(evidence,{recursive:true});
await writeFile(evidence+'/supplement-start.json',JSON.stringify(stamp,null,2)+'\n',{flag:'wx',flush:true});
const backend=nativeBackend(), files=[];
try {
  for(const s of source){
    const label={file:s.file,id:'negative',onsetMs:0,offsetMs:s.durationMs};
    const row=await prepare(root,label,current,backend);
    const results={};
    for(const [name,core,data] of [['r4',r4,versionRow(r4,row)],['candidateB',candidate,row],['candidateC',c,row]]){
      const byMode={};
      for(const [mode,guard] of [['on',true],['off',false]]){
        const {episodes}=wetTimeline(core,data,core.CLASS_IDS,guard);
        byMode[mode]=episodes;
      }
      results[name]=byMode;
    }
    files.push({file:s.file,status:s.status,durationMs:s.durationMs,windows:row.detections.length,
      windowSha256:sha256(Buffer.from(JSON.stringify(row.detections))),...results});
  }
} finally {backend.close();}

function summarize(inventory,version,mode){
  const clean=inventory.filter(r=>r.status==='clean');
  const count=rows=>rows.reduce((n,r)=>n+r[version][mode].length,0);
  const seconds=rows=>rows.reduce((n,r)=>n+r.durationMs/1000,0);
  const falseStarts=count(clean), unresolved=count(inventory)-falseStarts, cleanMinutes=seconds(clean)/60;
  const cause={guard:0,classifier:0,fault:0},byReason={};
  let reducedMs=0, longestMs=0;
  for(const r of clean) for(const e of r[version][mode]){
    const reason=e.reason;
    if(reason==='transient')cause.guard++;
    else if(reason.startsWith('rule:'))cause.classifier++;
    else if(reason==='fault')cause.fault++;
    else throw Error('Unrecognized duck origin '+reason);
    byReason[reason]=(byReason[reason]||0)+1;
    const ms=e.offsetMs-e.onsetMs;
    longestMs=Math.max(longestMs,ms);reducedMs+=ms;
  }
  return {cleanFiles:clean.length,cleanMinutes,cleanFalseStarts:falseStarts,per10min:falseStarts*10/cleanMinutes,
    cause,byReason,cleanReducedMs:reducedMs,longestCleanDuckMs:longestMs,
    unresolvedStarts:unresolved,allInventoryPossibleFalseCount:[falseStarts,falseStarts+unresolved],
    excludedClipStarts:Object.fromEntries(['present','unknown'].map(k=>[k,count(inventory.filter(r=>r.status===k))]))};
}
const summary=inventory=>Object.fromEntries(['r4','candidateB','candidateC'].map(name=>[name,
  Object.fromEntries(['on','off'].map(mode=>[mode,summarize(inventory,name,mode)]))]));
const strata=inventory=>Object.fromEntries(['clean','present','unknown'].map(k=>{
  const subset=inventory.filter(r=>r.status===k);
  return [k,{clips:subset.length,seconds:subset.reduce((a,r)=>a+r.durationMs/1000,0)}];
}));
const primary=files.filter(r=>primaryFiles.has(r.file));
const result={...stamp,finishedAt:new Date().toISOString(),
  primary:{strata:strata(primary),summary:summary(primary)},all45:{strata:strata(files),summary:summary(files)},files};
await writeFile(evidence+'/supplement-results.json',JSON.stringify(result,null,2)+'\n',{flag:'wx',flush:true});
console.log(JSON.stringify({primary:result.primary.strata,all45:result.all45.strata,scoredFiles:files.length}));
