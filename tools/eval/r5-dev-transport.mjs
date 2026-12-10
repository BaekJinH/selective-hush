import {execFileSync} from 'node:child_process';
import {mkdir,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {loadCore} from './release-replay.mjs';
import {DEV_ROOT,MIX_ROOT,developmentRows,developmentStressRows} from './r4-dev-data.mjs';
import {wetTimeline} from './r5-truth.mjs';
import {applyCandidateB} from './r5-candidate.mjs';
import {applyCandidateC} from './r5-candidate-c.mjs';

const core=await loadCore(), candidate={...core,defaultConfig:()=>applyCandidateB(core.defaultConfig())};
const precision={...core,defaultConfig:()=>applyCandidateC(core.defaultConfig())};
const {rows}=await developmentRows(core);
const active=await developmentStressRows(core);
const negative=rows.filter(r=>r.id==='negative');

function render(root,row,rate,scale) {
  let decoded;
  if(rate!==row.rate) {
    const pcm=execFileSync('ffmpeg',['-hide_banner','-loglevel','error','-i',path.join(root,row.file),
      '-ac','1','-ar',String(rate),'-f','f32le','pipe:1'],{maxBuffer:64*1024*1024});
    decoded=new Float32Array(pcm.buffer,pcm.byteOffset,Math.floor(pcm.length/4));
  }
  let clipped=0,total=0;
  const analyzer=new core.GuardAnalyzer(),ticks=row.ticks.map(t=>{
    const start=Math.round(t.start*rate/1000),end=Math.round(t.end*rate/1000);
    let block=decoded?decoded.subarray(start,end):t.block;
    if(scale!==1) block=Float32Array.from(block,x=>{
      total++;
      if(Math.abs(x*scale)>1)clipped++;
      return Math.max(-1,Math.min(1,x*scale));
    });
    const features=[];
    analyzer.push(block,rate,start*1000/rate,f=>features.push(f));
    return {...t,features};
  });
  return {row:{...row,ticks},clipped,total};
}

const experiments=[];
for(const [rate,scale] of [[16000,1],[44100,1],[48000,1],[16000,.5],[16000,2]]) {
  const totals={clipped:0,testedSamples:0};
  const stats=()=>({falseEpisodes:0,negativeReasons:{},negativeWetMs:0,mixedNew:0,mixedTimely:0,atTargetMs:0});
  const initial=stats(),preview=stats(),previewC=stats();
  for (const [set,root] of [[negative,DEV_ROOT],[active,MIX_ROOT]]) for(const input of set) {
    const {row,clipped,total}=render(root,input,rate,scale);
    totals.clipped+=clipped;totals.testedSamples+=total;
    for(const [processor,stat] of [[core,initial],[candidate,preview],[precision,previewC]]) {
      const neg=row.id==='negative';
      const result=wetTimeline(processor,row,neg?core.CLASS_IDS:[row.id],true,true);
      if(neg) {
        stat.falseEpisodes+=result.episodes.length;
        for(const e of result.episodes)stat.negativeReasons[e.reason]=(stat.negativeReasons[e.reason]??0)+1;
        stat.negativeWetMs+=result.reducedMs;
      } else {
        stat.mixedNew+=Number(result.firstNewEndpointMs!==null);
        stat.mixedTimely+=Number(result.firstNewEndpointMs!==null&&result.firstNewEndpointMs-row.onsetMs<=150);
        stat.atTargetMs+=result.atTargetMs;
      }
    }
  }
  const trial={rate,scale,...totals,initial,preview,previewC};
  experiments.push(trial);console.log(JSON.stringify(trial));
}
await mkdir('eval/r5',{recursive:true});
await writeFile('eval/r5/previous-dev-transport.json',JSON.stringify({
  method:'40 minutes of original r4 development negatives plus 80 prior development mixes. FFmpeg sample-rate conversion. Amplitude sweeps hard clip at ±1. The original identical 16 kHz classifier scores and arrivals are deliberately fixed to isolate acoustic-guard transport sensitivity.',
  experiments},null,2)+'\n');
