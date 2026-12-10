// Replay the tested mono audio through the frozen TypeScript separator in Node. The
// read-only observer records masks after prediction via the existing residual hook.
import { build } from 'esbuild';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { pathToFileURL } from 'node:url';

const dir=resolve(process.argv[2]);
const env=JSON.parse(readFileSync(join(dir,'control.json'),'utf8'));
const bundled=join(dir,'component-replay.mjs');
const separator=env.engineEntry || 'packages/engine/src/component-separator.ts';
await build({entryPoints:[separator],platform:'node',format:'esm',bundle:true,outfile:bundled});
const {ComponentSeparator}=await import(pathToFileURL(bundled).href);
const dryBytes=readFileSync(join(dir,'input.f32'));
const dry=new Float32Array(dryBytes.buffer.slice(dryBytes.byteOffset,dryBytes.byteOffset+dryBytes.byteLength));
for(const offset of env.offsets){
  const processor=new ComponentSeparator(48000);
  processor.setLevels(env.levels);
  const n=processor.fftSize,hop=n/2;
  const x=new Float32Array(offset+dry.length+n*2);
  x.set(dry,offset);
  const wet=new Float32Array(x.length), wetRight=new Float32Array(x.length);
  const masks=new Float32Array(Math.floor(x.length/hop)*(hop+1));
  let idx=0;
  processor.setResidualMask(()=>{
    const mask=processor.left.estimatedRemoval;
    masks.set(mask,idx);
    idx+=mask.length;
  });
  processor.process(x,x,wet,wetRight);
  if(idx!==masks.length)throw Error('Unexpected frame count');
  const observed=wet.subarray(offset+n+env.preroll,offset+n+dry.length);
  writeFileSync(join(dir,offset+'.wet.f32'),Buffer.from(observed.buffer,observed.byteOffset,observed.byteLength));
  writeFileSync(join(dir,offset+'.masks.f32'),Buffer.from(masks.buffer));
}
