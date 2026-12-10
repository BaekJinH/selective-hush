// Render only the local development pairs prepared by selective-stems.py.
import assert from 'node:assert/strict';
import path from 'node:path';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { build } from 'esbuild';
import { configured, loadCore, nativeBackend, prepare } from './release-replay.mjs';
import { applyCandidateC } from './r5-candidate-c.mjs';

const work = 'work/selective-validation';
const manifest = JSON.parse(await readFile(work+'/manifest.json','utf8'));
const base = await loadCore();
const c = {...base, defaultConfig:() => applyCandidateC(base.defaultConfig())};
const bundle = await build({entryPoints:['packages/engine/src/selective-gunshot.ts'],
  bundle:true,platform:'node',format:'esm',write:false});
const {SelectiveGunshot} = await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
const native = nativeBackend();
const renderDir = work+'/render';
await mkdir(renderDir,{recursive:true});
const names = ['mute','reduce','original','boost'];
const gains = [0,.15,1,2];
const results = [];
function writeFloat(name, values) {
  return writeFile(renderDir+'/'+name+'.f32',Buffer.from(values.buffer,values.byteOffset,values.byteLength));
}
try {
  for (const meta of manifest) {
    const row = await prepare(work,meta,c,native);
    assert.equal(row.sha256,meta.sha256);
    const id = path.basename(meta.file,'.wav');
    const input = Float32Array.from(row.ticks.flatMap(t=>Array.from(t.block)));
    const cfg = configured(c,['gunshot'],true);
    const engine = new c.Engine(cfg);
    const oldWet = new Float32Array(input.length);
    let applied = 1, di = 0, pos = 0;
    for (const tick of row.ticks) {
      const command = engine.gainTarget();
      const pole = Math.exp(-1000/(row.rate*command.timeConstantMs));
      for (const sample of tick.block) {
        oldWet[pos++] = sample*applied;
        applied = command.value + (applied-command.value)*pole;
      }
      engine.pushAnalyzedFrames(tick.features,tick.start,tick.end);
      while (di<row.detections.length && row.detections[di].arrives<=tick.end) engine.pushDetection(row.detections[di++]);
    }
    await writeFloat(id+'-r5',oldWet);
    const trace = {id,maxGunshotScore:Math.max(0,...row.detections.map(d=>d.scores.gunshot)),
      r5ClassifierWindows:row.detections.length};
    // The preview itself receives continuous PCM from sample zero. Tagged windows
    // above are only used by the prior whole-tab baseline.
    const processors = gains.map(value => {
      const dsp=new SelectiveGunshot(row.rate);
      dsp.setTargetGain(value);
      dsp.setArmed(true);
      return dsp;
    });
    const delay = processors[0].latencySamples;
    const end = input.length+delay;
    const outputs = processors.map(()=>new Float32Array(end));
    const read = new Float32Array(128), left = new Float32Array(128), right = new Float32Array(128);
    for (let i=0;i<end;i+=128) {
      read.fill(0);
      read.set(input.subarray(i,i+128));
      for (const [k,dsp] of processors.entries()) {
        dsp.process(read,read,left,right);
        outputs[k].set(left.subarray(0,Math.min(128,end-i)),i);
      }
    }
    for (const [k,output] of outputs.entries()) {
      const aligned=output.subarray(delay);
      assert.ok(aligned.every(Number.isFinite));
      if (names[k]==='original') assert.ok(aligned.every((v,j)=>Math.abs(v-input[j])<1e-5),'Unity altered the dry waveform');
      await writeFloat(id+'-'+names[k],aligned);
    }
    results.push({...trace,latencySamples:delay,rate:row.rate,samples:input.length});
  }
} finally {native.close();}
await writeFile(work+'/trace.json',JSON.stringify(results,null,2)+'\n');
console.log('Rendered',results.length,'clips at four gain settings and the r5 preview C baseline.');
