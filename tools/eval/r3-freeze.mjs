import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { git, med, loadEngineAt, sourceKey, checkSplitAudio } from './freeze-utils.mjs';
export { git, med };
import { frozenTextHash, modelPath, readLabels, sha256 } from './release-replay.mjs';

export const rules = JSON.parse(await readFile('tools/eval/r3-protocol.json', 'utf8'));
export const readJson = async p => JSON.parse(await readFile(p, 'utf8'));
const r2 = rules.r2Commit;
const split = rules.splitRoot;

export const loadR2Engine = () => loadEngineAt(r2);

export function gates(metrics) {
  const recall = rules.requiredRecallClasses.map(id => metrics.perClass[id].recall);
  const a3 = metrics.A3On.per10min, a4 = metrics.A4.medianAllMs;
  return {
    A2: recall.every(r => Number.isFinite(r) && r >= rules.minRecallEach),
    A3: Number.isFinite(a3) && a3 <= rules.maxFalseDucksPer10Min,
    A4: Number.isFinite(a4) && a4 <= rules.maxMedianLeakMs
  };
}

function validateDev(current, previous) {
  const gate = gates(current);
  assert.ok(Object.values(gate).every(Boolean), 'Dev A2, guard-ON A3 and pooled A4 must pass before unsealing');
  for (const id of rules.requiredRecallClasses) {
    const a = current.perClass[id], b = previous.perClass[id];
    assert.equal(a.clips, b.clips, 'Changed r2 dev recall denominator for ' + id);
    assert.ok(a.hits >= b.hits, 'Dev recall regression for ' + id);
  }
}

async function validateManifests(core) {
  const labels = await readLabels(split, core.CLASS_IDS);
  const sources = await readJson(split + '/sources.json');
  const byFile = new Map(sources.map(source => [source.file, source]));
  assert.equal(byFile.size, sources.length, 'Duplicate source-manifest row');
  assert.equal(labels.rows.length, sources.length, 'Label/source count mismatch');
  const tracked = git(['ls-files', '--', split + '/audio']).split('\n');
  assert.deepEqual(tracked.sort(), labels.rows.map(r => split + '/' + r.file).sort(), 'Untracked/unused holdout WAV');

  // Only old provenance metadata participates in split auditing.
  const oldCredits = git(['show', r2 + ':fixtures/SOURCES.md']);
  const oldWorks = new Set([...oldCredits.matchAll(/\]\((https?:\/\/[^\n]*?)\)\s*·/g)].map(m => sourceKey(m[1])));
  const oldHashes = new Set(oldCredits.match(/\b[0-9a-f]{64}\b/ig) || []);
  for (const source of JSON.parse(git(['show', r2 + ':fixtures/dev/sources.json']))) {
    oldWorks.add(sourceKey(source.source));
    oldHashes.add(source.sha256);
  }
  const positives = new Set(), negatives = new Set(), hashes = new Set(), genres = new Set();
  let negativeSamples = 0;
  for (const row of labels.rows) {
    const s = byFile.get(row.file);
    assert.ok(s && s.label === row.id && s.onsetMs === row.onsetMs && s.offsetMs === row.offsetMs,
      'Label/source row mismatch: ' + row.file);
    assert.ok(Number.isInteger(s.samples) && 0 <= row.onsetMs && row.onsetMs < row.offsetMs &&
      row.offsetMs <= s.samples * 1000 / rules.inputSampleRate + 0.001, 'Bad sample count or bounds: ' + row.file);
    assert.ok(s.author && s.title && s.license && s.edits && s.source && s.group, 'Missing provenance: ' + row.file);
    assert.ok(/^[a-f0-9]{64}$/.test(s.sha256) && !oldHashes.has(s.sha256) && !hashes.has(s.sha256),
      'Duplicate or invalid audio digest: ' + row.file);
    hashes.add(s.sha256);
    const key = sourceKey(s.source);
    assert.ok(!oldWorks.has(key), 'Source work reused across r2/r3 splits: ' + row.file);
    if (row.id === 'negative') {
      negatives.add(key);
      genres.add(s.group);
      negativeSamples += s.samples;
    } else {
      assert.ok(!positives.has(key), 'Positive source work repeated: ' + row.file);
      positives.add(key);
    }
  }
  assert.ok([...positives].every(source => !negatives.has(source)), 'Positive/negative source work collision');
  for (const id of core.CLASS_IDS) {
    assert.ok(labels.rows.filter(r => r.id === id).length >= rules.minPositivesPerClass, 'Too few positives: ' + id);
  }
  assert.ok(negativeSamples >= rules.minNegativeMinutes * 60 * rules.inputSampleRate, 'Insufficient negative duration');
  assert.ok(negatives.size >= rules.minNegativeWorks && genres.size >= rules.minNegativeGenres, 'Insufficient negative diversity');
  return { labels, byFile };
}

export async function verifyFreeze(revision, core, baseline) {
  assert.match(revision, /^[a-f0-9]{40}$/, 'Supply the full freeze commit SHA');
  assert.equal(git(['rev-parse', 'HEAD']), revision, 'HEAD must be the freeze commit');
  git(['merge-base', '--is-ancestor', r2, revision]);
  const frozenPaths = ['apps/extension', 'packages', 'tools/eval', 'tools/build.mjs', 'fixtures',
    'package.json', 'pnpm-lock.yaml', 'pnpm-workspace.yaml', 'tsconfig.json', 'docs/DESIGN.md', 'eval/r3'];
  assert.equal(git(['status', '--porcelain', '--untracked-files=all', '--', ...frozenPaths]), '',
    'Freeze all source, build inputs, fixtures, dev evidence and protocol before scoring');
  // A2 should use precisely the r2 classifier on exactly the same windows.
  const unchanged = [modelPath, 'packages/engine/src/resampler.ts', 'packages/detector-yamnet/src/index.ts',
    'packages/detector-yamnet/src/families.json', 'packages/detector-yamnet/src/mapping.json',
    'packages/detector-yamnet/src/browser.ts', 'tools/eval/infer.py', 'tools/eval/requirements.txt',
    'tools/eval/release-replay.mjs', 'tools/eval/release-protocol.json',
    'fixtures/audio', 'fixtures/labels.csv', 'fixtures/dev/audio', 'fixtures/dev/labels.csv'];
  assert.equal(git(['diff', '--name-only', r2, revision, '--', ...unchanged]), '',
    'r2 classifier, preprocessing, reference files or frozen replay changed');
  assert.deepEqual(med(core), med(baseline), 'Med thresholds differ from r2');
  assert.equal(core.defaultConfig().transientGuard.enabled, true, 'The r3 gate requires the guard enabled by default');
  assert.equal(core.SAMPLE_RATE, rules.inputSampleRate);
  assert.equal(core.WINDOW_SAMPLES, rules.windowSamples);
  assert.equal(core.HOP_SAMPLES, rules.hopSamples);
  assert.deepEqual([...core.TRANSIENT_IDS], rules.transientClasses);
  const dev = await readJson(rules.devResults);
  validateDev(dev.metrics, JSON.parse(git(['show', r2 + ':eval/dev-results.json'])).metrics);
  const modelSha256 = sha256(await readFile(modelPath));
  assert.equal(modelSha256, '4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf');
  const { labels, byFile } = await validateManifests(core);
  // The freeze's root tree includes the full extension, engine, DSP/defaults,
  // model bytes, worker transport, build inputs and both source manifests.
  const receipt = {
    protocol: rules.id, freeze: revision, freezeTree: git(['rev-parse', revision + '^{tree}']),
    baseline: r2, modelSha256, devResultsSha256LF: frozenTextHash(await readFile(rules.devResults)),
    sourcesSha256LF: frozenTextHash(await readFile(split + '/sources.json')),
    auditSha256LF: frozenTextHash(await readFile(split + '/audit.json')),
    policySha256LF: frozenTextHash(await readFile(split + '/policy.md')),
    protocolSha256LF: frozenTextHash(await readFile('tools/eval/r3-protocol.json')),
    labelsSha256: labels.hash, fileCount: labels.rows.length
  };
  return { labels: labels.rows, byFile, receipt };
}

export const checkAllAudio = (labels, byFile) => checkSplitAudio(split, labels, byFile);
