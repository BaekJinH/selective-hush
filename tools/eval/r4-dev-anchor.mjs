import {writeFile} from 'node:fs/promises';
import {configured,leakGroup,loadCore,replay} from './release-replay.mjs';
import {developmentRows,developmentStressRows} from './r4-dev-data.mjs';

// One extra development probe. A weak conflicting classifier hit may bypass
// the five-window delay if the newer half of its own window contains a clear
// rise in both full-band and >2 kHz energy. Preserve family, raw scores and A2.
const core=await loadCore();
const candidate={...core,Engine:class extends core.Engine {
  constructor(cfg) {super(cfg); this.cfg=cfg; this.cues=[];}
  pushAnalyzedFrames(frames,start,end) {
    for (const f of frames) if (f.rmsDbfs>=-24 && f.localRiseDb>=12 && f.highRiseDb>=12) this.cues.push(f.endMs);
    while(this.cues.length && this.cues[0]<end-1000) this.cues.shift();
    super.pushAnalyzedFrames(frames,start,end);
  }
  pushDetection(d) {
    const midpoint=(d.tStartMs+d.tEndMs)/2;
    if (d.topFamily==='other' || !this.cues.some(t=>t>=midpoint && t<=d.tEndMs)) return super.pushDetection(d);
    const scores={...d.scores};
    for(const [id, score] of Object.entries(scores)) {
      const rule=this.cfg.rules[id];
      if(rule.enabled && score>=rule.threshold) scores[id]=Math.max(score,Math.min(1,rule.threshold+this.cfg.confirmation.instantMargin));
    }
    super.pushDetection({...d,scores});
  }
}};
function compare(rows) {
  const parts={};
  for(const [name,processor] of [['selected',core],['anchor',candidate]]) {
    const outcomes=rows.map(r=>({id:r.id,...replay(processor,r,configured(core,r.id==='negative'?core.CLASS_IDS:[r.id],true))}));
    parts[name]={episodes:outcomes.filter(r=>r.id==='negative').reduce((s,r)=>s+r.episodes,0),
      pooled:leakGroup(outcomes.filter(r=>core.TRANSIENT_IDS.includes(r.id))),
      byClass:Object.fromEntries(core.CLASS_IDS.map(id=>[id,leakGroup(outcomes.filter(r=>r.id===id))]))};
  }
  return parts;
}
const {rows,labelsHash}=await developmentRows(core);
const clean=compare(rows),mixed=compare(await developmentStressRows(core));
await writeFile('eval/r4/dev-anchor.json',JSON.stringify({labelsHash,method:'One causal development-only corroboration probe on original and +9 dB development mixes.',clean,mixed},null,2)+'\n');
console.log(JSON.stringify([clean.selected.episodes,clean.anchor.episodes,clean.anchor.pooled,mixed.selected.pooled,mixed.anchor.pooled]));
