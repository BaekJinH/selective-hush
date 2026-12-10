# Selective Hush audio evaluation

The current work is the [r5 blind natural-scene evaluation](r5-protocol.json). The [r5 handoff](../../docs/CLAUDE-HANDOFF-r5.md) lists the achieved measurements and the outstanding blind reference. [r4 single-pass holdout protocol](r4-holdout.md) documents the previous scored release. The following describes the historical r2 experiment and its original dev split.

Run from the repository root with Node.js 22, pnpm 10, Python 3.10+ and an available pinned LiteRT wheel. The WAVs, model and trained label-family lookup are local inputs. Install dependencies before offline evaluation.

```sh
pnpm install --frozen-lockfile
python -m pip install -r tools/eval/requirements.txt --target tools/eval/.python-runtime
```

## Development split

The development split lives in `fixtures/dev`. See [sources and licenses](../../fixtures/SOURCES.md) for per-file provenance. Both cadence controls in the overrun experiment use the engine from baseline commit `aa02cd3`. That Git object must be present for development calibration.

```sh
node tools/eval/calibrate.mjs
```

This command accepts no split or path arguments. It enumerates the dev label manifest, runs the LiteRT model with one CPU thread, calibrates the eight Med thresholds, evaluates the guard grid and writes the production calibration JSON. Individual thresholds use all distinct dev decision regimes: score equality is a hit, so the next higher representable number is also a candidate. The guard uses the production native-rate onset features and the global highest-scoring AudioSet class for each classifier window. The selection criteria and ties are in [release-protocol.json](release-protocol.json). Inspect the dev results, all search candidates, the frozen parameter file and the release design before committing them.

Classifier windows contain 15,600 mono samples at 16 kHz. The production scheduler advances by 1,600 samples. Dev replays cache window scores, family and native inference elapsed time keyed by source-audio, model, scheduler, preprocessing and adapter identity. Each grid replay uses the same measurements. A 5 ms replay tick models result delivery after native inference. Actual browser scheduling and browser WASM performance are measured separately.

The overrun control first measures the previous engine, thresholds, guard and hold at both 250 ms and 100 ms hop. If pooled mean overrun for the hop-only change exceeds 700 ms, the new engine uses a nominal event end 500 ms before the last positive window end. It can only issue a release on the current clock when the first nonconfirming result arrives. The 250 ms stale-positive cap bounds a stalled stream. The dev report compares the new rules with and without that compensated release and includes the denominator for each mean.

## Frozen release test

Commit dev evidence, calibration, evaluator, model adapter, engine, fixtures and release design before execution. Use the committed revision ID at the clean checkout. Ensure Python can import the pinned requirements. `HUSH_PYTHON` optionally selects the interpreter.

```sh
node tools/eval/run.mjs --frozen <r2-freeze-commit>
```

The command validates the freeze and original test manifest, then exclusively creates `eval/release-test.receipt.json` before opening a test WAV. It reads the original 100 files in manifest order and classifies each window once. For each negative, cached results drive guard-on and guard-off replay. Per-class denominators and the all-event medians include misses (ranked last); the report also gives medians among successful attenuations. Guard-on timing on positive clips enables only the labeled class, matching the original protocol. The primary A4 grouping includes glass break; the former three-class grouping is retained for comparison.

The final files are `eval/release-test.json` and its receipt. The final report links these with the separate dev results and browser measurements. If execution is interrupted the receipt retains its status and completed count. Completed rows are journaled to `work/release-test-v2.rows.jsonl`. The receipt prevents a second run against the same benchmark in this checkout. Use the existing result for inspection.

## Corpus reconstruction

The committed WAVs are sufficient for evaluation. Optional preparation uses FFmpeg, NumPy, source metadata and build-time network access. `prepare_fixtures.py` reconstructs the original test corpus. See `prepare_dev.py --help` for dev preparation. Intermediate data and native packages stay under ignored directories. All fixture audio remains outside the extension bundle.
