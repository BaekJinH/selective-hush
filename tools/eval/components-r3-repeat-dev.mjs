import {build} from 'esbuild';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {resolve} from 'node:path';
import {execFileSync} from 'node:child_process';
let entry=process.argv[2]||'packages/engine/src/repeated-sound.ts';
const label=process.argv[3]||'candidate';
if(entry==='--previous'){
  entry='work/components-r3-repeat-dev/frozen-8fec8e8.ts';
  writeFileSync(entry,execFileSync('git',['show','8fec8e8:packages/engine/src/repeated-sound.ts']));
}
const bundle=await build({stdin:{contents:`export * from ${JSON.stringify(resolve(entry))};export * from './apps/extension/src/component-reference/exact';`,
  resolveDir:process.cwd()},bundle:true,format:'esm',write:false});
const {RepeatedSoundMatcher,encodeExactSound}=await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
const dir='work/components-r3-repeat-dev/',cases=JSON.parse(readFileSync(dir+'conditions.json'));
const load=file=>{const b=readFileSync(dir+file);return new Float32Array(b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength));};
const rows=[];
for(const c of cases){
  const ref=encodeExactSound(load(c.ref));
  const m=new RepeatedSoundMatcher([{sound:ref,amount:1}],48000,512);
  const bed=load(c.key+'-bed.f32'),fx=load(c.key+'-target.f32');
  let e=0,t=0,early=0,earlyTarget=0,maxChange=0,cleanError=0,tailError=0;
  for(let i=0;i<bed.length+512;i++){
    const dt=i-512,g=m.estimate(512,false),x=(bed[i]??0)+(fx[i]??0);
    m.push(x,x);
    if(dt<0)continue;
    const s=fx[dt],error=s-g;
    e+=error*error;t+=s*s;maxChange=Math.max(maxChange,Math.abs(g));
    if(!s)cleanError+=g*g;
    if(dt>=c.end)tailError+=g*g;
    if(dt>=c.start && dt<c.start+960){early+=error*error;earlyTarget+=s*s;}
  }
  rows.push({...c,wholeDb:t?10*Math.log10((e+1e-24)/t):null,
    earlyDb:earlyTarget?10*Math.log10((early+1e-24)/earlyTarget):null,maxChange,cleanError,tailError});
}
const median=k=>a=>{
  const v=a.map(r=>r[k]).filter(Number.isFinite).sort((x,y)=>x-y);
  return v.length ? (v[Math.floor((v.length-1)/2)]+v[Math.floor(v.length/2)])/2 : null;
};
const summary={};
for(const env of new Set(rows.map(r=>r.env))){
  const a=rows.filter(r=>r.env===env);summary[env]={n:a.length,medianWhole:median('wholeDb')(a),
    medianEarly:median('earlyDb')(a),wholeAndEarly6dB:a.filter(r=>r.wholeDb<=-6&&r.earlyDb<=-6&&r.wholeDb!==null).length,
    maxChange:Math.max(...a.map(r=>r.maxChange)),whole40dB:a.filter(r=>r.wholeDb!==null&&r.wholeDb<=-40).length};
}
mkdirSync('eval/components-r3',{recursive:true});
writeFileSync('eval/components-r3/repeat-dev-'+label+'.json',JSON.stringify({summary,rows},null,2)+'\n');
console.log(JSON.stringify(summary));
