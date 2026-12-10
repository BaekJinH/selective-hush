// Numerical development replay of the two unmodified bundled worklets. Node supplies
// only the AudioWorklet constructor, sample rate, port sink and registration API.
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';

const [folder,controls,output]=process.argv.slice(2);
const manifest=JSON.parse(fs.readFileSync(path.join(folder,'inputs.json'),'utf8'));
const active=JSON.parse(fs.readFileSync(controls,'utf8')).slice(0,4);
const block=128,delay=512;
const hash=b=>createHash('sha256').update(b).digest('hex');
const results=[];
for(const input of manifest.inputs){
  const raw=fs.readFileSync(path.join(folder,input.file));
  const original=new Float32Array(raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength));
  const renders=[];
  for(const archive of manifest.archives){
    const bundle=fs.readFileSync(path.join(folder,archive.file));
    let Processor;
    class Worklet{constructor(){this.port={postMessage(){}};}}
    new Function('sampleRate','AudioWorkletProcessor','registerProcessor',bundle.toString())(
      48000,Worklet,(name,p)=>{if(name!=='hush-components')throw Error(name);Processor=p;});
    const processor=new Processor({processorOptions:{levels:{gunshot:.15,explosion:.15,fragment:.15},references:active}});
    const result=new Float32Array(original.length),left=new Float32Array(block),right=new Float32Array(block);
    for(let i=0;i<original.length;i+=block){
      const x=original.subarray(i,i+block);
      if(x.length!==block)throw Error('Unaligned development capture');
      processor.process([[x,x]],[[left,right]]);
      for(let k=0;k<block;k++)result[i+k]=(i+k<delay?0:original[i+k-delay])+(left[k]+right[k])*.5;
    }
    renders.push(result);
    fs.writeFileSync(path.join(folder,input.id+'-wet-'+archive.version+'.f32'),Buffer.from(result.buffer));
  }
  let max=0,differences=0;
  for(let j=0;j<original.length;j++){
    const difference=Math.abs(renders[0][j]-renders[1][j]);max=Math.max(max,difference);if(difference)++differences;
  }
  results.push({id:input.id,frames:original.length,drySha256:hash(raw),maxAbsDifference:max,
    unequalFrames:differences,outputSha256:renders.map(x=>hash(Buffer.from(x.buffer)))});
}
fs.writeFileSync(output,JSON.stringify({sampleRate:48000,delaySamples:delay,source:'Real recorded pre-extension generated development tab input, downmixed to mono by the simultaneous tap. Fed into both channels, four identical registrations, normal model selection. Port output is correction; add identically delayed dry. No physical or browser timing simulated.',...manifest,results},null,2)+'\n');
