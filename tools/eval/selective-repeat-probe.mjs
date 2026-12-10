// Offline prototype. Reads synthetic and earlier-development WAV derivatives only.
// The stock processor is fixed at v2. Its last classifier result is sampled before
// each block; the repeated estimator never gets a result from within a future block.
import assert from 'node:assert/strict';
import { readFile,writeFile } from 'node:fs/promises';
import { build } from 'esbuild';

const dir='work/selective-repeat-validation/';
const manifest=JSON.parse(await readFile(dir+'manifest.json','utf8'));
async function load(file) {
  const result=await build({entryPoints:[file],bundle:true,format:'esm',platform:'node',write:false});
  return import('data:text/javascript;base64,'+Buffer.from(result.outputFiles[0].contents).toString('base64'));
}
const {SelectiveGunshot}=await load('packages/engine/src/selective-gunshot.ts');
const {RepeatedGunshot}=await load('tools/eval/experimental/repeated-gunshot.ts');
const records=[];
for(const row of manifest) {
  const bytes=await readFile(dir+row.id+'.f32');
  const input=new Float32Array(bytes.buffer,bytes.byteOffset,bytes.length/4);
  const core=new SelectiveGunshot(16000);
  core.setTargetGain(.15);core.setArmed(true);
  const n=core.latencySamples;
  const rep=new RepeatedGunshot(16000,n);
  const dry=new Float32Array(input.length+n);
  dry.set(input);
  const result=new Float32Array(dry.length);
  const base=new Float32Array(dry.length);
  const right=new Float32Array(128);
  let maximum=0,weightedSamples=0;
  for(let off=0;off<dry.length;off+=128) {
    // 128 samples align to the 16 kHz half-window; confidence only knows
    // frames completed by the end of the immediately preceding block.
    const prob=core.left.frameConfidence;
    const xs=dry.subarray(off,off+128), y=base.subarray(off,off+128);
    core.process(xs,xs,y,right.subarray(0,xs.length));
    for(let i=0;i<xs.length;i++) {
      rep.step(xs[i],xs[i],prob);
      const t=off+i;
      const original=t>=n ? dry[t-n] : 0;
      const delta=-.85*(1-Math.exp(-(t+1)/(16000*.008)));
      result[t]=y[i]+rep.weight*(delta*rep.left-(y[i]-original));
      maximum=Math.max(maximum,rep.weight);
      weightedSamples+=Number(rep.weight>.1);
    }
  }
  for(const [name,array] of [['base',base],['repeat',result]]) {
    assert.ok(array.every(Number.isFinite));
    await writeFile(dir+row.id+'.'+name+'.f32',Buffer.from(array.subarray(n).buffer,n*4,input.length*4));
  }
  records.push({...row,matches:rep.matches,maximum,weightedSamples});
}
await writeFile(dir+'render.json',JSON.stringify(records,null,2)+'\n');
console.log('Compared',records.length,'paired earlier-development cases.');
