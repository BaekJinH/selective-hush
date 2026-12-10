// Development CPU measurement of the exact portable callback at two native rates.
// Excludes tabCapture, OS audio, popup and Chrome scheduling.
import { readFile, writeFile } from 'node:fs/promises';
import { cpus } from 'node:os';
import { createHash } from 'node:crypto';
import { build } from 'esbuild';

const code=await build({entryPoints:['packages/engine/src/selective-gunshot.ts'],bundle:true,
  platform:'node',format:'esm',write:false});
const {SelectiveGunshot}=await import('data:text/javascript;base64,'+Buffer.from(code.outputFiles[0].contents).toString('base64'));
const results=[];
for(const rate of [44100,48000]) {
  const engine=new SelectiveGunshot(rate);
  engine.setArmed(true); engine.setTargetGain(.15);
  const chunk=128, deadline=chunk*1000/rate;
  const left=new Float32Array(chunk),right=new Float32Array(chunk);
  const outLeft=new Float32Array(chunk),outRight=new Float32Array(chunk);
  let seed=123456;
  function random() { seed=(Math.imul(1664525,seed)+1013904223)>>>0; return seed/2**32-.5; }
  for(let j=0;j<chunk;j++) {left[j]=random()*.4;right[j]=random()*.4;}
  for(let k=0;k<Math.ceil(rate/chunk);k++) engine.process(left,right,outLeft,outRight);
  const blocks=Math.ceil(rate*30/chunk), measurements=new Float64Array(blocks);
  const start=process.cpuUsage();
  for(let i=0;i<blocks;i++) {
    const t=performance.now();
    engine.process(left,right,outLeft,outRight);
    measurements[i]=performance.now()-t;
  }
  const cpu=process.cpuUsage(start), seconds=blocks*chunk/rate;
  measurements.sort();
  const quantile=q=>measurements[Math.floor((blocks-1)*q)];
  results.push({sampleRate:rate,seconds,quantum:chunk,deadlineMs:deadline,
    medianMs:quantile(.5),p99Ms:quantile(.99),maxMs:quantile(1),
    overDeadline:measurements.filter(ms=>ms>deadline).length,blocks,
    oneCorePercent:(cpu.user+cpu.system)/1e6/seconds*100,latencySamples:engine.latencySamples});
}
const artifact=await readFile('dist/selective-gunshot/selective-hush.zip');
const report={archiveSha256:createHash('sha256').update(artifact).digest('hex'),
  method:'Node callback only, 1 second warmup then 30 seconds stereo PCM per rate; 128 sample blocks. Wall-time outliers include OS scheduling.',
  machine:cpus()[0].model,node:process.version,results};
await writeFile(process.argv[2] ?? 'eval/selective-context/portable-cost.json',JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(results));
