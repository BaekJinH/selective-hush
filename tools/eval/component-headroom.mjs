// A steady tone separates clipping-induced distortion from separation errors.
import { build } from 'esbuild';
import { writeFile } from 'node:fs/promises';

const code = await build({entryPoints:['packages/engine/src/component-mixer.ts'],
  bundle:true, platform:'node', format:'esm', write:false});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(code.outputFiles[0].contents).toString('base64');
const { StereoComponentMixer } = await import(moduleUrl);
const rate = 48000;
const hz = 750;
const mixer = new StereoComponentMixer(rate);
const old = [];
const smooth = [];
const signal = t => Math.sin(2*Math.PI*hz*t/rate);
for (let i=0; i<rate+mixer.latencySamples; i++) {
  const dry = Math.fround(.72*signal(i));
  mixer.push(dry,dry,dry,dry);
  const aligned = i-mixer.latencySamples;
  if (aligned >= rate/2) {
    old.push(Math.max(-1,Math.min(1,2*Math.fround(.72*signal(aligned)))));
    smooth.push(mixer.left);
  }
}
function measure(samples) {
  const amplitude = 2*samples.reduce((s,x,i)=>s+x*signal(i),0)/samples.length;
  let residualPower = 0;
  let peak = 0;
  for (const [i,y] of samples.entries()) {
    peak = Math.max(peak,Math.abs(y));
    residualPower += (y-amplitude*signal(i))**2;
  }
  return {peak, fundamentalAmplitude:amplitude, achievedGainDb:20*Math.log10(amplitude/.72),
    residualToFundamentalDb:10*Math.log10((residualPower/samples.length)/(amplitude**2/2))};
}
const result = {sampleRate:rate,frequencyHz:hz,originalAmplitude:.72,requestedGain:2,
  steadyDurationSeconds:smooth.length/rate, addedDelaySamples:mixer.latencySamples,
  method:'Perfect target estimate, no background, no model. Same dry input at 200%. Last 0.5 seconds, no normalization.',
  previousPerSampleCap:measure(old),smoothComponentLimit:measure(smooth)};
await writeFile('eval/selective-layered/headroom.json',JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(result));
