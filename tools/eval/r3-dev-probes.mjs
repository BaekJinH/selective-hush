import { execFileSync } from 'node:child_process';
import { writeFile } from 'node:fs/promises';
import { devRows } from './r3-dev-diagnose.mjs';
import { loadCore, prepare, readLabels, nativeBackend, configured } from './release-replay.mjs';

// The disposable feature table contains only calibration audio and fixed dev mixtures.
const core=await loadCore();
const rows=await devRows(core,[...core.TRANSIENT_IDS,'negative']);
const mixRoot='work/r3-dev-beds';
execFileSync(process.env.HUSH_PYTHON || 'python',['tools/eval/r3-dev-mix.py']);
const labels=await readLabels(mixRoot,core.CLASS_IDS);
const backend=nativeBackend(), mixed=[];
try {
  for (const row of labels.rows) mixed.push(await prepare(mixRoot,row,core,backend));
} finally { backend.close(); }

function observations(row,kind) {
  const cfg=configured(core,row.id==='negative'?core.CLASS_IDS:[row.id],true);
  const engine=new core.Engine(cfg);
  let seq=0,family='other',peak=0,sumSquares=0,count=0;
  const features=[],commands=[];
  for (const tick of row.ticks) {
    for (const x of tick.block) {
      peak=Math.max(peak,Math.abs(x)); sumSquares+=x*x; count++;
    }
    for (const frame of tick.features) {
      const rms=Math.sqrt(sumSquares/count);
      const crest=20*Math.log10(Math.max(1e-12,peak)/Math.max(1e-12,rms));
      features.push([frame.endMs,frame.rmsDbfs,frame.riseDb,frame.hfRatio,
        frame.impactDbfs,frame.impactRiseDb,crest,family]);
      count=sumSquares=peak=0;
    }
    engine.pushAnalyzedFrames(tick.features,tick.start,tick.end);
    while (seq<row.detections.length && row.detections[seq].arrives<=tick.end) {
      const d=row.detections[seq++];engine.pushDetection(d);family=d.topFamily;
    }
    const next=engine.gainTarget(),prev=commands.at(-1);
    if (!prev || prev[1]!==next.value || prev[2]!==next.timeConstantMs || prev[3]!==next.reason) {
      commands.push([tick.end,next.value,next.timeConstantMs,next.reason]);
    }
  }
  return {file:row.file,kind,id:row.id,on:row.onsetMs,off:row.offsetMs,dur:row.durationMs,features,cmd:commands,
    det:row.detections.map(d=>[d.tEndMs,Math.ceil(d.arrives/5)*5,d.scores,d.topFamily])};
}
await writeFile('work/r3-sweep-input.json',
  JSON.stringify([...rows.map(r=>observations(r,'dev')),...mixed.map(r=>observations(r,'mix'))]));
execFileSync(process.env.HUSH_PYTHON || 'python',['tools/eval/r3-dev-probes.py'],{stdio:'inherit'});
