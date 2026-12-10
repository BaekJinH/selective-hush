/** Replay calibrated dry PCM using the frozen production engine, one gain setting per pass. */
import { execFileSync } from 'node:child_process';
import { build } from 'esbuild';
import { readFileSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const folder=resolve(process.argv[2]);
const control=JSON.parse(readFileSync(join(folder,'control.json'),'utf8'));
execFileSync('git',['diff','--exit-code',control.sourceCommit,'--','packages/engine/src']);
const artifact=join(folder,'engine.mjs');
await build({entryPoints:['packages/engine/src/component-separator.ts'],write:true,bundle:true,
  format:'esm',platform:'node',outfile:artifact});
const {ComponentSeparator,COMPONENT_IDS}=await import(pathToFileURL(artifact).href);
const bytes=readFileSync(join(folder,'input.f32'));
const dry=new Float32Array(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength));
const levels=[
  ['native-default',{gunshot:.15,explosion:.15,fragment:.15}],
  ['everything',Object.fromEntries(COMPONENT_IDS.map(id=>[id,0]))],
  ...COMPONENT_IDS.map(id=>[id,{[id]:0}]),
];
for (const [mode,setting] of levels) {
  const renderer=new ComponentSeparator(48000);
  renderer.setLevels(setting);
  const length=control.phase+dry.length+renderer.latencySamples*2;
  const input=new Float32Array(length), left=new Float32Array(length), right=new Float32Array(length);
  input.set(dry,control.phase);
  // Observe the pre-refinement ownership without touching the callback output.
  // This intermediate layer is diagnostic and is never used for playback.
  let priors;
  if (mode==='native-default') {
    const bins=renderer.fftSize/2+1;
    priors=new Float32Array(Math.floor(length/(renderer.fftSize/2))*bins);
    let frame=0;
    renderer.setResidualMask(()=>{
      const channel=renderer.left;
      const {lower,fraction}=channel.grid;
      for (let k=0;k<bins;k++) {
        const lo=lower[k];
        if (lo<0) continue;
        const hi=Math.min(lo+1,channel.bandImpact.length-1);
        priors[frame*bins+k]=channel.bandImpact[lo]+fraction[k]*(channel.bandImpact[hi]-channel.bandImpact[lo]);
      }
      frame++;
    });
  }
  renderer.process(input,input,left,right);
  if (priors) writeFileSync(join(folder,'pre-refinement.f32'),Buffer.from(priors.buffer));
  const start=control.phase+control.preroll+renderer.latencySamples;
  const actual=left.subarray(start,start+dry.length-control.preroll);
  writeFileSync(join(folder,mode+'.f32'),Buffer.from(actual.buffer,actual.byteOffset,actual.byteLength));
}
