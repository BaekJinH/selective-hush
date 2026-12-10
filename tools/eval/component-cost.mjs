import { build } from 'esbuild';
import { writeFileSync } from 'node:fs';
import { cpus } from 'node:os';
const result=await build({entryPoints:['packages/engine/src/component-separator.ts'],bundle:true,platform:'node',format:'esm',write:false});
const {ComponentSeparator}=await import('data:text/javascript;base64,'+Buffer.from(result.outputFiles[0].contents).toString('base64'));
const rate=48000, trials=[];
for (let j=0;j<3;j++) {
  const dsp=new ComponentSeparator(rate);
  dsp.setLevels({gunshot:0,explosion:.15,fragment:.15,dog_bark:.3});
  const l=Float32Array.from({length:128},(_,i)=>.12*Math.sin(i*.083)+.02*Math.sin(i*2.01));
  const r=Float32Array.from(l,(_,i)=>.06*Math.sin(i*.091)+.03*Math.cos(i*.55));
  const outL=new Float32Array(128),outR=new Float32Array(128);
  for(let i=0;i<384;i++) dsp.process(l,r,outL,outR);
  const times=[], start=performance.now(), count=rate*8/128;
  for(let i=0;i<count;i++) {
    const at=performance.now();
    dsp.process(l,r,outL,outR);
    times.push(performance.now()-at);
  }
  const elapsed=performance.now()-start;
  times.sort((a,b)=>a-b);
  trials.push({audioSeconds:8,elapsedMs:elapsed,singleThreadRealTimeFraction:elapsed/8000,p95BlockMs:times[Math.floor(.95*count)],p99BlockMs:times[Math.floor(.99*count)],maxBlockMs:times[count-1]});
}
const out={processor:cpus()[0].model,node:process.version,sampleRate:rate,blockSamples:128,fftSamples:512,stereo:true,selected:['gunshot','explosion','fragment','dog_bark'],method:'Node synchronous warmed stereo engine microbenchmark, no browser/capture/worker or custom reference. JS process wall time over simulated playback duration.',trials};
writeFileSync(process.argv[2] ?? 'eval/component-preview/portable-cost.json',JSON.stringify(out,null,2)+'\n');
console.log(out);
