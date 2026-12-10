// All inputs are synthetic metadata. No audio, inference, or release marker is opened.
import assert from 'node:assert/strict';
import { test } from 'vitest';
import { assertSceneIntervals, assertSeparate, checkKnownRegion, gates, requireExposure, summary,
  validatePlacement, validateSceneQueue, verifyDevelopmentRows } from './r5-measure.mjs';
import { rules, scoreStarts } from './r5-truth.mjs';

const sha = 'a'.repeat(64);
const source = {file:'audio/anonymous.wav',sha256:sha,samples:960000,durationMs:60000};
const truth = {...source,reviewed:true,events:[],uncertain:[]};

test('queue binds each reviewed waveform and its duration to its source',()=>{
  const sources=new Map([[source.file,source]]);
  validateSceneQueue([source],sources,[truth]);
  assert.throws(()=>validateSceneQueue([{...source,sha256:'b'.repeat(64)}],sources,[truth]));
  assert.throws(()=>validateSceneQueue([source],sources,[{...truth,durationMs:80000}]));
  assert.throws(()=>validateSceneQueue([source,source],sources,[truth]));
});

test('source separation allows a common publisher but rejects the same original under another URL or encoding field',()=>{
  const a={source:'https://example.org/scene1',author:'Press',publisherUrl:'<third-party-video-url-removed>',publisherMediaSha256:sha};
  const b={source:'https://example.org/scene2',author:'Press',publisherUrl:'<third-party-video-url-removed>'};
  assertSeparate([a],[b]);
  assert.throws(()=>assertSeparate([a],[{...b,source:'<third-party-video-url-removed>'}]));
  assert.throws(()=>assertSeparate([a],[{...b,lfsSha256:sha}]));
});

test('overlapping excerpts from the same original cannot count twice',()=>{
  const row=(start)=>({source:{originalSha1:'a'.repeat(40),sourceStartSec:start,durationMs:80000}});
  assertSceneIntervals([row(5),row(85)]);
  assert.throws(()=>assertSceneIntervals([row(5),row(84)]));
});

test('review eligibility is checked before reservation using clean time by genre',()=>{
  const rows=['conversation','game','vlog'].flatMap(genre=>Array.from({length:10},()=>({source:{genre},truth})));
  requireExposure(rows);
  assert.throws(()=>requireExposure(rows.slice(1)));
  const excluded=rows.map((row,i)=>i===0 ? {...row,truth:{...truth,uncertain:[{onsetMs:0,offsetMs:60000}]}} : row);
  assert.throws(()=>requireExposure(excluded));
});

test('foreground labels must match independent source bounds and actual duration',()=>{
  const label={id:'gunshot',onsetMs:1000,offsetMs:1280};
  const s={...source,label:label.id,group:label.id,onsetMs:1000,offsetMs:1280};
  validatePlacement(label,s);
  assert.throws(()=>validatePlacement({...label,id:'explosion'},s));
  assert.throws(()=>validatePlacement(label,{...s,samples:16000}));
});

test('known matched span requires compatible review or explicit uncertain coverage throughout',()=>{
  const match={startMs:12,endMs:25,label:'explosion'};
  assert.throws(()=>checkKnownRegion(truth,match));
  assert.throws(()=>checkKnownRegion({...truth,events:[{id:'gunshot',onsetMs:10,offsetMs:30}]},match));
  checkKnownRegion({...truth,events:[{id:'explosion',onsetMs:12,offsetMs:19}],uncertain:[{onsetMs:19,offsetMs:25}]},match);
});

test('preflight rejects an incomplete dev evidence file even if summary gates say PASS',()=>{
  const input={split:'dev',files:[],gates:{a3:true}};
  assert.throws(()=>verifyDevelopmentRows({},input,{rows:[{source}]}));
});

test('serialized per-window counts and gate denominators must reproduce from the same dev rows',()=>{
  const core={CLASS_IDS:rules.targetClasses};
  const scene={...source,genre:'game'};
  const value={...scoreStarts([],truth),episodes:[]};
  const fake={file:source.file,group:'scenes',sha256:sha,genre:'game',
    windows:Math.max(0,1+Math.floor((scene.samples-15600)/1600)),scoreSha256:sha};
  const names=['r3','r4','r5'];
  for (const n of names) fake[n]={on:value,off:value};
  const files=[fake], metrics=Object.fromEntries(names.map(n=>[n,summary(core,files,n)]));
  const input=JSON.parse(JSON.stringify({split:'dev',files,metrics,gates:gates(metrics)}));
  const manifest={rows:[{group:'scenes',source:scene,truth,label:{file:source.file}}]};
  verifyDevelopmentRows(core,input,manifest);
  input.files[0].r5.on.cleanMs++;
  assert.throws(()=>verifyDevelopmentRows(core,input,manifest));
});
