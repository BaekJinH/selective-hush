import assert from 'node:assert/strict';
import {test} from 'vitest';
import { review, scoreStarts, sumScenes, wetTimeline } from './r5-truth.mjs';

const truth = {reviewed:true, durationMs:1000,
  events:[{id:'gunshot',onsetMs:100,offsetMs:400},{id:'scream',onsetMs:300,offsetMs:500}],
  uncertain:[{onsetMs:450,offsetMs:600}]};

test('union exposure, overlapping labels, ambiguous starts and exclusive offset', () => {
  const row = scoreStarts([
    {onsetMs:10, offsetMs:80, reason:'transient'},
    {onsetMs:105, offsetMs:150, reason:'rule:gunshot'},
    {onsetMs:310, offsetMs:340, reason:'rule:chewing'},
    {onsetMs:460, offsetMs:490, reason:'rule:scream'},
    {onsetMs:600, offsetMs:630, reason:'rule:chewing'}
  ],truth);
  assert.deepEqual(row.byCause,{guard:1,classifier:1,fault:0});
  assert.equal(row.matched,2);
  assert.equal(row.wrongReason,1);
  assert.equal(row.unknown,1);
  assert.equal(row.cleanMs,500);
  assert.equal(row.cleanReducedMs,100);
  assert.equal(sumScenes([row,row]).per10min,row.per10min);
});

test('pending, invalid timestamps and unmapped labels cannot establish negative time', () => {
  assert.throws(() => review({...truth,reviewed:false}));
  assert.throws(() => review({...truth,events:[{id:'speech',onsetMs:5,offsetMs:6}]}));
  assert.throws(() => review({...truth,uncertain:[{onsetMs:-1,offsetMs:15}]}));
  const unknown = scoreStarts([],{...truth,uncertain:[{onsetMs:0,offsetMs:1000}]});
  assert.equal(unknown.per10min,null);
});

test('already ducked at onset is a conventional endpoint and a strict mixed miss', () => {
  class ScheduledEngine {
    now=0;
    constructor(cfg) {this.at=cfg.at;}
    gainTarget() {return this.now>=this.at ? {reason:'rule:scream',value:0.15,timeConstantMs:2}
      : {reason:'pass',value:1,timeConstantMs:300};}
    pushAnalyzedFrames(_,s,e) {this.now=e;}
  }
  const core = {CLASS_IDS:['scream'],Engine:ScheduledEngine,defaultConfig:() => ({at:5,rules:{scream:{threshold:.5}},transientGuard:{}})};
  const row = {id:'scream',durationMs:50,onsetMs:25,offsetMs:49,detections:[],
    ticks:Array.from({length:10},(_,i)=>({start:i*5,end:(i+1)*5,features:[]}))};
  assert.notEqual(wetTimeline(core,row,['scream']).firstEndpointMs,null);
  assert.equal(wetTimeline(core,row,['scream']).firstNewEndpointMs,null);
  assert.ok(wetTimeline(core,{...row,onsetMs:4},['scream']).firstNewEndpointMs > 4);
});
