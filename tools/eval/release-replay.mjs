import { createHash } from 'node:crypto';
import { execFileSync, spawn } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { createInterface } from 'node:readline';
import { build } from 'esbuild';

export const protocol = JSON.parse(await readFile('tools/eval/release-protocol.json', 'utf8'));
export const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
export const frozenTextHash = bytes => sha256(Buffer.from(bytes.toString('utf8').replace(/\r\n/g,'\n')));
export const modelPath = 'packages/detector-yamnet/assets/yamnet.tflite';
export async function devCacheDirectory() {
  const inputs=[
    modelPath,'packages/engine/src/resampler.ts','packages/detector-yamnet/src/index.ts',
    'packages/detector-yamnet/src/mapping.json','packages/detector-yamnet/src/families.json',
    'tools/eval/infer.py','tools/eval/release-replay.mjs','tools/eval/requirements.txt'
  ];
  const hashes=await Promise.all(inputs.map(async p=>sha256(await readFile(p))));
  const stamp=sha256(Buffer.from([protocol.baselineCommit,...hashes].join('|')));
  return path.join('tools/eval/.cache','v2-dev-predictions',stamp);
}
export const average = xs => xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null;
export function median(xs) {
  if (!xs.length) return null;
  const sorted = [...xs].sort((a, b) => a - b);
  return (sorted[Math.floor((xs.length - 1) / 2)] + sorted[Math.floor(xs.length / 2)]) / 2;
}

export async function loadCore(old = false) {
  const base = protocol.baselineCommit;
  const plugins = old ? [{
    name: 'baseline-committed-sources',
    setup(builder) {
      builder.onLoad({ filter: /packages[/\\](engine|detector-yamnet)[/\\]src[/\\].*\.(ts|json)$/ }, args => {
        const name = path.relative(process.cwd(), args.path).split(path.sep).join('/');
        return { contents: execFileSync('git', ['show', base + ':' + name]), loader: name.endsWith('.ts') ? 'ts' : 'json' };
      });
    }
  }] : [];
  const bundle = await build({
    stdin: {
      contents: "export * from './packages/engine/src/index.ts';export * from './packages/detector-yamnet/src/index.ts';",
      resolveDir: process.cwd()
    },
    plugins, platform: 'node', target: 'node20', format: 'esm', bundle: true, write: false
  });
  return import('data:text/javascript;base64,' + Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
}

export async function readLabels(root, classIds) {
  const bytes = await readFile(path.join(root,'labels.csv'));
  const lines = bytes.toString('utf8').replace(/^\uFEFF/,'').trim().split(/\r?\n/);
  if (lines.shift() !== 'file,class,onsetMs,offsetMs') throw Error('Unexpected label header');
  const rows = lines.map(line => {
    const [file, id, start, end] = line.split(',');
    if (!/^audio\/[\w.-]+\.wav$/.test(file) || ![...classIds, 'negative'].includes(id)) {
      throw Error('Unexpected label row: ' + line);
    }
    return {file, id, onsetMs: Number(start), offsetMs: Number(end)};
  });
  if (new Set(rows.map(r => r.file)).size !== rows.length || !rows.length) throw Error('Duplicate or empty labels');
  return { rows, hash: sha256(bytes) };
}

function decodeWav(bytes) {
  if (bytes.toString('ascii',0,4) !== 'RIFF' || bytes.toString('ascii',8,12) !== 'WAVE') throw Error('Expected RIFF/WAVE');
  let rate, channels, data;
  for (let p = 12; p + 8 <= bytes.length;) {
    const size = bytes.readUInt32LE(p+4), start = p+8, end = start+size;
    if (end > bytes.length) throw Error('Truncated WAV chunk');
    const tag = bytes.toString('ascii', p, p+4);
    if (tag === 'fmt ') {
      if (bytes.readUInt16LE(start) !== 1 || bytes.readUInt16LE(start+14) !== 16) throw Error('Expected PCM16');
      channels = bytes.readUInt16LE(start+2);
      rate = bytes.readUInt32LE(start+4);
    }
    if (tag === 'data') data = bytes.subarray(start,end);
    p = end + (size % 2);
  }
  if (!(rate > 0 && channels > 0 && data?.length && data.length % (channels*2) === 0)) throw Error('Invalid WAV');
  const samples = new Float32Array(data.length / (channels*2));
  for (let i = 0; i < samples.length; i++) {
    let sum = 0;
    for (let ch = 0; ch < channels; ch++) sum += data.readInt16LE((i*channels+ch)*2);
    samples[i] = sum / (channels*32768);
  }
  return {rate,samples};
}

export function nativeBackend() {
  const child = spawn(process.env.HUSH_PYTHON || 'python',['-u','tools/eval/infer.py',modelPath],{stdio:['pipe','pipe','inherit']});
  const lines = createInterface({input:child.stdout})[Symbol.asyncIterator]();
  let failure;
  child.on('error', error => { failure = error; });
  child.stdin.on('error', error => { failure = error; });
  return {
    async classify(windows, core) {
      const count = Buffer.alloc(4);
      count.writeUInt32LE(windows.length);
      const chunks = windows.map(w => Buffer.from(w.frames.buffer,w.frames.byteOffset,w.frames.byteLength));
      await new Promise((resolve,reject) => child.stdin.write(Buffer.concat([count,...chunks]), e => e ? reject(e) : resolve()));
      const line = await lines.next();
      if (line.done) throw failure || Error('LiteRT process exited before replying');
      const r = JSON.parse(line.value), bytes = Buffer.from(r.rows,'base64');
      if (bytes.length !== windows.length*521*4 || r.ms.length !== windows.length) throw Error('Bad classifier row count');
      return windows.map((w,i) => {
        const raw = new Float32Array(bytes.buffer,bytes.byteOffset+521*i*4,521);
        return {
          tStartMs:w.tStartMs, tEndMs:w.tEndMs, ms:r.ms[i],
          scores:core.mapDenseScores(raw), topFamily:core.topFamilyFromDense?.(raw) ?? 'other'
        };
      });
    },
    close() { child.stdin.end(); },
    abort() { child.kill(); }
  };
}

function ticksFor(wav, core) {
  const step = Math.max(1, Math.round(wav.rate * protocol.tickMs / 1000));
  const analyzer = new core.GuardAnalyzer();
  const ticks = [];
  for (let i=0; i<wav.samples.length; i+=step) {
    const block=wav.samples.subarray(i,i+step);
    const start=i*1000/wav.rate, end=(i+block.length)*1000/wav.rate, features=[];
    analyzer.push(block,wav.rate,start, f => features.push(f));
    ticks.push({block,start,end,features});
  }
  return ticks;
}

async function inference(backend, core, wav, ticks) {
  const engine=new core.Engine(), stream=new core.WindowStream(), received=[];
  let batch=[];
  for (const t of ticks) {
    batch.push(...stream.push(engine.pushFrames(t.block,wav.rate,t.start),t.end));
    if (batch.length >= 64) {
      received.push(...await backend.classify(batch,core));
      batch=[];
    }
  }
  if (batch.length) received.push(...await backend.classify(batch,core));
  let available=0;
  for (const d of received) {
    available=Math.max(available,d.tEndMs)+d.ms;
    d.arrives=available;
  }
  return received;
}

// Each call reads one fixture, runs the deployment scheduler exactly once, and
// retains a serial stream of results for all guard and class configurations.
export async function prepare(root, label, core, backend, baseline=null, devCache=null) {
  const bytes=await readFile(path.join(root,label.file)), wav=decodeWav(bytes);
  const durationMs=wav.samples.length*1000/wav.rate;
  if (!(label.onsetMs>=0 && label.offsetMs>label.onsetMs && label.offsetMs<=durationMs+0.1)) throw Error('Invalid bounds: '+label.file);
  const ticks=ticksFor(wav,core);
  const hash=sha256(bytes);
  if (devCache && root!=='fixtures/dev') throw Error('Inference cache is dev-only');
  const cacheFile=devCache && path.join(devCache,hash+'.json');
  let streams;
  if (cacheFile) {
    await mkdir(devCache,{recursive:true});
    try {streams=JSON.parse(await readFile(cacheFile,'utf8'));}
    catch (e) {if (e.code!=='ENOENT') throw e;}
  }
  if (!streams) {
    const detections=await inference(backend,core,wav,ticks);
    const legacyDetections=baseline && label.id!=='negative' ? await inference(backend,baseline,wav,ticks) : null;
    streams={detections,legacyDetections};
    if (cacheFile) await writeFile(cacheFile,JSON.stringify(streams));
  }
  return {...label,sha256:hash,rate:wav.rate,durationMs,ticks,...streams};
}

export function configured(core, enabledIds, guard, parameters=null) {
  const cfg=core.defaultConfig();
  for (const id of core.CLASS_IDS) {
    const threshold=parameters?.med[id] ?? cfg.rules[id].threshold;
    cfg.rules[id]={enabled:enabledIds.includes(id),action:'reduce',level:protocol.reduceLevel,threshold};
  }
  if (parameters) {
    for (const key of ['riseDb','hfRatio','minDbfs']) cfg.transientGuard[key]=parameters[key];
    cfg.holdMs=parameters.holdMs;
    cfg.detectionEndOffsetMs=parameters.detectionEndOffsetMs;
  }
  cfg.transientGuard.enabled=guard;
  return cfg;
}

export function replay(core, row, cfg, detections=row.detections, legacy=false) {
  const engine=new core.Engine(cfg);
  let wet=1, di=0, episodes=0, active=false;
  let firstAtTarget=null, reducedWithin=false, recoveredAt=null, duckedAtOffset=false;
  let episodeReason=null;
  const byStartReason={};
  for (const t of row.ticks) {
    const target=engine.gainTarget();
    if (t.start < row.offsetMs && row.offsetMs <= t.end) {
      const atOffset=target.value+(wet-target.value)*Math.exp(-(row.offsetMs-t.start)/target.timeConstantMs);
      duckedAtOffset=atOffset<0.95;
    }
    wet=target.value+(wet-target.value)*Math.exp(-(t.end-t.start)/target.timeConstantMs);
    if (legacy) engine.pushFrames(t.block,row.rate,t.start);
    else engine.pushAnalyzedFrames(t.features,t.start,t.end);
    while (di<detections.length && detections[di].arrives<=t.end) engine.pushDetection(detections[di++]);
    const next=engine.gainTarget();
    if (!active && wet<0.95) {
      active=true;
      episodes++;
      const reason=episodeReason || target.reason;
      byStartReason[reason]=(byStartReason[reason]??0)+1;
    }
    if (wet>=0.95) {
      active=false;
      episodeReason=next.value<1 ? next.reason : null;
    }
    if (t.end>=row.onsetMs && t.end<=row.offsetMs && active) {
      reducedWithin=true;
      if (firstAtTarget===null && wet<=protocol.reduceLevel+0.05) firstAtTarget=t.end;
    }
    if (t.end>row.offsetMs && duckedAtOffset && !active && recoveredAt===null) recoveredAt=t.end;
  }
  const censored=reducedWithin && duckedAtOffset && recoveredAt===null;
  return {episodes,byStartReason,leakMs:firstAtTarget===null?null:firstAtTarget-row.onsetMs,censored,
    overrunMs:!reducedWithin || censored ? null : duckedAtOffset ? Math.max(0,recoveredAt-row.offsetMs) : 0};
}

export function maxOverlapping(row) {
  let max=-Infinity;
  for (const d of row.detections) if (d.tStartMs < row.offsetMs && d.tEndMs > row.onsetMs) {
    max=Math.max(max,d.scores[row.id]);
  }
  return max;
}

export function leakGroup(rows) {
  const reached=rows.map(r=>r.leakMs).filter(v=>v!==null);
  const all=median(rows.map(r=>r.leakMs??Infinity));
  return {clips:rows.length,reached:reached.length,within150:reached.filter(v=>v<=150).length,
    medianReachedMs:median(reached),medianAllMs:Number.isFinite(all)?all:null};
}
export function overrunGroup(rows) {
  const observed=rows.map(r=>r.overrunMs).filter(v=>v!==null);
  return {meanMs:average(observed),observed:observed.length,total:rows.length,
    censored:rows.filter(r=>r.censored).length};
}
export function negativeGroup(rows) {
  const durationMs=rows.reduce((sum,r)=>sum+r.durationMs,0);
  const episodes=rows.reduce((sum,r)=>sum+r.episodes,0);
  const byStartReason={};
  for (const r of rows) for (const [reason,n] of Object.entries(r.byStartReason)) byStartReason[reason]=(byStartReason[reason]??0)+n;
  return {clips:rows.length,durationMs,episodes,per10min:durationMs?episodes*600000/durationMs:null,byStartReason};
}

export function summarize(core, rows) {
  const pos=rows.filter(r=>r.id!=='negative'), neg=rows.filter(r=>r.id==='negative');
  const transient=['scream','gunshot','explosion','glass_break'];
  const legacy=['scream','gunshot','explosion'];
  const perClass=Object.fromEntries(core.CLASS_IDS.map(id=>{
    const rs=pos.filter(r=>r.id===id),hits=rs.filter(r=>r.detected).length;
    const classNeg=negativeGroup(neg.map(r=>({...r,episodes:r.perClass[id],byStartReason:{}})));
    return [id,{clips:rs.length,hits,recall:rs.length?hits/rs.length:null,leak:leakGroup(rs),
      overrun:overrunGroup(rs),negativePer10min:classNeg.per10min}];
  }));
  return {perClass, A3On:negativeGroup(neg), A3Off:negativeGroup(neg.map(r=>({...r,...r.guardOff}))),
    A4:leakGroup(pos.filter(r=>transient.includes(r.id))), A5:leakGroup(pos.filter(r=>!transient.includes(r.id))),
    legacyA4:leakGroup(pos.filter(r=>legacy.includes(r.id))),legacyA5:leakGroup(pos.filter(r=>!legacy.includes(r.id))),
    overrun:overrunGroup(pos)};
}

export function measureRow(core, row, parameters) {
  const positive=row.id!=='negative';
  const primary=replay(core,row,configured(core,positive?[row.id]:core.CLASS_IDS,true,parameters));
  const result={file:row.file,id:row.id,onsetMs:row.onsetMs,offsetMs:row.offsetMs,durationMs:row.durationMs,sha256:row.sha256,
    windows:row.detections.length,...primary};
  if (positive) {
    const max=maxOverlapping(row);
    result.maxScore=Number.isFinite(max)?max:null;
    result.detected=max>=parameters.med[row.id];
  } else {
    result.guardOff=replay(core,row,configured(core,core.CLASS_IDS,false,parameters));
    result.perClass=Object.fromEntries(core.CLASS_IDS.map(id=>[id,replay(core,row,configured(core,[id],true,parameters)).episodes]));
  }
  return result;
}
