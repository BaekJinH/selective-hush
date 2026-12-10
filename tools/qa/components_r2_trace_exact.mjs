import { build } from 'esbuild';
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
const [dir,delayArg,skipArg,source]=process.argv.slice(2), delay=Number(delayArg), skip=Number(skipArg);
const bundle=await build({stdin:{contents:`
export * from './packages/engine/src/repeated-sound';export * from './apps/extension/src/component-reference/exact';
`,resolveDir:source},format:'esm',bundle:true,write:false});
const {RepeatedSoundMatcher,encodeExactSound}=await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
const load=name=>{const b=readFileSync(join(dir,name));return new Float32Array(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength));};
const x=load('input.f32'),ref=load('ref.f32'),code=encodeExactSound(ref);
const model=new RepeatedSoundMatcher([{sound:code,amount:1}],48000,delay);
const known=new WeakSet(),found=[],correction=new Float32Array(x.length);
for(let i=0;i<x.length;i++){
  correction[i]=model.estimate(delay,false);
  model.push(x[i],x[i]);
  if(model.time%model.block)continue;
  for(const voice of model.voices)if(!known.has(voice)){
    known.add(voice);found.push({declaredAt:i-skip,start:voice.start-skip,initialGain:voice.scaleL});
  }
}
writeFileSync(join(dir,'res.f32'),Buffer.from(correction.buffer,(skip+delay)*4));
console.log(JSON.stringify({trim:ref.length-code.samples,found}));
