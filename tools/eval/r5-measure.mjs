import assert from 'node:assert/strict';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import { configured, loadCore, maxOverlapping, nativeBackend, prepare, protocol, readLabels, replay, sha256, summarize } from './release-replay.mjs';
import { engineSourceHash, git, loadEngineAt, med, sourceKey } from './freeze-utils.mjs';
import { review, rules, scoreStarts, sumScenes, versionRow, wetTimeline } from './r5-truth.mjs';
import { cachedPositiveRows } from './r5-positive-cache.mjs';
import { applyCandidateC } from './r5-candidate-c.mjs';

const json = async file => JSON.parse(await readFile(file, 'utf8'));
const named = sources => new Map(sources.map(s => [s.file, s]));
const groups = ['scenes', 'positives', 'mixed'];
const hex256 = /^[a-f0-9]{64}$/;

// A source URL may be an editorial page or the publicly credited original upload.
// Unlike most query strings, YouTube's "v" identifies the work.
function workIdentity(raw) {
  const u = new URL(raw), host = u.hostname.toLowerCase().replace(/^www\./,'');
  if (host === 'youtube.com' && u.pathname === '/watch') {
    assert.ok(u.searchParams.has('v'), 'YouTube URL without a video identity');
    return 'youtube:' + u.searchParams.get('v');
  }
  return host === 'youtu.be' ? 'youtube:'+u.pathname.slice(1) : sourceKey(raw);
}

export function assertSeparate(prior, next) {
  function identities(r) {
    return [...[r.source,r.publisherUrl].filter(Boolean).map(s=>'work:'+workIdentity(s)),
      ...['sha256','originalSha256','decodedAudioSha256','publisherMediaSha256','originalSha1','lfsSha256']
        .map(k=>r[k]).filter(Boolean).map(s=>'digest:'+s)];
  }
  const used = new Set(prior.flatMap(identities));
  for (const row of next) assert.ok(identities(row).every(k=>!used.has(k)),
    'Repeated original work or recording bytes: '+row.source);
}

export function assertSceneIntervals(scenes) {
  const recordings = new Map();
  for (const {source} of scenes) {
    assert.match(source.originalSha1,/^[a-f0-9]{40}$/);
    const key=source.originalSha1, start=source.sourceStartSec*1000, end=start+source.durationMs;
    assert.ok(Number.isFinite(start) && start>=0 && end>start);
    const prior=recordings.get(key) || [];
    assert.ok(prior.every(i=>end<=i.start || start>=i.end),'Repeated source time counted as new exposure');
    prior.push({start,end}); recordings.set(key,prior);
  }
}

export function validateSceneQueue(queue, sources, labels) {
  const byFile = named(queue);
  assert.equal(byFile.size, queue.length);
  assert.deepEqual([...byFile.keys()].sort(), [...sources.keys()].sort());
  for (const row of labels) {
    const q = byFile.get(row.file), src = sources.get(row.file);
    assert.equal(q.sha256,src.sha256,'Reviewed queue and credited waveform disagree');
    if (row.sha256 !== undefined) assert.equal(row.sha256,q.sha256,'Review was for different audio');
    assert.equal(row.durationMs,q.durationMs); assert.equal(row.durationMs,src.durationMs);
    assert.equal(src.samples,row.durationMs*16,'Scene sample count and reviewed duration disagree');
  }
}

export function validatePlacement(label, source) {
  assert.equal(label.id,source.label); assert.equal(label.id,source.group);
  assert.equal(label.onsetMs,source.onsetMs); assert.equal(label.offsetMs,source.offsetMs);
  assert.ok(Number.isSafeInteger(source.samples) && Number.isFinite(label.onsetMs) && label.onsetMs>=0 &&
    label.offsetMs>label.onsetMs && label.offsetMs<=source.samples/16,'Invalid foreground duration or boundary');
}

export function requireExposure(scenes) {
  const genreMs = Object.fromEntries(rules.genres.map(g=>[g,0]));
  let clean = 0, unknown = 0, duration = 0;
  for (const {truth,source} of scenes) {
    const r = review(truth);
    clean+=r.cleanMs; unknown+=r.uncertainMs; duration+=truth.durationMs;
    genreMs[source.genre]+=r.cleanMs;
  }
  assert.ok(clean >= rules.minCleanMinutes*60000 && unknown <= duration*rules.maxUncertainFraction &&
    Object.values(genreMs).every(ms=>ms>=rules.minCleanMinutesPerGenre*60000),
    'Insufficient reviewed clean time or excess uncertainty; holdout unconsumed');
}

export function checkKnownRegion(truth, match) {
  let covered=match.startMs;
  const intervals=[...truth.events.filter(e=>e.id===match.label),...truth.uncertain];
  for (const {onsetMs,offsetMs} of intervals.sort((a,b)=>a.onsetMs-b.onsetMs)) {
    if (onsetMs<=covered) covered=Math.max(covered,offsetMs);
  }
  assert.ok(covered>=match.endMs,'Blind reference conflicts with authenticated game audio; adjudicate before evaluating');
}

export async function evaluationInputsHash() {
  const inputs=['apps/extension','packages','tools/build.mjs','package.json','pnpm-lock.yaml','pnpm-workspace.yaml',
    'tsconfig.json','tools/eval/requirements.txt','tools/eval/infer.py','tools/eval/release-replay.mjs',
    'tools/eval/release-protocol.json','tools/eval/freeze-utils.mjs','tools/eval/r5-protocol.json',
    'tools/eval/r5-truth.mjs','tools/eval/r5-run.mjs','tools/eval/r5-measure.mjs','tools/eval/r5-positive-cache.mjs',
    'tools/eval/r5-candidate-c.mjs','tools/eval/r5-mix.py','tools/eval/r5-mix-policy.md',
    'eval/r5/asset-match-results.json','eval/r5/asset-scan-anonymous.json'];
  const files=git(['ls-files','--cached','--others','--exclude-standard','-z','--',...inputs]).split('\0').filter(Boolean);
  const stamp=await Promise.all([...new Set(files)].sort().map(async f=>{
    const bytes=await readFile(f);
    // Executable source is text-normalized by Git; raw copied distribution assets retain their bytes.
    const copied=f.startsWith('apps/extension/') && !f.startsWith('apps/extension/src/') ||
      f.startsWith('packages/detector-yamnet/assets/');
    const canonical=!copied && /\.(?:mjs|ts|py|json|yaml|txt|md)$/.test(f) ?
      Buffer.from(bytes.toString('utf8').replaceAll('\r\n','\n')) : bytes;
    return [f,sha256(canonical)];
  }));
  const sdkRequire=createRequire(new URL('../../packages/detector-yamnet/stage-assets.mjs',import.meta.url));
  const sdk=path.dirname(sdkRequire.resolve('@mediapipe/tasks-audio'));
  for (const f of ['package.json','audio_bundle.mjs','audio_bundle.cjs','wasm/audio_wasm_internal.js',
    'wasm/audio_wasm_internal.wasm','wasm/audio_wasm_nosimd_internal.js','wasm/audio_wasm_nosimd_internal.wasm']) {
    stamp.push(['@mediapipe/tasks-audio/'+f,sha256(await readFile(path.join(sdk,f)))]);
  }
  return sha256(Buffer.from(JSON.stringify(stamp)));
}

export async function inventory(split) {
  assert.ok(['dev', 'holdout'].includes(split));
  const root = 'fixtures/r5-' + split;
  const result = [], files = [];
  for (const group of groups) {
    const dir = path.join(root, group), sourceFile = path.join(dir, 'sources.json');
    const sourceRows = await json(sourceFile), sources = named(sourceRows);
    assert.equal(sources.size, sourceRows.length);
    const labelsFile = path.join(dir, group === 'scenes' ? 'labels.json' : 'labels.csv');
    files.push(sourceFile, labelsFile);
    let labels;
    if (group === 'scenes') {
      const methodFile = path.join(dir, 'review-method.json');
      const method = await json(methodFile);
      assert.equal(method.status, 'complete', 'Blind reference is pending');
      assert.ok(['human','published-human','qualified-independent-model'].includes(method.reviewerType));
      assert.ok(Array.isArray(method.evidence) && method.evidence.length > 0);
      for (const name of method.evidence) {
        assert.match(name, /^[\w.-]+\.(?:json|md|tsv|csv)$/);
        files.push(path.join(dir,name));
      }
      if (method.reviewerType === 'human') {
        assert.ok(method.evidence.includes('human-review.json'));
        assert.equal(sha256(await readFile(path.join(dir,'human-review.json'))),method.labelsSha256,
          'Sealed human record and scoring labels disagree');
        assert.ok(method.originalExportHashes?.length && method.originalExportHashes.every(h=>/^[a-f0-9]{64}$/.test(h)));
      }
      if (method.reviewerType === 'qualified-independent-model') {
        assert.ok(method.evidence.includes('qualification.json'),'Missing independently keyed qualification run');
        const qc = await json(path.join(dir,'qualification.json'));
        assert.ok(qc.blindPredictionsSealedBeforeGrading && qc.sourceDisjoint && qc.naturalNegatives.total > 20 &&
          qc.naturalNegatives.correctClear/qc.naturalNegatives.total >= 0.9);
        for (const id of rules.targetClasses) {
          const group = qc.positiveIntervals[id];
          assert.ok(group.total >= 10 && group.correctOverlapping/group.total >= 0.9,'Blind qualification failed: '+id);
        }
      }
      const queueFile = path.join(dir, 'review-queue.json');
      assert.equal(sha256(await readFile(labelsFile)), method.labelsSha256);
      assert.equal(sha256(await readFile(queueFile)), method.queueSha256);
      files.push(methodFile, queueFile);
      labels = await json(labelsFile);
      validateSceneQueue(await json(queueFile),sources,labels);
    } else labels = (await readLabels(dir, rules.targetClasses)).rows;
    assert.deepEqual([...sources.keys()].sort(), labels.map(r => r.file).sort());
    for (const label of labels) {
      const source = sources.get(label.file);
      assert.match(source.sha256, /^[a-f0-9]{64}$/);
      assert.ok(source.source && source.author && source.title && source.license, 'Missing source or credit');
      assert.match(label.file, /^audio\/[\w.-]+\.wav$/);
      if (group === 'scenes') {
        assert.ok(rules.genres.includes(source.genre), 'Unknown scene genre');
        review(label);
        result.push({group, dir, source, truth:label,
          label:{file:label.file, id:'negative', onsetMs:0, offsetMs:label.durationMs}});
      } else {
        assert.ok(rules.targetClasses.includes(label.id));
        validatePlacement(label,source);
        result.push({group, dir, source, label});
      }
    }
  }
  const pos = result.filter(r => r.group === 'positives'), mix = result.filter(r => r.group === 'mixed');
  const scenes = result.filter(r => r.group === 'scenes');
  if (split==='dev') {
    const evidence=await json('eval/r5/asset-match-results.json');
    assert.equal(evidence.anonymousScanSha256,sha256(await readFile('eval/r5/asset-scan-anonymous.json')));
    assert.equal(evidence.negativeControlHits.length,0);
    for (const match of evidence.claims) {
      const scene=scenes.find(r=>r.source.file===match.file);
      assert.ok(scene,'Missing independently identified waveform');
      checkKnownRegion(scene.truth,match);
    }
  }
  assertSceneIntervals(scenes);
  requireExposure(scenes);
  assert.equal(new Set(result.map(r=>r.source.sha256)).size,result.length,'Repeated PCM counted as independent exposure');
  assert.equal(new Set(pos.map(r=>workIdentity(r.source.source))).size,pos.length,'Duplicate positive source');
  assert.ok(pos.every(r=>r.source.recordist && hex256.test(r.source.originalSha256) &&
    hex256.test(r.source.decodedAudioSha256)), 'Missing isolated positive source identity');
  const transient = new Set(['scream','gunshot','explosion','glass_break']);
  for (const id of rules.targetClasses) assert.ok(pos.filter(r => r.label.id === id).length >= 10, 'Missing positives: '+id);
  assert.deepEqual(mix.map(r => r.source.positiveSha256).sort(),
    pos.filter(r => transient.has(r.label.id)).map(r => r.source.sha256).sort(), 'Every transient needs exactly one mixture');
  for (const trial of mix) {
    const background = scenes.find(r => r.source.sha256 === trial.source.bedSha256);
    const positive = pos.find(r=>r.source.sha256===trial.source.positiveSha256);
    assert.ok(positive && trial.source.positiveFile===positive.label.file && trial.label.id===positive.label.id &&
      trial.label.onsetMs===positive.label.onsetMs && trial.label.offsetMs===positive.label.offsetMs &&
      trial.source.samples===positive.source.samples && trial.source.source===positive.source.source,
      'Mixture references the wrong foreground or event bounds');
    assert.ok(background && background.source.genre === trial.source.genre && Math.abs(trial.source.achievedReferenceDb-9)<0.001);
    const {bedStartMs:start,bedEndMs:end} = trial.source;
    assert.ok(trial.source.bedFile===background.source.file && trial.source.bedSource===background.source.source &&
      start >= 0 && end-start===trial.source.samples/16 && end <= background.truth.durationMs, 'Wrong bed or truncated mix');
    assert.ok(review(background.truth).excluded.every(i => i.offsetMs <= start || i.onsetMs >= end),
      'A mixed trial overlaps a target or uncertain interval');
  }
  const mixAudit=path.join(root,'mixed','audit.json');
  const evidence=await json(mixAudit);
  assert.equal(evidence.split,split); assert.equal(evidence.records,mix.length);
  for (const [key,file,lf] of [
    ['positiveLabelsSha256','positives/labels.csv',false],['labelsSha256','mixed/labels.csv',false],
    ['sceneLabelsSha256LF','scenes/labels.json',true],['policySha256LF','tools/eval/r5-mix-policy.md',true]]) {
    const absolute=file.startsWith('tools/') ? file : path.join(root,file);
    const bytes=await readFile(absolute);
    assert.equal(evidence[key],sha256(lf ? Buffer.from(bytes.toString('utf8').replaceAll('\r\n','\n')) : bytes),
      'Mixtures were made against different labels or policy: '+key);
  }
  files.push(mixAudit,path.join(root,'positives','selection.json'));
  const tracked = new Set(git(['ls-files','-z','--',root]).split('\0'));
  for (const file of [...files,...result.map(e=>path.join(e.dir,e.label.file))]) {
    assert.ok(tracked.has(file.split(path.sep).join('/')), 'Freeze requires tracked fixture and reference: '+file);
  }
  const stamp = [];
  for (const file of files) stamp.push([path.relative(root,file).split(path.sep).join('/'),
    sha256(Buffer.from((await readFile(file,'utf8')).replaceAll('\r\n','\n')))]);
  return {rows:result, manifestSha256:sha256(Buffer.from(JSON.stringify(stamp)))};
}

export function mixedResult(core, row) {
  const p = wetTimeline(core, row, [row.id], true, true);
  return {id:row.id, onsetWet:p.onsetWet, leakMs:p.firstNewEndpointMs === null ? null : p.firstNewEndpointMs - row.onsetMs,
    conventionalLeakMs:p.firstEndpointMs === null ? null : p.firstEndpointMs - row.onsetMs,
    eventMs:row.offsetMs-row.onsetMs, atTargetMs:p.atTargetMs, reducedMs:p.reducedMs};
}

function score(core, row, entry) {
  if (entry.group === 'scenes') {
    const result = {};
    for (const [key, enabled] of [['on', true], ['off', false]]) {
      const {episodes} = wetTimeline(core, row, core.CLASS_IDS, enabled);
      result[key] = {...scoreStarts(episodes, entry.truth), episodes};
    }
    return result;
  }
  if (entry.group === 'mixed') return mixedResult(core, row);
  return {id:row.id, detected:maxOverlapping(row) >= med(core)[row.id],
    ...replay(core, row, configured(core, [row.id], true))};
}

export function mixGroup(xs) {
  const duration=xs.reduce((n,r)=>n+r.eventMs,0);
  const duty=key=>duration ? 100*xs.reduce((n,r)=>n+r[key],0)/duration : null;
  return {total:xs.length, reached:xs.filter(r => r.leakMs !== null).length,
    within150:xs.filter(r => r.leakMs !== null && r.leakMs <= 150).length,
    atTargetPercent:duty('atTargetMs'), reducedPercent:duty('reducedMs'),
    conventional:xs.filter(r => r.conventionalLeakMs !== null).length, preDucked:xs.filter(r => r.onsetWet < 0.95).length};
}

export function summary(core, rows, name) {
  const natural = rows.filter(r => r.group === 'scenes');
  const pos = rows.filter(r => r.group === 'positives').map(r => r[name]);
  const mixed = rows.filter(r => r.group === 'mixed').map(r => r[name]);
  const sceneGroup = rs => ({on:sumScenes(rs.map(r => r[name].on)), off:sumScenes(rs.map(r => r[name].off))});
  const {perClass, A4, A5, overrun} = summarize(core, pos);
  return {perClass, A4, A5, overrun, scenes:sceneGroup(natural),
    genres:Object.fromEntries(rules.genres.map(g => [g, sceneGroup(natural.filter(r => r.genre === g))])),
    mixed:mixGroup(mixed), mixedByClass:Object.fromEntries(core.CLASS_IDS.map(id => [id, mixGroup(mixed.filter(r => r.id === id))]))};
}

export function gates({r5, r4, r3}) {
  const on = r5.scenes.on;
  return {
    blindExposure:on.cleanMs >= rules.minCleanMinutes * 60000 && on.uncertainMs <= on.durationMs * rules.maxUncertainFraction &&
      rules.genres.every(g => r5.genres[g].on.cleanMs >= rules.minCleanMinutesPerGenre * 60000),
    a2:rules.requiredRecall.every(id => r5.perClass[id].recall >= rules.minRecall && r5.perClass[id].hits >= r4.perClass[id].hits),
    a3:on.per10min !== null && on.per10min <= rules.maxFalseDucksPer10Min,
    a4:r5.A4.medianAllMs !== null && r5.A4.medianAllMs <= rules.maxTransientMedianMs,
    background:r5.mixed.total > 0 && r5.mixed.reached >= Math.max(r4.mixed.reached, r3.mixed.reached)
  };
}

export function verifyDevelopmentRows(core, measured, manifest) {
  assert.equal(measured.split,'dev');
  assert.equal(measured.files.length,manifest.rows.length);
  for (const [i,entry] of manifest.rows.entries()) {
    const file=measured.files[i];
    assert.equal(file.file,entry.label.file); assert.equal(file.group,entry.group);
    assert.equal(file.sha256,entry.source.sha256); assert.equal(file.genre,entry.source.genre);
    assert.match(file.scoreSha256,hex256);
    assert.equal(file.windows,Math.max(0,1+Math.floor((entry.source.samples-15600)/1600)));
    for (const k of ['r5','r4','r3']) {
      if (entry.group!=='scenes') {
        assert.equal(file[k].id,entry.label.id);
        continue;
      }
      for (const mode of ['on','off']) {
        const {episodes,...recorded}=file[k][mode];
        assert.deepEqual(scoreStarts(episodes,entry.truth),recorded,'Scene exposure or starts changed');
      }
    }
  }
  for (const k of ['r5','r4','r3']) {
    assert.deepEqual(measured.metrics[k],summary(core,measured.files,k),'Inconsistent dev summary: '+k);
  }
  assert.deepEqual(measured.gates,gates(measured.metrics));
}

// Native score caches exist only on dev. Times and scores are shared across
// versions, but never across different PCM/model/scheduler inputs.
async function cacheStamp() {
  const inputs = ['packages/detector-yamnet/assets/yamnet.tflite','packages/detector-yamnet/src/index.ts',
    'packages/detector-yamnet/src/mapping.json','packages/detector-yamnet/src/families.json',
    'packages/engine/src/resampler.ts','tools/eval/infer.py','tools/eval/release-replay.mjs'];
  return sha256(Buffer.from(JSON.stringify(await Promise.all(inputs.map(async f => sha256(await readFile(f)))))));
}

async function cachedBackend(core, source, backend, stamp) {
  const base = path.join('work','r5-dev-native',stamp), file = path.join(base, source.sha256+'.json');
  let saved, cursor = 0;
  try {saved = await json(file);} catch(e) {if (e.code !== 'ENOENT') throw e;}
  const rows = [];
  return {
    async classify(windows) {
      if (!saved) {
        const batch = await backend.classify(windows,core);
        rows.push(...batch);
        return batch;
      }
      const batch = saved.slice(cursor,cursor+windows.length);
      cursor += windows.length;
      assert.equal(batch.length, windows.length);
      assert.ok(batch.every((d,i) => d.tStartMs === windows[i].tStartMs && d.tEndMs === windows[i].tEndMs));
      return batch;
    },
    async finish() {
      if (saved) assert.equal(cursor, saved.length);
      else {await mkdir(base,{recursive:true}); await writeFile(file,JSON.stringify(rows));}
    }
  };
}

export async function evaluate(split, manifest, journal, preview = false) {
  assert.ok(!preview || split === 'dev');
  const inputHash=await evaluationInputsHash();
  const deployed = await loadCore();
  const core = preview ? {...deployed,defaultConfig:() => applyCandidateC(deployed.defaultConfig())} : deployed;
  assert.ok(core.defaultConfig().transientGuard.enabled);
  assert.equal(core.HOP_SAMPLES,1600); assert.equal(core.WINDOW_SAMPLES,15600); assert.equal(protocol.tickMs,5);
  const r4 = await loadEngineAt(rules.reference), r3 = await loadEngineAt(rules.backgroundReference);
  const stamp = split === 'dev' ? await cacheStamp() : null;
  const positives = split === 'dev' ? named(await cachedPositiveRows()) : null;
  const backend = nativeBackend(), rows = [];
  try {
    for (const entry of manifest.rows) {
      const {group, dir, label, source} = entry;
      const full = path.join(dir,label.file);
      assert.equal(sha256(await readFile(full)),source.sha256,'Fixture changed before inference: '+full);
      let row;
      if (positives && group === 'positives') row = versionRow(core, positives.get(label.file));
      else {
        const pipe = split === 'dev' ? await cachedBackend(core, source, backend, stamp) : backend;
        row = await prepare(dir, label, core, pipe);
        if (split === 'dev') await pipe.finish();
      }
      assert.equal(row.rate,16000); assert.equal(row.sha256,source.sha256,'Decoded different fixture');
      assert.equal(row.durationMs*16,source.samples,'Actual fixture duration differs from source ledger');
      assert.equal(row.detections.length,Math.max(0,1+Math.floor((Math.round(row.durationMs*16)-15600)/1600)));
      if (group === 'scenes') assert.equal(row.durationMs,entry.truth.durationMs);
      const measured = {group, file:label.file, genre:source.genre, sha256:source.sha256, windows:row.detections.length,
        scoreSha256:sha256(Buffer.from(JSON.stringify(row.detections))), r5:score(core,row,entry),
        r4:score(r4,versionRow(r4,row),entry), r3:score(r3,versionRow(r3,row),entry)};
      await journal?.(measured);
      rows.push(measured);
    }
  } finally {backend.close();}
  const metrics = Object.fromEntries(['r5','r4','r3'].map(key => [key,summary(core,rows,key)]));
  assert.equal(inputHash,await evaluationInputsHash(),'Build or scoring inputs changed during evaluation');
  return {split, configuration:preview ? 'preview-c' : 'production',evaluationInputsSha256:inputHash,
    measuredAt:new Date().toISOString(), engineSourceSha256:await engineSourceHash(),
    modelSha256:sha256(await readFile('packages/detector-yamnet/assets/yamnet.tflite')), config:core.defaultConfig(),
    manifestSha256:manifest.manifestSha256, metrics, gates:gates(metrics), files:rows};
}
