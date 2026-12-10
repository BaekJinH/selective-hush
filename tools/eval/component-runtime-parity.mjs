import { build } from 'esbuild';
import { unzipSync } from 'fflate';
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [revision, fixtureFolder, output, override] = process.argv.slice(2);
if (!revision || !fixtureFolder || !output) {
  throw Error('Usage: node tools/eval/component-runtime-parity.mjs baseline-commit generated-stress-folder results.json');
}
const baselineCommit = execFileSync('git',['rev-parse',revision+'^{commit}'],{encoding:'utf8'}).trim();
const temp = await mkdtemp(path.join(os.tmpdir(),'hush-rt-parity-'));
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
os.setPriority(os.constants.priority.PRIORITY_BELOW_NORMAL);

async function load(root, name, candidateSource) {
  const extensions = path.resolve(root,'packages/engine/src').split(path.sep).join('/');
  const fixture = path.resolve('packages/engine/test/repeated-frames.ts').split(path.sep).join('/');
  const plugins = candidateSource ? [{name:'isolated-candidate',setup(builder) {
    builder.onResolve({filter:/^\.\/repeated-sound$/},()=>({path:path.resolve(candidateSource)}));
  }}] : [];
  const module = path.join(temp,name+'.mjs');
  await build({stdin:{contents:[
    `export {ComponentSeparator} from ${JSON.stringify(extensions+'/component-separator.ts')};`,
    `export {RepeatedSoundMatcher} from ${JSON.stringify(candidateSource ? path.resolve(candidateSource).split(path.sep).join('/') : extensions+'/repeated-sound.ts')};`,
    `export {repeatedFrames} from ${JSON.stringify(fixture)};`,
  ].join('\n'),resolveDir:process.cwd()},outfile:module,bundle:true,platform:'node',format:'esm',plugins});
  return import(pathToFileURL(module).href);
}

function render(engine, references, input, count) {
  const dsp=new engine.ComponentSeparator(48000);
  dsp.setLevels({gunshot:.15,explosion:.15,fragment:.15});
  dsp.setRepeatedSounds(references.slice(0,count).map(r=>({sound:r.exact,amount:1})));
  const stereo=new Float32Array(input.buffer,input.byteOffset,input.byteLength/4), frames=stereo.length/2;
  const left=Float32Array.from({length:frames},(_,i)=>stereo[2*i]);
  const right=Float32Array.from({length:frames},(_,i)=>stereo[2*i+1]);
  const outLeft=new Float32Array(frames),outRight=new Float32Array(frames),times=[];
  for(let i=0;i<640;i++) dsp.process(left.subarray(0,128),right.subarray(0,128),outLeft.subarray(0,128),outRight.subarray(0,128));
  for(let i=0;i<frames;i+=128) {
    const l=left.subarray(i,i+128),r=right.subarray(i,i+128),ol=outLeft.subarray(i,i+128),orr=outRight.subarray(i,i+128);
    const start=performance.now();
    dsp.process(l,r,ol,orr);
    times.push(performance.now()-start);
  }
  times.sort((a,b)=>a-b);
  return {bytes:Buffer.concat([Buffer.from(outLeft.buffer),Buffer.from(outRight.buffer)]),timing:{
    realTimePercent:100*times.reduce((a,b)=>a+b,0)/(1000*frames/48000),
    p95Ms:times[Math.floor(.95*times.length)],p99Ms:times[Math.floor(.99*times.length)],maxMs:times.at(-1),
    overDeadline:times.filter(v=>v>128/48).length,blocks:times.length,
  }};
}

try {
  const frozen=path.join(temp,'baseline');
  const archive=unzipSync(execFileSync('git',['archive','--format=zip',baselineCommit,'packages/engine/src'],{maxBuffer:12e6}));
  for(const [file,bytes] of Object.entries(archive)) {
    if(file.endsWith('/'))continue;
    const dest=path.join(frozen,file);
    await mkdir(path.dirname(dest),{recursive:true});await writeFile(dest,bytes);
  }
  const previous=await load(frozen,'previous'),current=await load('.', 'current',override);
  const refs=JSON.parse(await readFile(path.join(fixtureFolder,'reference-controls.json'),'utf8'));
  const results={baselineCommit,processor:os.cpus()[0].model,node:process.version,
    sourceFixture:'tools/eval/component-reference-cost.mjs generated reference-controls.json and mixture-{0,1,4,8}.f32',
    timestamp:new Date().toISOString(),rate:48000,block:128,deadlineMs:128/48,
    method:'Alternating paired synchronous stereo renderer measurements, 640 warmup blocks then 4 s. Below-normal process priority. Includes ordinary class models. One process wall clock; no browser or physical output claims.',
    signedSamples:[],transitionChecks:[]};
  for(const rate of [8000,16000,44100,48000,96000,192000]) {
    const a=Buffer.from(previous.repeatedFrames(previous.RepeatedSoundMatcher,rate).buffer);
    const b=Buffer.from(current.repeatedFrames(current.RepeatedSoundMatcher,rate).buffer);
    results.transitionChecks.push({rate,microUnits:a.length/4,baseline:sha(a),candidate:sha(b),match:a.equals(b)});
  }
  for(const count of [0,1,4,8]) {
    const input=await readFile(path.join(fixtureFolder,'mixture-'+count+'.f32'));
    const runs=[];
    for(let trial=0;trial<3;trial++) {
      const pair=trial%2 ? [['candidate',current],['baseline',previous]] : [['baseline',previous],['candidate',current]];
      const values={};
      for(const [key,engine] of pair)values[key]=render(engine,refs,input,count);
      const a=values.baseline,b=values.candidate;
      runs.push({trial:trial+1,baseline:a.timing,candidate:b.timing,identical:a.bytes.equals(b.bytes),
        baselineSignedSha256:sha(a.bytes),candidateSignedSha256:sha(b.bytes),stereoSamples:a.bytes.length/4});
    }
    results.signedSamples.push({count,runs});
    console.log('references',count,'candidate p99',runs.map(r=>r.candidate.p99Ms.toFixed(2)).join('/'),'byte parity',runs.every(r=>r.identical));
  }
  await writeFile(output,JSON.stringify(results,null,2)+'\n');
  if(results.transitionChecks.some(x=>!x.match)||results.signedSamples.some(x=>x.runs.some(r=>!r.identical)))process.exitCode=1;
} finally {
  if(path.dirname(temp)!==path.resolve(os.tmpdir()) || !path.basename(temp).startsWith('hush-rt-parity-')) throw Error('Unexpected temporary directory');
  await rm(temp,{recursive:true,force:true});
}
