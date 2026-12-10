import { mkdir, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { configured, measureRow, summarize } from './release-replay.mjs';
import { developmentRows, pinnedCore, R3 } from './r4-dev-data.mjs';

function scoreEvidence(detection, cfg, ids) {
  if (!detection) return null;
  const ratios = ids.map(id => ({id,score:detection.scores[id] ?? 0,threshold:cfg.rules[id].threshold}))
    .sort((a,b) => b.score/b.threshold - a.score/a.threshold);
  return {windowEndMs:detection.tEndMs,deliveredMs:Math.ceil(detection.arrives/5)*5,
    topFamily:detection.topFamily,mostLikely:ratios[0],aboveThreshold:ratios.filter(r=>r.score>=r.threshold)};
}

// Attribute the *first command* preceding each physical downward crossing. Both
// arms share the public transient reason in r3, so log their independent causal
// frame conditions as well as the exact command/worker ordering.
export function episodeTrace(core, row, cfg) {
  const engine = new core.Engine(cfg), guard = cfg.transientGuard;
  const ids = core.CLASS_IDS.filter(id=>cfg.rules[id].enabled);
  const hasBright = core.TRANSIENT_IDS.some(id=>cfg.rules[id].enabled);
  const hasImpact = ['gunshot','explosion'].some(id=>cfg.rules[id].enabled);
  const events = [];
  let sequence = 0, family = 'other', wasBright = false, wasImpact = false;
  let liveBright, liveImpact, pending, active;
  let wet = 1, quietMs = 0, spanMs=0, longestMs=0;
  for (const tick of row.ticks) {
    const target = engine.gainTarget();
    wet = target.value + (wet-target.value)*Math.exp(-(tick.end-tick.start)/target.timeConstantMs);
    if (wet<.95) {
      quietMs += tick.end - tick.start;
      spanMs+=tick.end-tick.start;
      longestMs=Math.max(longestMs,spanMs);
      if (!active) {
        if (!pending) throw Error('Unattributed crossing in ' + row.file);
        active = {...pending,crossedMs:tick.end,recoveredMs:null};
        events.push(active);
      }
    } else {
      spanMs=0;
      if (active) {
        active.recoveredMs = tick.end;
        active = undefined;
      }
    }
    for (const frame of tick.features) {
      const penalty = family==='other' ? 0 : 6;
      const bright = frame.rmsDbfs>=guard.minDbfs && frame.hfRatio>=guard.hfRatio && frame.riseDb>=guard.riseDb+penalty;
      const corroboration=guard.impact?.corroboration;
      const corroborated=!corroboration || frame.localRiseDb>=corroboration.localRiseDb+penalty ||
        frame.highRiseDb>=corroboration.highRiseDb+penalty;
      const impact = guard.impact && frame.impactDbfs>=guard.impact.minDbfs && frame.impactRiseDb>=guard.impact.riseDb+penalty && corroborated;
      const opportunity = {atMs:frame.endMs,family,...frame};
      if (guard.enabled && hasBright && bright && !wasBright) liveBright=opportunity;
      if (guard.enabled && hasImpact && impact && !wasImpact) liveImpact=opportunity;
      wasBright=bright; wasImpact=impact;
    }
    engine.pushAnalyzedFrames(tick.features,tick.start,tick.end);
    while (sequence<row.detections.length && row.detections[sequence].arrives<=tick.end) {
      const d = row.detections[sequence++];
      engine.pushDetection(d);
      family=d.topFamily;
      if (engine.gainTarget().reason.startsWith('rule:')) liveBright=liveImpact=undefined;
    }
    const next=engine.gainTarget();
    if (wet>=.95) {
      pending=undefined;
      if (next.value<1) {
        const current=f=>f && tick.end-f.atMs<guard.holdUntilClassifiedMs;
        const bright=current(liveBright), impact=current(liveImpact);
        const branch=next.reason!=='transient' ? next.reason :
          bright && impact ? 'bright+impact' : bright ? 'bright' : impact ? 'impact' : 'guard';
        pending={commandMs:tick.end,reason:next.reason,branch,
          feature:next.reason==='transient' ? {bright:bright?liveBright:null,impact:impact?liveImpact:null} : null,
          preceding:scoreEvidence(row.detections[sequence-1],cfg,ids),
          nextTwo:row.detections.slice(sequence,sequence+2).map(d=>scoreEvidence(d,cfg,ids))};
      }
    }
  }
  return {episodes:events.length,quietMs,longestMs,events};
}

// Describe completed threshold excursions for diagnosis. Runtime selection below
// must use only windows that had actually arrived when issuing a command.
function excursions(row, cfg, ids) {
  const runs=[];
  for (const id of ids) {
    const threshold=cfg.rules[id].threshold;
    let current;
    for (const d of row.detections) {
      const score=d.scores[id];
      if (score<threshold || score===undefined) {
        current=undefined;
        continue;
      }
      if (!current) {
        current={id,firstWindowEnd:d.tEndMs,firstArrivalMs:Math.ceil(d.arrives/5)*5,
          lastWindowEnd:d.tEndMs,firstScore:score,firstFamily:d.topFamily,peak:score,windows:0};
        runs.push(current);
      }
      current.lastWindowEnd=d.tEndMs;
      current.peak=Math.max(current.peak,score);
      current.windows++;
    }
  }
  return runs;
}

export function calibration(core) {
  const cfg=core.defaultConfig(), guard=cfg.transientGuard;
  return {med:Object.fromEntries(core.CLASS_IDS.map(id=>[id,cfg.rules[id].threshold])),
    riseDb:guard.riseDb,minDbfs:guard.minDbfs,hfRatio:guard.hfRatio,holdMs:cfg.holdMs,
    detectionEndOffsetMs:cfg.detectionEndOffsetMs};
}

export function realized(core,row,cfg) {
  const engine=new core.Engine(cfg);
  let wet=1,index=0,atOnset=null,atTargetMs=0,reducedMs=0;
  let firstTarget=null;
  const gain=(input,target,delta)=>target.value+(input-target.value)*Math.exp(-delta/target.timeConstantMs);
  for (const tick of row.ticks) {
    const command=engine.gainTarget();
    const start=Math.max(tick.start,row.onsetMs), end=Math.min(tick.end,row.offsetMs);
    if (start<end) {
      const initial=gain(wet,command,start-tick.start), final=gain(wet,command,end-tick.start);
      if (atOnset===null) atOnset=initial;
      function below(level) {
        if (Math.max(initial,final)<=level) return end-start;
        if (Math.min(initial,final)>level) return 0;
        const crossing=-command.timeConstantMs*Math.log((level-command.value)/(initial-command.value));
        return final<=level ? end-start-crossing : crossing;
      }
      atTargetMs+=below(.20);
      reducedMs+=below(.95);
      if (firstTarget===null && Math.min(initial,final)<=.20) {
        firstTarget=start-row.onsetMs + (initial<=.20 ? 0 :
          -command.timeConstantMs*Math.log((.20-command.value)/(initial-command.value)));
      }
    }
    wet=gain(wet,command,tick.end-tick.start);
    engine.pushAnalyzedFrames(tick.features,tick.start,tick.end);
    while (index<row.detections.length && row.detections[index].arrives<=tick.end) engine.pushDetection(row.detections[index++]);
  }
  const durationMs=row.offsetMs-row.onsetMs;
  return {gainAtOnset:atOnset,timeToTargetMs:firstTarget,
    msAtTarget:atTargetMs,msReduced:reducedMs,fractionAtTarget:atTargetMs/durationMs};
}

export function diagnosis(core, rows) {
  const params=calibration(core), negative=[];
  const files=rows.map(row=>{
    const measured=measureRow(core,row,params);
    const ids=row.id==='negative'?core.CLASS_IDS:[row.id], cfg=configured(core,ids,true);
    measured.classifierRuns=excursions(row,cfg,ids);
    if (row.id==='negative') {
      const modes={};
      for (const enabled of [true,false]) {
        const traced=episodeTrace(core,row,configured(core,core.CLASS_IDS,enabled));
        const expected=enabled ? measured.episodes : measured.guardOff.episodes;
        if (traced.episodes!==expected) throw Error('Episode count mismatch '+row.file);
        modes[enabled?'on':'off']=traced;
      }
      negative.push({file:row.file,durationMs:row.durationMs,...modes});
    } else measured.realized=realized(core,row,cfg);
    return measured;
  });
  const metrics=summarize(core,files);
  for (const [mode,field] of [['on','A3On'],['off','A3Off']]) {
    const m=metrics[field];
    m.attenuatedMs=negative.reduce((sum,n)=>sum+n[mode].quietMs,0);
    m.attenuatedPercent=100*m.attenuatedMs/m.durationMs;
    m.longestContinuousMs=Math.max(...negative.map(n=>n[mode].longestMs));
  }
  return {metrics,files,negative,parameters:params};
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const core=await pinnedCore();
  const {rows,labelsHash}=await developmentRows(core);
  const result=diagnosis(core,rows);
  await mkdir('eval/r4',{recursive:true});
  await writeFile('eval/r4/dev-diagnosis.json',JSON.stringify({split:'r4-dev',baseline:R3,labelsHash,...result},null,2)+'\n');
  console.log(JSON.stringify({A3:result.metrics.A3On,A3Off:result.metrics.A3Off,A4:result.metrics.A4,
    classes:Object.fromEntries(Object.entries(result.metrics.perClass).map(([k,v])=>[k,[v.hits,v.clips,v.leak.reached]]))}));
}
