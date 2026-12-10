// Native classifier cache restricted to the already selected isolated r5 development positives.
import assert from 'node:assert/strict';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { modelPath, loadCore, nativeBackend, prepare, readLabels, sha256 } from './release-replay.mjs';
import { loadEngineAt } from './freeze-utils.mjs';
import { rules } from './r5-truth.mjs';

const root='fixtures/r5-dev/positives';

export async function cachedPositiveRows() {
  const labels=await readLabels(root,rules.targetClasses);
  const manifest=JSON.parse(await readFile(path.join(root,'sources.json'),'utf8'));
  return prepareClean(labels.rows,manifest);
}

export async function cachedPriorityPositiveRows() {
  const manifest=JSON.parse(await readFile('work/r5-priority-positive-sources.json','utf8'));
  const selection=JSON.parse(await readFile(path.join(root,'selection.json'),'utf8'));
  const wanted=new Set(['scream','gunshot','explosion','chewing','glass_break']);
  const files=selection.filter(r=>wanted.has(r.group)).map(r=>'audio/'+r.group+'-'+r.id+'.wav');
  assert.deepEqual(manifest.map(r=>r.file),files);
  return prepareClean(manifest.map(r=>({file:r.file,id:r.label,onsetMs:r.onsetMs,offsetMs:r.offsetMs})),manifest);
}

async function prepareClean(labels,manifest) {
  const core={...await loadCore(),...await loadEngineAt(rules.reference)};
  const byFile=new Map(manifest.map(s=>[s.file,s]));
  assert.equal(labels.length,byFile.size);
  const modelSha256=sha256(await readFile(modelPath));
  const dependencies=['packages/detector-yamnet/src/index.ts','packages/detector-yamnet/src/mapping.json',
    'packages/detector-yamnet/src/families.json','packages/engine/src/resampler.ts',
    'tools/eval/infer.py','tools/eval/release-replay.mjs','tools/eval/requirements.txt'];
  const inputs=await Promise.all(dependencies.map(async file=>[file,sha256(await readFile(file))]));
  const inputSha256=sha256(Buffer.from(JSON.stringify([rules.reference,modelSha256,inputs])));
  const dir=path.join('work','r5-positive-windows',modelSha256);
  await mkdir(dir,{recursive:true});
  let native;
  const rows=[];
  try {
    for (const label of labels) {
      const wavSha256=sha256(await readFile(path.join(root,label.file)));
      assert.equal(wavSha256,byFile.get(label.file)?.sha256);
      assert.notEqual(label.id,'negative');
      const file=path.join(dir,wavSha256+'.json');
      let cache;
      try {cache=JSON.parse(await readFile(file,'utf8'));}
      catch (e) {if(e.code!=='ENOENT') throw e;}
      let consumed=0;
      if(cache) {
        assert.equal(cache.inputSha256,inputSha256);
        assert.equal(cache.wavSha256,wavSha256);
        assert.equal(cache.modelSha256,modelSha256);
      }
      const replay=cache ? {async classify(windows) {
        const batch=cache.windows.slice(consumed,consumed+windows.length);
        assert.equal(batch.length,windows.length);
        for(const [i,w] of batch.entries()){
          assert.equal(w.tStartMs,windows[i].tStartMs);
          assert.equal(w.tEndMs,windows[i].tEndMs);
        }
        consumed+=windows.length;
        return batch;
      }} : (native??=nativeBackend());
      const row=await prepare(root,label,core,replay);
      if(cache) {
        assert.equal(consumed,cache.windows.length);
      } else {
        const envelope={modelSha256,wavSha256,inputSha256,windows:row.detections};
        const pending=file+'.'+process.pid+'.tmp';
        await writeFile(pending,JSON.stringify(envelope));
        await rename(pending,file);
      }
      rows.push(row);
    }
  } finally {native?.close();}
  return rows;
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href){
  const rows=await (process.argv.includes('--priority-dev') ? cachedPriorityPositiveRows() : cachedPositiveRows());
  console.log(JSON.stringify({cleanDevFiles:rows.length, windows:rows.reduce((n,r)=>n+r.detections.length,0)}));
}
