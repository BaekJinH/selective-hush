// One-pass auxiliary development experiment. Reads only local synthetic mixtures and their fixed assignment.
import assert from 'node:assert/strict';
import { readFile,writeFile } from 'node:fs/promises';
import { frozenTextHash,loadCore,modelPath,nativeBackend,prepare,sha256,leakGroup } from './release-replay.mjs';
import { engineSourceHash,git,loadEngineAt } from './freeze-utils.mjs';
import { mixGroup,mixedResult } from './r5-measure.mjs';
import { rules,versionRow } from './r5-truth.mjs';
import { applyCandidateB } from './r5-candidate.mjs';
import { applyCandidateC } from './r5-candidate-c.mjs';

const root='fixtures/r5-supplement-mix', audio='work/r5-supplement-mix', out='eval/r5/supplement-mix';
const freeze=process.argv[2];
assert.match(freeze,/^[a-f0-9]{40}$/);
for(const file of ['policy.md','assignment.json','sources.json','SOURCES.md']){
  const committed=git(['show',freeze+':'+root+'/'+file]);
  assert.equal((await readFile(root+'/'+file,'utf8')).replaceAll('\r\n','\n').trimEnd(),committed.trimEnd());
}
const lockBytes=await readFile(root+'/assignment.json'), recipe=JSON.parse(lockBytes);
const bytes=await readFile(root+'/sources.json'), sources=JSON.parse(bytes);
assert.equal(frozenTextHash(bytes),recipe.sourcesSha256LF);
assert.equal(frozenTextHash(await readFile(root+'/policy.md')),recipe.policySha256LF);
assert.equal(sources.length,recipe.feasible);
assert.equal(sources.length+recipe.infeasible.length,recipe.totalForegrounds);
for(const s of sources) assert.equal(sha256(await readFile(audio+'/'+s.file)),s.sha256);
const r3=await loadEngineAt(rules.backgroundReference), r4=await loadEngineAt(rules.reference), runtime=await loadCore();
const b={...runtime,defaultConfig:()=>applyCandidateB(r4.defaultConfig())};
const c={...runtime,defaultConfig:()=>applyCandidateC(r4.defaultConfig())};
const engines={r3,r4,B:b,C:c};
const receipt={purpose:'auxiliary r5 dev conversation background only',assignmentCommit:freeze,
  startedAt:new Date().toISOString(),assignmentSha256LF:frozenTextHash(lockBytes),
  engineSourceSha256:await engineSourceHash(),modelSha256:sha256(await readFile(modelPath)),
  versions:{r3:rules.backgroundReference,r4:rules.reference},configs:Object.fromEntries(
    Object.entries(engines).map(([version,core])=>[version,core.defaultConfig()]))};
await writeFile(out+'-start.json',JSON.stringify(receipt,null,2)+'\n',{flag:'wx',flush:true});
const backend=nativeBackend(), files=[];
try {
  for(const s of sources){
    const row=await prepare(audio,{file:s.file,id:s.group,onsetMs:s.onsetMs,offsetMs:s.offsetMs},runtime,backend);
    const results={};
    for(const [name,engine] of Object.entries(engines)){
      const data=name==='r3'||name==='r4'?versionRow(engine,row):row;
      results[name]=mixedResult(engine,data);
    }
    files.push({file:s.file,id:s.group,sha256:s.sha256,bedFile:s.bedFile,windows:row.detections.length,
      windowsSha256:sha256(Buffer.from(JSON.stringify(row.detections))),...results});
  }
} finally{backend.close();}

function summary(xs,missing){
  const strict=leakGroup(xs);
  const conventional=leakGroup(xs.map(r=>({leakMs:r.conventionalLeakMs})));
  const all=leakGroup([...xs,...Array.from({length:missing},()=>({leakMs:null}))]);
  return {...mixGroup(xs), strict,conventionalEndpoints:conventional,intentToTest:all,
    possibleAllSuccessCount:[strict.reached,strict.reached+missing],infeasible:missing};
}
const summaryByEngine={};
for(const version of Object.keys(engines)){
  const rows=files.map(r=>r[version]);
  const paired=Object.fromEntries(['r3','r4'].map(base=>[base,{
    gained:files.filter(r=>r[version].leakMs!==null&&r[base].leakMs===null).map(r=>r.file),
    lost:files.filter(r=>r[version].leakMs===null&&r[base].leakMs!==null).map(r=>r.file)
  }]));
  summaryByEngine[version]={pooled:summary(rows,recipe.infeasible.length),paired,
    byClass:Object.fromEntries(rules.targetClasses.filter(id=>id in recipe.classCounts).map(id=>[id,
      summary(rows.filter(r=>r.id===id),recipe.infeasible.filter(r=>r.group===id).length)]))};
}
const result={...receipt,finishedAt:new Date().toISOString(),windows:files.reduce((n,r)=>n+r.windows,0),
  singleNativePass:true,summary:summaryByEngine,files};
await writeFile(out+'-results.json',JSON.stringify(result,null,2)+'\n',{flag:'wx',flush:true});
console.log(JSON.stringify({windows:result.windows,reached:Object.fromEntries(
  Object.entries(summaryByEngine).map(([k,v])=>[k,[v.pooled.reached,v.pooled.within150,v.pooled.total]]))}));
