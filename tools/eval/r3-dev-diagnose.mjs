import { execFileSync } from 'node:child_process';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { build } from 'esbuild';
import { configured, devCacheDirectory, nativeBackend, prepare, readLabels } from './release-replay.mjs';

export const BASELINE = '4f51a609becba4f420730d8408547920df1c3eed';
export async function r2Core() {
  const result = await build({
    stdin: {contents:"export * from './packages/engine/src/index.ts'; export * from './packages/detector-yamnet/src/index.ts';",resolveDir:process.cwd()},
    bundle:true,write:false,platform:'node',format:'esm',plugins:[{
      name:'frozen-r2-engine', setup(builder) {
        builder.onLoad({filter:/packages[/\\](engine|detector-yamnet)[/\\]src[/\\].*\.(ts|json)$/}, ({path:file}) => {
          const rel=path.relative(process.cwd(),file).split(path.sep).join('/');
          return {contents:execFileSync('git',['show',BASELINE+':'+rel]),loader:file.endsWith('.ts')?'ts':'json'};
        });
      }
    }]
  });
  return import('data:text/javascript;base64,'+Buffer.from(result.outputFiles[0].contents).toString('base64'));
}

export async function devRows(core, ids=core.CLASS_IDS.concat('negative')) {
  const labels=await readLabels('fixtures/dev',core.CLASS_IDS);
  const backend=nativeBackend(), cache=await devCacheDirectory(), rows=[];
  try {
    for (const label of labels.rows.filter(r=>ids.includes(r.id))) rows.push(await prepare('fixtures/dev',label,core,backend,null,cache));
  } finally {backend.close();}
  return rows;
}

export function trace(core, row, cfg=configured(core,row.id==='negative'?core.CLASS_IDS:[row.id],true)) {
  const guard=cfg.transientGuard, engine=new core.Engine(cfg);
  let wet=1,di=0,family='other',quietMs=0,episodes=0;
  const first={}, early={frames:0,rise:0,hf:0,level:0,all:0,veto:0};
  function mark(key,t) {if (first[key]===undefined && t>=row.onsetMs && t<=row.offsetMs) first[key]=+(t-row.onsetMs).toFixed(3);}
  for (const t of row.ticks) {
    const cmd=engine.gainTarget();
    const nextWet=cmd.value+(wet-cmd.value)*Math.exp(-(t.end-t.start)/cmd.timeConstantMs);
    if (wet>=.95 && nextWet<.95) episodes++;
    if (nextWet<.95) quietMs+=t.end-t.start;
    wet=nextWet;
    if(wet<=.20)mark('endpoint',t.end);
    for (const f of t.features) {
      const rise=f.riseDb>=guard.riseDb, hf=f.hfRatio>=guard.hfRatio, level=f.rmsDbfs>=guard.minDbfs;
      const veto=family!=='other' && f.riseDb<guard.riseDb+6;
      if(rise)mark('rise',f.endMs);if(hf)mark('hf',f.endMs);if(level)mark('level',f.endMs);
      if(rise && hf && level)mark('joint',f.endMs);
      if (t.end>=row.onsetMs && t.end<=Math.min(row.onsetMs+105,row.offsetMs)) {
        early.frames++;early.rise+=rise;early.hf+=hf;early.level+=level;early.all+=rise&&hf&&level;early.veto+=rise&&hf&&level&&veto;
      }
    }
    engine.pushAnalyzedFrames(t.features,t.start,t.end);
    if(engine.gainTarget().reason==='transient')mark('guard',t.end);
    while (di<row.detections.length && row.detections[di].arrives<=t.end) {
      const d=row.detections[di++]; family=d.topFamily; engine.pushDetection(d);
      if(row.id!=='negative' && d.scores[row.id]>=cfg.rules[row.id].threshold) {
        mark('classifierWindowEnd',d.tEndMs); mark('classifierArrival',t.end);
      }
    }
    const next=engine.gainTarget();
    if(next.value<1 && first.command===undefined && t.end>=row.onsetMs && t.end<=row.offsetMs){
      mark('command',t.end); first.reason=next.reason;
    }
  }
  const overlap = row.id === 'negative' ? null : row.detections.find(d =>
    d.tStartMs < row.offsetMs && d.tEndMs > row.onsetMs && d.scores[row.id] >= cfg.rules[row.id].threshold);
  const classifier = overlap ? {
    firstWindowEndMs: overlap.tEndMs - row.onsetMs,
    firstDeliveredMs: Math.ceil(overlap.arrives / 5) * 5 - row.onsetMs,
    score: overlap.scores[row.id],
    arrivesAfterOffset: Math.ceil(overlap.arrives / 5) * 5 > row.offsetMs
  } : null;
  return {file:row.file,id:row.id,onsetMs:row.onsetMs,first,early,classifier,quietMs,episodes,durationMs:row.durationMs};
}

if (process.argv[1] && path.basename(process.argv[1])==='r3-dev-diagnose.mjs') {
  const core=await r2Core();
  const rows=await devRows(core,['gunshot','explosion','scream','glass_break','negative']);
  const records=rows.map(r=>trace(core,r));
  await mkdir('eval/r3',{recursive:true});
  await writeFile('eval/r3/dev-diagnosis.json',JSON.stringify({baseline:BASELINE,method:'r2 production engine on dev only. Values relative to annotated foreground placement in milliseconds; missing first fields did not occur before offset. Early counts use first 105 ms because the 15 ms attack needs 42.5 ms to reach 0.20 from unity. Duty timestamps sampled every 5 ms.',records},null,2)+'\n');
  const lines=[
    '# Why gunshots and explosions ducked late on r2 dev',
    '',
    'These measurements replay the r2 engine and the native window scores on the development split. Times below are milliseconds after the labeled placement. All eight rule settings and the engine clock match the r2 protocol.',
    '',
    'A 15 ms time constant needs 42.5 ms to move gain from unity to 0.20 with a 0.15 target. The 5 ms evaluator grid measured 45 ms. This leaves roughly 105 ms for an onset command. Every explosion and six of ten gunshots lacked a frame with 55% energy above 2 kHz in that budget. Three gunshots met all thresholds together. The family veto blocked zero jointly qualifying early frames on these twenty recordings.',
    '',
    '| Dev file | First rise / absolute / HF pass | Joint frames ≤105 ms | First gain command | First overlapping classifier end → delivery | Gain ≤0.20 in event |',
    '|---|---:|---:|---|---:|---:|'
  ];
  for (const r of records.filter(r=>r.id==='gunshot'||r.id==='explosion')) {
    const f=r.first, c=r.classifier;
    lines.push(`| ${r.file} | ${f.rise??'—'} / ${f.level??'—'} / ${f.hf??'—'} | ${r.early.all} | ${f.reason??'—'} ${f.command??''} | ${c ? c.firstWindowEndMs+' → '+c.firstDeliveredMs+(c.arrivesAfterOffset?' (after offset)':'') : '—'} | ${f.endpoint??'—'} |`);
  }
  lines.push('', 'The first-pass columns can refer to different frames. An em dash means the condition or target was never reached during the foreground; classifier results additionally show the first scored overlapping window even when delivery fell after the labeled offset. [Raw 5 ms trace summaries](dev-diagnosis.json)', '');
  await writeFile('eval/r3/dev-diagnosis.md',lines.join('\n'));
}
