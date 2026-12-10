const number = (x,d=1) => x === null || x === undefined ? 'unreached' : x.toFixed(d);
export function formatReport(r) {
  const sustained = r.files.filter(x => ['chewing','dog_bark','siren','baby_cry'].includes(x.id));
  const ordered = sustained.map(x => x.leakMs ?? Infinity).sort((a,b) => a-b);
  const mid = ordered.length / 2;
  const sustainedMedian = ordered.length ? (ordered[Math.floor(mid)] + ordered[Math.ceil(mid)-1])/2 : Infinity;
  const lines = ['# Offline evaluation','',
    'The classifier ran on the bundled YAMNet file using LiteRT on one CPU thread. Node replayed the extension engine, window scheduler and class score map over the licensed WAVs. These numbers describe file replay. Browser audio latency and CPU require separate measurements.','',
    '## Acceptance measurements','',
    '| Row | Result | Measurement |','|---|---|---|'];
  const a2 = ['scream','gunshot','explosion','chewing'].map(k=>[k,r.perClass[k]]);
  const missed = r.files.filter(x=>a2.some(([k])=>k===x.id) && !x.detected).map(x=>x.maxScore);
  const a2pass = a2.every(([,v])=>v.clips>=10 && v.recall>=.8);
  lines.push('| A2 | '+(a2pass?'PASS':'FAIL')+' | '+a2.map(([k,v])=>k+' '+v.hits+'/'+v.clips).join(', ')+' at Med (0.45). |');
  const n=r.negative;
  const a3pass = n.clips>=20 && n.rate!==null && n.rate<=1;
  lines.push('| A3 | '+(a3pass?'PASS':'FAIL')+' | '+n.falseDucks+' audible attenuation episodes in '+number(n.durationMs/60000,3)+' min ('+n.clips+' clips), **'+number(n.rate,2)+' per 10 min**. Starts by engine reason: '+Object.entries(n.byStartReason).map(([k,v])=>k+' '+v).join(', ')+'. |');
  for (const [key,limit] of [['A4',60],['A5',500]]) {
    const g=r.leakGroups[key], met=g.medianAllMs!==null && g.medianAllMs<=limit;
    lines.push('| '+key+' | '+(met?'PASS on placement fixture':'FAIL on placement fixture')+' | Median across all events **'+number(g.medianAllMs)+' ms**. '+g.reached+'/'+g.n+' reached the selected level + 0.05 during the foreground. Among those, median '+number(g.medianReachedMs)+' ms. Target ≤ '+limit+' ms. Natural-event boundaries are unverified. |');
  }
  lines.push('','## Class results','',
    '| Class | Confirmed / clips | Recall | False ducks / 10 min¹ | Target reached / clips | Median leak when reached (ms) | Mean overrun (ms) / n² |',
    '|---|---:|---:|---:|---:|---:|---:|');
  for (const [id,c] of Object.entries(r.perClass)) lines.push('| '+[id,c.hits+'/'+c.clips,number(c.recall,2),number(c.falsePer10min,2),c.leak.reached+'/'+c.clips,number(c.leak.medianReachedMs),number(c.meanOverrunMs)+' / '+c.overrunN].join(' | ')+' |');
  lines.push('','¹ Each class replay enabled just that rule and the guard. Total A3 enabled all eight and counts each continuous attenuation once. Counts include guard triggers. This prevents classifier-only statistics from hiding audible changes.',
    '', '² From the labeled offset until the smoothed gain first returns to 0.95. Zero when already recovered. The mean excludes clips with no attenuation during the foreground and clips without recovery before the WAV ends.',
    '', '## Timing and interpretation','',
    ...(missed.length ? ['- On the '+missed.length+' missed A2 clips, the highest overlapping-window score ranged from '+number(Math.min(...missed),4)+' to '+number(Math.max(...missed),4)+'. Each remained below the locked 0.45 threshold.'] : []),
    '- Settings were fixed before inference. Every tested rule uses reduce to 15%, the engine default, with Med = 0.45. Guard level is 30%, attack 15 ms, hold 250 ms, release 300 ms, and pre-delay 0. The guard alone can never reach the 0.20 endpoint for this action. Short transients may finish before a classifier result arrives.',
    '- Recall counts a class score ≥ 0.45 in a window overlapping the labeled span. The leak endpoint requires actual smoothed gain ≤ 0.20 during the span. A hit that arrives after offset can count for classification recall while failing to reduce the event in time.',
    '- The engine clock advances in 5 ms blocks. Each exact 15,600-sample window and 4,000-sample hop comes from the shared production scheduler. Completed windows become available after measured native inference time on a serial worker, quantized up to the next block. Browser messaging, speaker latency and browser WASM inference time are excluded.',
    '- Wet gain follows the exponential envelope before the next command. A new false duck starts when gain falls below 0.95 after recovery to at least 0.95. Gain reason at start distinguishes transient and classifier triggers. No negative clip is dropped for registering a duck.',
    '- Positive samples are from 80 distinct FSD50K eval files. Reference boundaries are the known placement of recorded foreground clips trimmed with a model-independent RMS threshold. FSD50K has clip-level labels. Natural sound onset/offset within that foreground was not human-annotated. The positive scenes begin in silence. Performance on a mixed natural background may differ.',
    '- A4 uses scream, gunshot and explosion. For A5 this report uses the other five selected classes, including glass_break. Excluding glass_break gives '+number(Number.isFinite(sustainedMedian) ? sustainedMedian : null)+' ms ('+sustained.filter(x=>x.leakMs !== null).length+'/'+sustained.length+' reached). The all-event median ranks misses last (infinite leak). “Unreached” means at least half did not reach the requested attenuation before offset. The conditional median is always reported beside the denominator.',
    '- Negative coverage uses four conversation, four music, four vlog, four presentation and four game-ambience excerpts. Vlog, presentation and game ambience each share one source across four disjoint intervals. These are content-category negatives without exhaustive independent verification of every incidental sound.',
    '', '## Reproduction','',
    'Run `pnpm eval` from the repository root after installing the evaluation-only Python requirements. [Harness instructions](../tools/eval/README.md) · [Labels](../fixtures/labels.csv) · [Per-file credits and hashes](../fixtures/SOURCES.md) · [Machine-readable report](report.json).',
    '', '- YAMNet SHA-256 `'+r.modelSha256+'`.','- Label manifest SHA-256 `'+r.labelsSha256+'`.',
    '- Measured '+r.measuredAt+' on '+r.machine.cpu+', '+r.machine.logicalCpus+' logical processors, '+number(r.machine.memoryGiB,1)+' GiB RAM, '+r.machine.os+', Node '+r.machine.node+'. Background CPU load was not controlled. The timing is from the local LiteRT subprocess and does not measure A7.',
    '- '+r.inference.windows+' inferences, median '+number(r.inference.medianMs,2)+' ms, mean '+number(r.inference.meanMs,2)+' ms. Small run-to-run differences in arrival times are expected.','');
  return lines.join('\n');
}

