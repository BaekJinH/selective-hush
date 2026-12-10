// Compare exact-repeat removal to the known clean bed on existing development material.
import { build } from 'esbuild';
import { readFile, writeFile } from 'node:fs/promises';
import { performance } from 'node:perf_hooks';

const bundle = await build({stdin:{contents:`
  export * from './packages/engine/src/component-separator';
  export * from './apps/extension/src/component-reference/exact';
`, resolveDir:process.cwd()},bundle:true,write:false,format:'esm',platform:'node'});
const {ComponentSeparator, encodeExactSound} = await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
const load = async name => {
  const buf = await readFile('work/component-reference/'+name+'.f32');
  return new Float32Array(buf.buffer.slice(buf.byteOffset,buf.byteOffset+buf.byteLength));
};
const [ref,bed,same,other] = await Promise.all(['reference','bed','same','different'].map(load));
const sound = encodeExactSound(ref);
const rows=[];
for (const [condition,fx] of [['same',same],['different',other],['clean',new Float32Array(bed.length)]]) {
  for(const level of [0,.15]) {
    const mix=bed.map((x,i)=>x+fx[i]), model=new ComponentSeparator(48000), n=model.latencySamples;
    model.setLevels({});
    model.setRepeatedSounds([{sound,amount:1-level}]);
    const dry=new Float32Array(bed.length+n); dry.set(mix);
    const wet=new Float32Array(dry.length), right=new Float32Array(dry.length);
    const start=performance.now();
    model.process(dry,dry,wet,right);
    const wallMs=performance.now()-start;
    let first=0,residual=0,total=0,earlyTotal=0,unwanted=0,peak=0;
    for(const v of fx) peak=Math.max(peak,Math.abs(v));
    const onset=fx.findIndex(v=>Math.abs(v)>peak*.01);
    for(let i=0;i<mix.length;i++) {
      const error=wet[i+n]-bed[i], relative=i-onset;
      residual+=error*error; total+=fx[i]*fx[i];
      unwanted=Math.max(unwanted,Math.abs(wet[i+n]-mix[i]));
      if((relative>=0 && relative<960)||(relative>=57600 && relative<58560)){
        first+=error*error;earlyTotal+=fx[i]**2;
      }
    }
    rows.push({condition,level,wallMs,sampleRate:48000,samples:mix.length,
      maxAbsoluteChange:unwanted,residualToDryTargetDb:total?10*Math.log10(Math.max(1e-25,residual)/total):null,
      first20ResidualToDryTargetDb:earlyTotal?10*Math.log10(Math.max(1e-25,first)/earlyTotal):null});
  }
}
await writeFile('eval/components-r2/exact-development.json',JSON.stringify({
  method:'Two source-aligned occurrences with concurrent recorded dialogue and score. Residual includes any output difference from the known clean bed. Different-author and clean cases are specificity controls for the identical recording mode.',
  sources:JSON.parse(await readFile('work/component-reference/sources.json','utf8')),rows
},null,2)+'\n');
console.table(rows);
