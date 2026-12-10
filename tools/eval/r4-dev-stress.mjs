// Active-background diagnostic. Sources and cache are restricted to r4 development audio.
import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { configured, leakGroup, loadCore, median, replay, sha256 } from './release-replay.mjs';
import { developmentStressRows, MIX_ROOT, pinnedCore, R3 } from './r4-dev-data.mjs';
import { realized } from './r4-dev-diagnose.mjs';

const classes = ['scream','gunshot','explosion','glass_break'];
const mixes = JSON.parse(await readFile(MIX_ROOT+'/mixes.json','utf8'));
assert.equal(mixes.length,80);

function group(files) {
  const sum = key => files.reduce((n,f) => n+f[key],0);
  const duration = sum('eventMs');
  const results = leakGroup(files);
  return {...results, misses:files.length-results.reached,
    alreadyAtTargetAtOnset:files.filter(f => f.gainAtOnset<=.20).length,
    eventMs:duration, msAtTarget:sum('msAtTarget'), msReduced:sum('msReduced'),
    eventTimeAtTargetPercent:100*sum('msAtTarget')/duration,
    eventTimeReducedPercent:100*sum('msReduced')/duration,
    medianClipTimeAtTargetPercent:100*median(files.map(f=>f.fractionAtTarget))};
}

async function measure(core, rows, overrides={}) {
  rows ??= await developmentStressRows(core);
  const files = rows.map((r,i) => {
    assert.equal(r.sha256,mixes[i].sha256);
    assert.equal(r.file,mixes[i].file);
    const cfg = configured(core,[r.id],true);
    if (overrides.guard) cfg.transientGuard=overrides.guard;
    if (overrides.confirmationOff) delete cfg.confirmation;
    if (overrides.familyWindows!==undefined) cfg.confirmation.familyWindows=overrides.familyWindows;
    const primary = replay(core,r,cfg);
    const duty = realized(core,r,cfg);
    return {file:r.file, id:r.id, mixSha256:r.sha256,
      detectionsSha256:sha256(Buffer.from(JSON.stringify(r.detections))),
      classifierWindows:r.detections.length, eventMs:r.offsetMs-r.onsetMs,
      leakMs:primary.leakMs, ...duty};
  });
  return {config:core.defaultConfig(), pooled:group(files),
    byClass:Object.fromEntries(classes.map(id=>[id,group(files.filter(f=>f.id===id))])),
    files};
}

if (process.argv.includes('--confirmation-ablation')) {
  const core=await loadCore(), rows=await developmentStressRows(core);
  const trials=[];
  for (const familyWindows of [5,3,2]) {
    const result=await measure(core,rows,{familyWindows});
    trials.push({familyWindows,pooled:result.pooled,byClass:result.byClass});
  }
  const output={split:'r4-dev-mixed',purpose:'Pre-freeze confirmation ablation on the new development stress partition',
    branchDefaults:core.defaultConfig(),modification:'Replace only confirmation.familyWindows for each fresh engine. Candidate counts 5 and 3, with 2 diagnostic.',
    classifierWindows:rows.reduce((n,r)=>n+r.detections.length,0), trials};
  await writeFile('eval/r4/dev-stress-confirmation.json',JSON.stringify(output,null,2)+'\n');
  console.log(JSON.stringify(trials.map(t=>[t.familyWindows,t.pooled.reached,t.pooled.within150,t.pooled.eventTimeAtTargetPercent])));
} else if (process.argv.includes('--mechanism')) {
  const core=await loadCore(), rows=await developmentStressRows(core);
  const prior=await pinnedCore(), guard=prior.defaultConfig().transientGuard;
  const full=JSON.parse(await readFile('eval/r4/dev-stress.json','utf8'));
  const interventions={
    currentGuardWithoutConfirmation:{confirmationOff:true},
    priorGuardWithConfirmation:{guard},
    priorGuardWithoutConfirmation:{guard,confirmationOff:true},
  };
  const output={split:'r4-dev-mixed',purpose:'Component counterfactuals on paired r4 development mix windows',
    baselineCommit:R3,branchDefaults:core.defaultConfig(),priorGuard:guard,
    method:'Replace the entire transient guard config and/or disable classifier confirmation on the current branch. '
      +'Current guard-analyzer features are used for every branch. The prior guard without confirmation is a parity control.',
    interventions:{}};
  for (const [name,overrides] of Object.entries(interventions)) {
    const {pooled,byClass,files}=await measure(core,rows,overrides);
    const differences=[];
    for (const [i,row] of files.entries()) {
      const actual=full.current.files[i], before=full.baseline.files[i];
      assert.equal(row.detectionsSha256,actual.detectionsSha256);
      if (name==='priorGuardWithoutConfirmation') assert.equal(row.leakMs,before.leakMs);
      if (row.leakMs!==actual.leakMs) {
        differences.push({file:row.file,originalR3Ms:before.leakMs,currentR4Ms:actual.leakMs,counterfactualMs:row.leakMs});
      }
    }
    output.interventions[name]={pooled,byClass,filesWithChangedLeak:differences};
  }
  await writeFile('eval/r4/dev-stress-mechanism.json',JSON.stringify(output,null,2)+'\n');
  console.log(JSON.stringify(Object.fromEntries(Object.entries(output.interventions).map(([name,x])=>[name,x.pooled]))));
} else if (process.argv.includes('--baseline-only')) {
  const baseline = await measure(await pinnedCore());
  console.log(JSON.stringify({pooled:baseline.pooled,classes:baseline.byClass}));
} else {
  const baseline = await measure(await pinnedCore());
  const current = await measure(await loadCore());
  for (const [i,row] of current.files.entries()) assert.equal(row.detectionsSha256,baseline.files[i].detectionsSha256);
  const params = mixes.map(m => m.bedPreOnsetRmsDbfs);
  const result = {split:'r4-dev-mixed',baselineCommit:R3,method:'python tools/eval/r3-dev-mix.py --r4, then node tools/eval/r4-dev-stress.mjs. '
    +'One real foreground from each of 80 r4 dev transient clips; one deterministic active background from the r4 dev negatives. '
    +'Bed index (7*i) modulo 24. Search cyclically among first 48 integer-second offsets for preceding one-second native RMS >= 0.004. '
    +'Set 90th-percentile 10 ms foreground RMS in first 100 ms to nominal +9 dB relative to preceding one-second bed RMS. '
    +'Apply common peak divisor (0.999 ceiling) before PCM16 quantization. Source labels are inherited. '
    +'Only the labeled rule enabled, guard ON, fresh engine per clip, 15% level, no pre-delay. '
    +'A4 uses the 5 ms evaluator grid, misses sorted last, null pooled median means unreached. '
    +'Duty uses exact exponential crossings inside the labeled interval. Time fractions are pooled by event duration; '
    +'median clip time fraction weights each clip equally. A background-triggered endpoint can already be active at onset. '
    +'Classifier windows, scores and native measured arrivals are paired identically across builds.',
    diagnosticsOnly:true, devLabelsSha256:sha256(await readFile('fixtures/r4-dev/labels.csv')),
    mixLabelsSha256:sha256(await readFile(MIX_ROOT+'/labels.csv')), referenceDb:9,
    actualPreOnsetBedDbfs:{min:Math.min(...params),median:median(params),max:Math.max(...params)},
    baseline, current, mixSources:mixes};
  await writeFile('eval/r4/dev-stress.json',JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify({r3:baseline.pooled,r4:current.pooled}));
}
