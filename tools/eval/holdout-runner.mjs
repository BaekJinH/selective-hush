import assert from 'node:assert/strict';
import { access, mkdir, open, readFile, rename, rmdir, unlink, writeFile, mkdtemp } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { average, configured, loadCore, measureRow, median, nativeBackend, prepare, sha256, summarize } from './release-replay.mjs';
import { git, med, loadEngineAt } from './freeze-utils.mjs';

const encode = value => JSON.stringify(value, null, 2) + '\n';

async function atomicWrite(file, value) {
  const next = file + '.tmp';
  await writeFile(next, encode(value), { flag: 'wx', flush: true });
  await rename(next, file);
}

function parameters(core) {
  const cfg = core.defaultConfig();
  // measureRow obtains fresh production defaults first. Preserve every r3
  // feature/setting that might be absent from the historical parameter format.
  return { med: med(core), ...cfg.transientGuard, holdMs: cfg.holdMs, detectionEndOffsetMs: cfg.detectionEndOffsetMs };
}

function withBaselineFeatures(baseline, row) {
  const analyzer = new baseline.GuardAnalyzer();
  return { ...row, ticks: row.ticks.map(t => {
    const features = [];
    analyzer.push(t.block, row.rate, t.start, feature => features.push(feature));
    return { ...t, features };
  }) };
}

// A low episode count could hide long uninterrupted attenuation. Use the same
// 5 ms wet-gain boundary as release-replay and independently check its count.
function negativeExposure(core, row, guard, expectedEpisodes) {
  const engine = new core.Engine(configured(core, core.CLASS_IDS, guard));
  let wet = 1, index = 0, events = 0, run = 0, longestMs = 0, reducedMs = 0;
  for (const t of row.ticks) {
    const command = engine.gainTarget();
    const dt = t.end - t.start;
    wet = command.value + (wet - command.value) * Math.exp(-dt / command.timeConstantMs);
    if (wet < 0.95) {
      if (run === 0) events++;
      run += dt;
      reducedMs += dt;
      longestMs = Math.max(longestMs, run);
    } else run = 0;
    engine.pushAnalyzedFrames(t.features, t.start, t.end);
    while (index < row.detections.length && row.detections[index].arrives <= t.end) {
      engine.pushDetection(row.detections[index++]);
    }
  }
  assert.equal(events, expectedEpisodes, 'Exposure/episode replay disagreement');
  return { reducedMs, longestMs };
}

function score(core, row) {
  const result = measureRow(core, row, parameters(core));
  if (row.id === 'negative') {
    result.exposureOn = negativeExposure(core, row, true, result.episodes);
    result.exposureOff = negativeExposure(core, row, false, result.guardOff.episodes);
  }
  return result;
}

function metrics(core, rows) {
  const m = summarize(core, rows);
  for (const [mode, key] of [['A3On','exposureOn'], ['A3Off','exposureOff']]) {
    const neg = rows.filter(r => r.id === 'negative');
    m[mode].attenuatedMs = neg.reduce((sum,r) => sum + r[key].reducedMs, 0);
    m[mode].attenuatedPercent = 100 * m[mode].attenuatedMs / m[mode].durationMs;
    m[mode].longestContinuousMs = Math.max(...neg.map(r => r[key].longestMs));
  }
  return m;
}

async function selfCheck(core, baseline) {
  // Exercise the literal production scheduler, native model, dual engine
  // replay and result schema using one generated WAV; no corpus is opened.
  await mkdir('work', { recursive: true });
  const scratch = await mkdtemp(path.resolve('work', 'holdout-check-'));
  const file = 'synthetic.wav', full = path.join(scratch, file);
  const rate = 16000, n = 2 * rate;
  const bytes = Buffer.alloc(44 + n * 2);
  bytes.write('RIFF'); bytes.writeUInt32LE(bytes.length - 8, 4); bytes.write('WAVEfmt ', 8);
  bytes.writeUInt32LE(16, 16); bytes.writeUInt16LE(1, 20); bytes.writeUInt16LE(1, 22);
  bytes.writeUInt32LE(rate, 24); bytes.writeUInt32LE(rate * 2, 28);
  bytes.writeUInt16LE(2, 32); bytes.writeUInt16LE(16, 34); bytes.write('data', 36); bytes.writeUInt32LE(n * 2, 40);
  for (let i = rate; i < rate + 1600; i++) bytes.writeInt16LE(i % 4 < 2 ? 12000 : -12000, 44 + i * 2);
  const backend = nativeBackend();
  try {
    await writeFile(full, bytes, { flag: 'wx' });
    const row = await prepare(scratch, { file, id:'negative', onsetMs:0, offsetMs:2000 }, core, backend);
    const old = withBaselineFeatures(baseline, row);
    const result = score(core, row), ref = score(baseline, old);
    assert.equal(result.windows, 1 + Math.floor((n - core.WINDOW_SAMPLES) / core.HOP_SAMPLES));
    for (const x of [result, ref]) assert.ok(Number.isFinite(x.exposureOn.reducedMs) && Number.isFinite(x.exposureOff.longestMs));
    for (const [version, data] of [[core, row], [baseline, old]]) {
      const positive = score(version, { ...data, id:'gunshot', onsetMs:1000, offsetMs:1100 });
      assert.equal(typeof positive.detected, 'boolean');
    }
    backend.close();
  } catch (error) {
    backend.abort();
    throw error;
  } finally {
    await unlink(full).catch(() => {});
    await rmdir(scratch);
  }
}

async function rejectExistingRun({receiptPath, resultsPath, journalPath}) {
  for (const file of [receiptPath, resultsPath, journalPath, receiptPath + '.tmp', resultsPath + '.tmp']) {
    try { await access(file); }
    catch (error) { if (error.code === 'ENOENT') continue; throw error; }
    throw Error('Previous or interrupted holdout run exists: ' + file);
  }
  assert.equal(git(['log','--all','-1','--format=%H','--',receiptPath,resultsPath]), '',
    'A reachable commit already records this holdout run');
}

async function run(core, baseline, freeze, experiment, paths) {
  const {rules, baselineCommit, gates, checkAllAudio, currentName, baselineName, summarizeComparison} = experiment;
  const {receiptPath, resultsPath, journalPath} = paths;
  const { labels, byFile, receipt } = freeze;
  const rows = [], oldRows = [], times = [];
  Object.assign(receipt, { status:'started', startedAt:new Date().toISOString(), completedFiles:0, modelWindows:0 });
  // Acquisition is durable and exclusive across concurrent CLI processes.
  await writeFile(receiptPath, encode(receipt), { flag:'wx', flush:true });
  let journal, backend;
  try {
    journal = await open(journalPath, 'wx');
    await checkAllAudio(labels, byFile);
    backend = nativeBackend();
    for (const label of labels) {
      const row = await prepare(rules.splitRoot, label, core, backend);
      const source = byFile.get(row.file);
      assert.equal(row.sha256, source.sha256);
      assert.equal(row.rate, rules.inputSampleRate);
      assert.equal(row.durationMs, source.samples * 1000 / row.rate);
      const expected = Math.max(0, 1 + Math.floor((source.samples - core.WINDOW_SAMPLES) / core.HOP_SAMPLES));
      assert.equal(row.detections.length, expected, 'Unexpected number of scheduler windows');
      const currentResult = score(core, row);
      const baselineResult = score(baseline, withBaselineFeatures(baseline, row));
      const scoresSha256 = sha256(Buffer.from(JSON.stringify(row.detections)));
      await journal.writeFile(JSON.stringify({ [currentName]:currentResult, [baselineName]:baselineResult, scoresSha256 }) + '\n');
      await journal.sync();
      rows.push({ ...currentResult, scoresSha256 });
      oldRows.push(baselineResult);
      for (const d of row.detections) times.push(d.ms);
    }
    backend.close();
    backend = undefined;
    const measured = metrics(core, rows), reference = metrics(baseline, oldRows);
    const differences = rows.filter((row,i) => row.id !== 'negative' && row.detected !== oldRows[i].detected).length;
    const gate = gates(measured);
    const output = {
      split: path.basename(rules.splitRoot), freeze:receipt.freeze, protocol:rules.id, config:core.defaultConfig(),
      measuredAt:new Date().toISOString(), receipt:'holdout.receipt.json',
      machine:{ cpu:os.cpus()[0].model, node:process.version, logicalCpus:os.availableParallelism() },
      inference:{ windows:times.length, medianMs:median(times), meanMs:average(times), heldoutPasses:1 },
      metrics:measured, files:rows,
      ['paired' + baselineName.toUpperCase()]:{ commit:baselineCommit, metrics:reference, files:oldRows },
      ...summarizeComparison(gate, differences, measured, reference)
    };
    await atomicWrite(resultsPath, output);
    Object.assign(receipt, {
      status:'complete', completedAt:output.measuredAt, completedFiles:rows.length, modelWindows:times.length,
      heldoutPasses:1, outputSha256:sha256(await readFile(resultsPath))
    });
    await atomicWrite(receiptPath, receipt);
    console.log(JSON.stringify({ completedFiles:rows.length, modelWindows:times.length, audioGates:output.audioGates,
      A3On:measured.A3On, A3Off:measured.A3Off, A4:measured.A4, output:resultsPath }, null, 2));
  } catch (error) {
    backend?.abort();
    Object.assign(receipt, { status:'interrupted', completedFiles:rows.length, modelWindows:times.length, error:String(error) });
    await atomicWrite(receiptPath, receipt);
    throw error;
  } finally {
    await journal?.close();
  }
}

export async function executeHoldout(experiment, args = process.argv.slice(2)) {
  const {currentName, baselineName, baselineCommit, verifyFreeze} = experiment;
  const dir = 'eval/' + currentName;
  const paths = {
    receiptPath: dir + '/holdout.receipt.json',
    resultsPath: dir + '/holdout-results.json',
    journalPath: 'work/' + currentName + '-holdout.rows.jsonl'
  };
  if (!(args.length === 1 && args[0] === '--self-check') &&
      !(args.length === 2 && ['--preflight','--frozen'].includes(args[0]))) {
    throw Error('Use --self-check, --preflight <full-freeze-commit>, or --frozen <full-freeze-commit>');
  }
  const [core, baseline] = await Promise.all([loadCore(), loadEngineAt(baselineCommit)]);
  if (args[0] === '--self-check') {
    await selfCheck(core, baseline);
    console.log('Synthetic native model and paired portable replays passed:', currentName, baselineName);
  } else {
    await rejectExistingRun(paths);
    const freeze = await verifyFreeze(args[1], core, baseline);
    await selfCheck(core, baseline);
    if (args[0] === '--preflight') {
      console.log(JSON.stringify({ status:'preflight passed', holdoutWaveformsOpened:0, ...freeze.receipt }, null, 2));
    } else {
      await run(core, baseline, freeze, experiment, paths);
    }
  }
}
