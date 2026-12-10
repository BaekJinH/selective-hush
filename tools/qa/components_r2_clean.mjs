// Compare two immutable Git revisions against the registered continuous speech/music crops.
import {build} from 'esbuild';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {closeSync, createReadStream, mkdirSync, openSync, readFileSync, readSync, writeFileSync} from 'node:fs';
import {constants, setPriority} from 'node:os';
import {join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const [corpus='r2',revision]=process.argv.slice(2);
if(!['r2','r3'].includes(corpus)||(revision&&!/^[0-9a-f]{40}$/.test(revision))||(corpus==='r3'&&!revision))
  throw new Error('Use r2 for the original pair, or specify r2|r3 followed by the complete frozen successor commit');
const evidence=resolve('eval/components-'+corpus), work=resolve('work/components-'+corpus+'-clean');
const planBytes=readFileSync(join(evidence,'negative-plan.json'));
const plan=JSON.parse(planBytes), sources=JSON.parse(readFileSync(join(evidence,'negative-sources.json')));
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');
if (sha(planBytes)!==sources.planSha256) throw new Error('Source plan changed after decode');
setPriority(0,constants.priority.PRIORITY_BELOW_NORMAL);
const rate=48000, frame=960, block=8192;
const logDb=r=>10*Math.log10(Math.max(1e-15,r));

async function portable(commit) {
  const out=join(work,commit);
  mkdirSync(out,{recursive:true});
  const archive=join(out,'engine.tar');
  execFileSync('git',['archive','--format=tar','--output='+archive,commit,'packages/engine/src']);
  execFileSync('tar',['-xf',archive,'-C',out]);
  const bundle=join(out,'separator.mjs');
  await build({entryPoints:[join(out,'packages/engine/src/component-separator.ts')],
    platform:'node',format:'esm',bundle:true,outfile:bundle});
  return (await import(pathToFileURL(bundle).href)).ComponentSeparator;
}

async function digestFile(file){
  const h=createHash('sha256');
  for await (const bytes of createReadStream(file)) h.update(bytes);
  return h.digest('hex');
}

function readSource(source,Separator) {
  const dsp=new Separator(rate);
  dsp.setLevels(plan.selectors);
  const latency=dsp.latencySamples;
  const delayedL=new Float32Array(latency), delayedR=new Float32Array(latency);
  const input=Buffer.alloc(block*8), l=new Float32Array(block),r=new Float32Array(block);
  const outL=new Float32Array(block),outR=new Float32Array(block);
  const frames=[];
  let clock=0, frameSamples=0, dryEnergy=0, wetEnergy=0;
  function processBlock(n){
    dsp.process(l.subarray(0,n),r.subarray(0,n),outL.subarray(0,n),outR.subarray(0,n));
    for(let i=0;i<n;i++,clock++){
      const slot=clock%latency;
      const left=delayedL[slot],right=delayedR[slot];
      delayedL[slot]=l[i];delayedR[slot]=r[i];
      if(clock<latency)continue;
      dryEnergy+=left*left+right*right;
      wetEnergy+=outL[i]*outL[i]+outR[i]*outR[i];
      if(++frameSamples===frame){
        const original=logDb(dryEnergy/(frame*2));
        frames.push({active:original>=-45,change:logDb(wetEnergy/Math.max(1e-30,dryEnergy))});
        dryEnergy=wetEnergy=frameSamples=0;
      }
    }
  }
  const file=openSync(join(work,source.id+'.f32'),'r');
  try{
    for(;;){
      const bytes=readSync(file,input,0,input.length,null);
      if(!bytes)break;
      if(bytes%8)throw new Error('partial stereo sample');
      const samples=new Float32Array(input.buffer,input.byteOffset,bytes/4);
      for(let i=0;i<bytes/8;i++){l[i]=samples[i*2];r[i]=samples[i*2+1];}
      processBlock(bytes/8);
    }
  }finally{closeSync(file);}
  l.fill(0);r.fill(0);processBlock(latency);
  if(frameSamples||frames.length!==Math.round(source.seconds*50))throw new Error('Unexpected aligned duration');
  return frames;
}

function events(frames){
  const runs=[];
  for(let i=0;i<frames.length;){
    if(!frames[i].active||frames[i].change>-6){i++;continue;}
    const start=i;
    let minimum=frames[i].change;
    do{minimum=Math.min(minimum,frames[i++].change);}
    while(i<frames.length&&frames[i].active&&frames[i].change<=-6);
    if(i-start>=2)runs.push({startSec:start*.02,durationMs:(i-start)*20,minFrameDb:minimum});
  }
  return runs;
}

function median(values){
  if(!values.length)return null;
  const sorted=[...values].sort((a,b)=>a-b),m=sorted.length>>1;
  return (sorted[m]+sorted[(sorted.length-1)>>1])/2;
}

function summarize(cases){
  const active=cases.flatMap(c=>c.activeDb), ev=cases.flatMap(c=>c.events);
  const frames=cases.reduce((n,c)=>n+c.frames,0);
  const worst=values=>values.reduce((v,x)=>Math.min(v,x),Infinity);
  const mins=ev.map(x=>x.minFrameDb);
  return {minutes:frames/3000,activeMinutes:active.length/3000,activeFrames:active.length,
    medianActiveFrameDb:median(active),worstActiveFrameDb:active.length?worst(active):null,
    activeFramePercentAtMinus6:100*active.filter(x=>x<=-6).length/Math.max(1,active.length),
    starts:ev.length,startsPer10min:ev.length*30000/frames,
    medianEventMinimumDb:median(mins),worstEventMinimumDb:mins.length?worst(mins):null,
    longestEventMs:ev.reduce((n,x)=>Math.max(n,x.durationMs),0)};
}

const builds={};
const revisions=revision?[['candidate',revision]]:[['baseline',plan.baselineCommit],['candidate',plan.candidateCommit]];
for (const [name,commit] of revisions){
  const Separator=await portable(commit), runs=[];
  for(const source of sources.sources){
    const input=join(work,source.id+'.f32');
    if(await digestFile(input)!==source.float32Stereo48kSha256)throw new Error('Changed source '+input);
    const frames=readSource(source,Separator);
    const row={id:source.id,kind:source.kind,frames:frames.length,
      activeDb:frames.filter(f=>f.active).map(f=>f.change),events:events(frames)};
    runs.push(row);
    if(runs.length%20===0||source.kind==='music') console.log(name,runs.length,source.id);
  }
  builds[name]={commit,all:summarize(runs),speech:summarize(runs.filter(r=>r.kind==='speech')),
    music:summarize(runs.filter(r=>r.kind==='music')),
    recordings:runs.map(r=>({id:r.id,kind:r.kind,...summarize([r]),events:r.events}))};
  writeFileSync(join(work,(revision?commit+'-':name+'-')+'summary.json'),JSON.stringify(builds[name],null,2)+'\n');
}
const destination=revision?resolve('eval/components-r3',corpus==='r2'?'historical-negative-results.json':'negative-results.json'):join(evidence,'negative-results.json');
writeFileSync(destination,JSON.stringify({
  planSha256:sha(planBytes),sampleRate:rate,frameSamples:frame,minimumEventMs:40,thresholdDb:-6,
  dryActiveMinDbfs:-45,distinctMinutes:sources.sources.reduce((v,s)=>v+s.seconds/60,0),
  implementation:'Frozen portable engine in Node, same stereo independent-channel path. Warmup and tail align the known 512-sample delay, no raw audio leaves the computer.',builds},null,2)+'\n');
