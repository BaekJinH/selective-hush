// Production engine CPU with simultaneously enabled local exact registrations.
import {build} from 'esbuild';
import {mkdir,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {cpus} from 'node:os';

const [sourceRoot,output,fixtureFolder,variant] = process.argv.slice(2);
const independent=variant==='independent';
if(variant&&!independent&&!['original-stems','original-routing'].includes(variant))throw Error('Unknown waveform variant: '+variant);
if (!sourceRoot || !output) throw Error('Usage: node tools/eval/component-reference-cost.mjs <source-root> <output-json>');
const browserModules = await build({stdin:{contents:`
  export {ComponentSeparator} from './packages/engine/src/component-separator';
  export {encodeExactSound} from './apps/extension/src/component-reference/exact';
  export {extractReference} from './apps/extension/src/component-reference/extract';
`,resolveDir:path.resolve(sourceRoot)},platform:'node',bundle:true,write:false,format:'esm'});
const {ComponentSeparator,encodeExactSound,extractReference} = await import('data:text/javascript;base64,'+
  Buffer.from(browserModules.outputFiles[0].contents).toString('base64'));

const rate=48000, frames=rate*4, block=128;
const references=Array.from({length:8},(_,j)=>{
  let seed=independent?(0x9e3779b9^Math.imul(41+j,131071)):0x1badf00d+j;
  const waveform=Float32Array.from({length:independent?10080:12000},(_,i)=>{
    seed=(Math.imul(seed,1664525)+1013904223)>>>0;
    if(independent)return (.31*Math.cos(i*(.0743+j*.0085))+.69*(seed/2147483648-1))*Math.exp(-i/(2600+j*111));
    return (.4*Math.sin(i*(.1+j*.004)) + .6*(seed/2147483648-1))*Math.exp(-i/3600);
  });
  return {waveform,sound:encodeExactSound(waveform)};
});
const rows=[];
if(fixtureFolder){
  await mkdir(fixtureFolder,{recursive:true});
  const values=references.map((r,index)=>({id:'tone-'+index,name:'Local synthetic '+index,enabled:true,level:0,
    exact:r.sound,spectra:extractReference(r.waveform,r.waveform)}));
  await writeFile(path.join(fixtureFolder,'reference-controls.json'),JSON.stringify(values));
}
for (const count of variant==='original-routing'?[0,1,4,5,6,7,8]:[0,1,4,8]) {
  const processor=new ComponentSeparator(rate);
  processor.setLevels({gunshot:.15,explosion:.15,fragment:.15});
  processor.setRepeatedSounds(references.slice(0,count).map(ref=>({sound:ref.sound,amount:1})));
  const left=Float32Array.from({length:frames},(_,i)=>independent
    ? .043*Math.sin(i*.0257)+.026*Math.cos(i*.0591)
    : .045*Math.sin(i*.031)+.026*Math.cos(i*.052));
  const right=Float32Array.from({length:frames},(_,i)=>independent
    ? .038*Math.cos(i*.0321)+.030*Math.sin(i*.0671)
    : .036*Math.cos(i*.028)+.034*Math.sin(i*.055));
  const stems=variant&&fixtureFolder&&count===8?references.map(()=>new Float32Array(frames)):null;
  const offsets=independent?[0,53,131,197,284,392,450,557]:Array(8).fill(0);
  const firstOnset=independent?19031:16384,period=independent?20992:24000;
  for(let start=firstOnset;start+12000<frames;start+=period) {
    for(const [id,ref] of references.slice(0,count).entries()){
      const leftGain=independent ? .041+.002*(id%3) : .04;
      const rightGain=independent ? .050-.003*(id%4) : .035;
      for(let i=0;i<ref.waveform.length;i++) {
        const pos=start+offsets[id]+i;
        left[pos]+=leftGain*ref.waveform[i];
        right[pos]+=rightGain*ref.waveform[i];
        if(stems)stems[id][pos]=(leftGain+rightGain)*.5*ref.waveform[i];
      }
    }
  }
  if(fixtureFolder){
    // Interleaved stereo PCM, generated from the same workload used by the Node probe.
    const pcm=new Float32Array(2*frames);
    for(let i=0;i<frames;i++){pcm[i*2]=left[i];pcm[i*2+1]=right[i];}
    await writeFile(path.join(fixtureFolder,'mixture-'+count+'.f32'),Buffer.from(pcm.buffer));
    if(stems)for(const [id,stem] of stems.entries())await writeFile(path.join(fixtureFolder,'stem-'+id+'.f32'),Buffer.from(stem.buffer));
    continue;
  }
  const lout=new Float32Array(block),rout=new Float32Array(block);
  for(let i=0;i<640;i++)processor.process(left.subarray(0,block),right.subarray(0,block),lout,rout);
  const elapsed=[];let total=0;
  for(let i=0;i<frames;i+=block){
    const l=left.subarray(i,i+block),r=right.subarray(i,i+block);
    const start=performance.now();processor.process(l,r,lout,rout);const ms=performance.now()-start;
    elapsed.push(ms);total+=ms;
  }
  elapsed.sort((a,b)=>a-b);
  rows.push({exactReferences:count,simultaneousEffects:count,realTimePercent:100*total/(1000*frames/rate),
    p99BlockMs:elapsed[Math.floor(.99*elapsed.length)],blocksOverAudioTime:elapsed.filter(ms=>ms>1000*block/rate).length,
    totalBlocks:elapsed.length});
}
if(!fixtureFolder)await writeFile(output,JSON.stringify({sampleRate:rate,stereo:true,blockSize:block,secondsPerCondition:frames/rate,
  processor:cpus()[0].model,node:process.version,
  method:'Warm portable processing only, native 128-sample calls. Three built-in effects remain at 15%. Each exact example has distinct synthesized carrier and noise, all registered effects recur at once every half second. No user recordings or protected fixtures.',
  rows},null,2)+'\n');
if(!fixtureFolder)console.table(rows);
