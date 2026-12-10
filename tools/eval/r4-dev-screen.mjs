import {writeFile} from 'node:fs/promises';
import {configured,leakGroup,replay} from './release-replay.mjs';
import {developmentRows,pinnedCore} from './r4-dev-data.mjs';
import {markFeatures} from './r4-dev-onsets.mjs';

const core=await pinnedCore();
const {rows,labelsHash}=await developmentRows(core);
for(const r of rows)markFeatures(r);

// Compare interventions against exactly the same pinned r3 engine and YAMNet
// windows. Only this dev harness can mask a candidate feature/score. Raw A2
// scores remain available in dev-diagnosis.json.
function candidateCore(guard,confirm) {
  return {...core,Engine:class extends core.Engine {
    constructor(config) {
      super(config);
      this.cfg=config; this.family='other'; this.streak={}; this.admitted={}; this.last=-Infinity;
    }
    pushAnalyzedFrames(frames,start,end) {
      if (!guard || !frames.length) return super.pushAnalyzedFrames(frames,start,end);
      const penalty=this.family==='other'?0:guard.family;
      const accepted=frames.map(f=>f.localRise>=guard.local+penalty || f.highRise>=guard.high+penalty ?
        f : {...f,impactRiseDb:-Infinity});
      super.pushAnalyzedFrames(accepted,start,end);
    }
    pushDetection(d) {
      this.family=d.topFamily??'other';
      if(!confirm) return super.pushDetection(d);
      if(d.tEndMs-this.last>150) {this.streak={};this.admitted={};}
      this.last=d.tEndMs;
      const scores={...d.scores};
      for (const id of Object.keys(scores)) {
        const rule=this.cfg.rules[id],score=scores[id];
        if (!rule.enabled || score<rule.threshold) {
          this.streak[id]=0;this.admitted[id]=false;continue;
        }
        this.streak[id]=(this.streak[id]??0)+1;
        const conflict=this.family!=='other' || confirm.all;
        const minimum=conflict?confirm.windows:confirm.otherWindows??1;
        if (!this.admitted[id] && score<Math.min(1,rule.threshold+confirm.margin) && this.streak[id]<minimum) {
          delete scores[id];
        } else this.admitted[id]=true;
      }
      super.pushDetection({...d,scores});
    }
  }};
}

function score(guard,confirm) {
  const candidate=candidateCore(guard,confirm);
  const neg=[],pos=[];
  for(const r of rows) {
    const negative=r.id==='negative',cfg=configured(core,negative?core.CLASS_IDS:[r.id],true);
    if(guard) cfg.transientGuard.impact={minDbfs:guard.floor,riseDb:guard.band};
    const result=replay(candidate,r,cfg);
    (negative?neg:pos).push({id:r.id,...result});
  }
  return {guard,confirm,A3:neg.reduce((s,r)=>s+r.episodes,0),
    A4:leakGroup(pos.filter(r=>core.TRANSIENT_IDS.includes(r.id))),
    perClass:Object.fromEntries(core.CLASS_IDS.map(id=>[id,leakGroup(pos.filter(r=>r.id===id))]))};
}

const confirmations=[null];
for(const windows of [2,3,5]) for(const margin of [.10,.20]) {
  confirmations.push({windows,margin,all:false});
}
for(const windows of [3,5]) for(const margin of [.10,.20]) {
  confirmations.push({windows,margin,all:true});
}
confirmations.push({windows:5,margin:.20,all:false,otherWindows:2});
const guards=[null,
  {floor:-18,band:12,local:24,high:90,family:6},
  {floor:-18,band:12,local:27,high:90,family:6},
  {floor:-18,band:15,local:27,high:18,family:6},
  {floor:-18,band:15,local:24,high:18,family:6},
  {floor:-18,band:15,local:24,high:15,family:6},
  {floor:-16,band:15,local:27,high:18,family:6}
];
const trials=[];
for(const guard of guards) for(const confirm of confirmations) trials.push(score(guard,confirm));
await writeFile('eval/r4/dev-search.json',JSON.stringify({labelsHash,guards,confirmations,trials},null,2)+'\n');
