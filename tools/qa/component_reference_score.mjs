// Score actual worklet DSP with one user-supplied example and all built-in classes at unity.
import { build } from 'esbuild';
import { readFile, writeFile } from 'node:fs/promises';
const base='work/component-reference/';
const bundle=await build({stdin:{contents:`
  export * from './packages/engine/src/component-separator';
  export * from './packages/engine/src/reference-mask';
  export * from './apps/extension/src/component-reference/extract';
`,resolveDir:process.cwd()}, bundle:true,write:false,format:'esm',platform:'node'});
const {ComponentSeparator,configureReferences,extractReference}=await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
const load=async f=>{const b=await readFile(base+f+'.f32');return new Float32Array(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength));};
const [ref,bed]=await Promise.all([load('reference'),load('bed')]);
const spectra=extractReference(ref,ref);
const n=bed.length, sr=48000;
function render(input,mask) {
  const processor=new ComponentSeparator(sr);
  processor.setLevels({}); processor.setResidualMask(mask);
  const delayed=new Float32Array(n+processor.latencySamples);
  delayed.set(input);
  const output=new Float32Array(delayed.length), right=new Float32Array(delayed.length);
  processor.process(delayed,delayed,output,right);
  return output.subarray(processor.latencySamples);
}
function change(processed,input,ranges){
  let a=0,b=0;
  for(const [start,end] of ranges) for(let i=start;i<end;i++){a+=processed[i]**2;b+=input[i]**2;}
  return 10*Math.log10(Math.max(1e-30,a)/b);
}
const ranges=ms=>[1,2.2].map(t=>[Math.round(t*sr),Math.round((t+ms/1000)*sr)]);
const outputs=[];
for(const name of ['same','different']){
  const fx=await load(name),mix=Float32Array.from(fx,(v,i)=>v+bed[i]);
  // The registered excerpts can start with a quiet lead-in. Measure early
  // energy from the first sample crossing 1% of this instance's peak.
  const instance=fx.subarray(sr,sr+21600);
  let peak=0;
  for(const v of instance) peak=Math.max(peak,Math.abs(v));
  const onset=instance.findIndex(v=>Math.abs(v)>=.01*peak);
  const early=ms=>ranges(ms).map(([a,b])=>[a+onset,b+onset]);
  for(const level of [0,.15]){
    const fit=configureReferences([{id:'dev',name:'Example',enabled:true,level,spectra}],sr,512);
    const masks=[];
    const result=render(mix,(m,r)=>{fit(m,r);masks.push(r.slice());});
    const apply=stem=>{
      let hop=0;
      return render(stem,(_m,r)=>r.set(masks[hop++]));
    };
    const bg=apply(bed),target=apply(fx);
    let err=0;
    for(let i=0;i<n;i++)err=Math.max(err,Math.abs(result[i]-bg[i]-target[i]));
    if(err>1e-5)throw Error('Fixed-mask attribution did not reconstruct output');
    outputs.push({source:name,level,thresholdOnsetOffsetMs:1000*onset/sr,first10msTargetDb:change(target,fx,early(10)),
      first20msTargetDb:change(target,fx,early(20)),targetDb:change(target,fx,ranges(450)),
      simultaneousBedDb:change(bg,bed,ranges(450)),maxReconstructionError:err});
  }
}
await writeFile('eval/component-preview/reference-development.json',JSON.stringify({
  method:'Frozen hand-designed local example matcher; no built-in class selected. Same cropped recording as the example or a different author. Original material is summed at known levels; each inferred mixture mask is replayed on both isolated stems. No Chrome inference or independent population claim.',
  sampleRate:sr,referenceSpectra:spectra.length,sourceCredits:JSON.parse(await readFile(base+'sources.json','utf8')),
  outputs,
},null,2)+'\n');
console.log(outputs);
