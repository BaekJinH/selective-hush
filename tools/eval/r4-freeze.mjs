import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { frozenTextHash, modelPath, readLabels, sha256 } from './release-replay.mjs';
import { checkSplitAudio, engineSourceHash, git, med, sourceKey } from './freeze-utils.mjs';

const read = file => readFile(file, 'utf8').then(JSON.parse);
export const rules = await read('tools/eval/r4-protocol.json');
const baseline = rules.baselineCommit;
const corpusCommit = '739600d043f28f07f4046467735af3ac55556c9e';
const {splitRoot, devRoot} = rules;

export function gates(metrics) {
  const recall = rules.requiredRecallClasses.map(id => metrics.perClass[id].recall);
  const leak = metrics.A4.medianAllMs;
  return {
    A2: recall.every(r => Number.isFinite(r) && r >= rules.minRecallEach),
    A3: Number.isFinite(metrics.A3On.per10min) && metrics.A3On.per10min <= rules.maxFalseDucksPer10Min,
    A4: Number.isFinite(leak) && leak <= rules.maxMedianLeakMs
  };
}

export function retained(current, reference) {
  return rules.requiredRecallClasses.every(id =>
    current.perClass[id].clips === reference.perClass[id].clips &&
    current.perClass[id].hits >= reference.perClass[id].hits);
}

async function inspectSplit(root, core) {
  const labels = await readLabels(root, core.CLASS_IDS);
  const sources = await read(root + '/sources.json');
  const byFile = new Map(sources.map(s => [s.file, s]));
  assert.equal(byFile.size, sources.length);
  assert.equal(labels.rows.length, sources.length);
  const tracked = git(['ls-files', '--', root + '/audio']).split('\n');
  assert.deepEqual(tracked.sort(), labels.rows.map(r => root + '/' + r.file).sort());
  const hashes = new Set(), positiveWorks = new Set(), negativeWorks = new Set(), genres = new Set();
  let samples = 0;
  for (const r of labels.rows) {
    const s = byFile.get(r.file);
    assert.ok(s && s.label === r.id && s.onsetMs === r.onsetMs && s.offsetMs === r.offsetMs, r.file);
    assert.ok(r.onsetMs >= 0 && r.offsetMs > r.onsetMs && Number.isInteger(s.samples) &&
      r.offsetMs <= s.samples / 16 + 0.001, 'Invalid labeled duration: ' + r.file);
    assert.ok(s.author && s.source && s.title && s.license && s.edits && s.group, 'Missing credit: ' + r.file);
    assert.ok(!hashes.has(s.sha256) && /^[0-9a-f]{64}$/.test(s.sha256), 'Repeated or invalid WAV hash: ' + r.file);
    hashes.add(s.sha256);
    const identity = sourceKey(s.source);
    if (r.id === 'negative') {
      negativeWorks.add(identity);
      genres.add(s.group);
      samples += s.samples;
    } else {
      assert.ok(!positiveWorks.has(identity), 'Repeated positive recording: ' + r.file);
      positiveWorks.add(identity);
    }
  }
  assert.ok([...positiveWorks].every(id => !negativeWorks.has(id)));
  assert.ok(samples >= rules.minNegativeMinutes * 60 * 16000 && negativeWorks.size >= rules.minNegativeWorks &&
    genres.size >= rules.minNegativeGenres, 'Negative exposure / diversity is below protocol: ' + root);
  for (const id of core.CLASS_IDS) {
    assert.ok(labels.rows.filter(r => r.id === id).length >= rules.minPositivesPerClass, 'Positive count: ' + id);
  }
  return {labels, byFile, sources, hashes, works:new Set([...positiveWorks, ...negativeWorks])};
}

function assertDisjoint(dev, held) {
  // Read only the source credits and hashes of the sealed earlier experiments.
  const credits = git(['show', baseline + ':fixtures/SOURCES.md']);
  const oldWorks = new Set([...credits.matchAll(/\]\((https?:\/\/[^\n]*?)\)\s*·/g)].map(m => sourceKey(m[1])));
  const oldHashes = new Set(credits.match(/\b[a-f0-9]{64}\b/g) || []);
  for (const p of ['fixtures/dev/sources.json', 'fixtures/r3-holdout/sources.json']) {
    for (const source of JSON.parse(git(['show', baseline + ':' + p]))) {
      oldWorks.add(sourceKey(source.source));
      oldHashes.add(source.sha256);
    }
  }
  for (const s of [dev, held]) {
    for (const work of s.works) assert.ok(!oldWorks.has(work), 'Prior source reused: ' + work);
    for (const hash of s.hashes) assert.ok(!oldHashes.has(hash), 'Prior fixture reused: ' + hash);
  }
  for (const work of dev.works) assert.ok(!held.works.has(work), 'Shared r4 source: ' + work);
  for (const hash of dev.hashes) assert.ok(!held.hashes.has(hash), 'Shared r4 WAV: ' + hash);
  for (const field of ['originalSha256','originalSha1','decodedAudioSha256','recordist','freesoundId']) {
    const known = new Set(dev.sources.map(s => s[field]).filter(Boolean));
    assert.ok(held.sources.every(s => !s[field] || !known.has(s[field])), 'Shared split identity: ' + field);
  }
}

export async function verifyFreeze(revision, core, previous) {
  assert.match(revision, /^[a-f0-9]{40}$/);
  assert.equal(revision, git(['rev-parse', 'HEAD']), 'Use the clean freeze commit');
  git(['merge-base', '--is-ancestor', baseline, revision]);
  git(['merge-base', '--is-ancestor', corpusCommit, revision]);
  assert.equal(git(['diff','--name-only',corpusCommit,revision,'--',devRoot,splitRoot,
    'fixtures/SOURCES.md','tools/eval/r4-protocol.json']), '', 'Source partition or decision contract changed since lock');
  const protectedPaths = ['apps', 'packages', 'tools/eval', 'tools/build.mjs', 'fixtures', 'eval/r4',
    'docs/DESIGN.md', 'package.json', 'pnpm-lock.yaml', 'pnpm-workspace.yaml', 'tsconfig.json'];
  assert.equal(git(['status','--porcelain','--untracked-files=all','--',...protectedPaths]), '', 'Unfrozen inputs');
  const unchanged = ['packages/detector-yamnet', 'packages/engine/src/resampler.ts', 'tools/eval/infer.py',
    'tools/eval/requirements.txt', 'tools/eval/release-replay.mjs', 'tools/eval/release-protocol.json',
    'fixtures/audio', 'fixtures/labels.csv', 'fixtures/dev/audio', 'fixtures/dev/labels.csv', 'fixtures/r3-holdout'];
  assert.equal(git(['diff','--name-only',baseline,revision,'--',...unchanged]), '', 'Changed reference, inference or prior split');
  assert.equal(core.SAMPLE_RATE, rules.inputSampleRate);
  assert.equal(core.WINDOW_SAMPLES, rules.windowSamples);
  assert.equal(core.HOP_SAMPLES, rules.hopSamples);
  assert.equal(core.defaultConfig().transientGuard.enabled, true);
  assert.deepEqual([...core.TRANSIENT_IDS], rules.transientClasses);
  const metrics = await read(rules.devResults);
  const engineSourceSha256 = await engineSourceHash();
  assert.equal(metrics.engineSourceSha256, engineSourceSha256, 'Production DSP differs from the dev-scored source');
  assert.deepEqual(metrics.config, core.defaultConfig(), 'Production defaults differ from the dev-scored values');
  assert.equal(metrics.baseline, baseline, 'Dev baseline revision mismatch');
  const now = med(core), before = med(previous);
  for (const id of core.CLASS_IDS) {
    if (now[id] === before[id]) continue;
    assert.ok(rules.requiredRecallClasses.includes(id) &&
      metrics.baselineMetrics.perClass[id].recall < rules.minRecallEach && now[id] < before[id],
      'Threshold changed beyond predeclared dev recall rescue: ' + id);
  }
  assert.ok(Object.values(gates(metrics.metrics)).every(Boolean), 'New dev release criteria not met');
  assert.ok(retained(metrics.metrics, metrics.baselineMetrics), 'Loss of paired new dev classifier recall');
  const modelSha256 = sha256(await readFile(modelPath));
  assert.equal(modelSha256, '4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf');
  const dev = await inspectSplit(devRoot, core), held = await inspectSplit(splitRoot, core);
  assert.equal(metrics.labelsHash, dev.labels.hash, 'Dev diagnostic labels changed');
  assert.equal(metrics.metrics.A3On.durationMs, dev.sources.filter(s => s.label === 'negative').reduce((n,s) => n+s.samples/16,0));
  for (const id of core.CLASS_IDS) {
    assert.equal(metrics.metrics.perClass[id].clips, dev.sources.filter(s => s.label === id).length);
  }
  assertDisjoint(dev, held);
  const hashes = {};
  for (const [key,file] of Object.entries({devResults:rules.devResults, protocol:'tools/eval/r4-protocol.json',
    sources:splitRoot+'/sources.json', audit:splitRoot+'/audit.json', policy:splitRoot+'/policy.md',
    devSources:devRoot+'/sources.json', devAudit:devRoot+'/audit.json', devPolicy:devRoot+'/policy.md'})) {
    hashes[key+'Sha256LF'] = frozenTextHash(await readFile(file));
  }
  return {
    labels:held.labels.rows, byFile:held.byFile,
    receipt:{protocol:rules.id, freeze:revision, freezeTree:git(['rev-parse',revision+'^{tree}']), baseline, corpusCommit,
      modelSha256, engineSourceSha256, ...hashes, labelsSha256:held.labels.hash, devLabelsSha256:dev.labels.hash, fileCount:held.labels.rows.length}
  };
}

export const checkAllAudio = (labels, byFile) => checkSplitAudio(splitRoot, labels, byFile);
