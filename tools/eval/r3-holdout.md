# r3 single-pass holdout

The development gate, sample sizes, endpoints and comparison policy are fixed in [r3-protocol.json](r3-protocol.json). The r3 CLI accepts only the dedicated split under `fixtures/r3-holdout`. The published r2 reference and paired baseline are pinned to `4f51a609becba4f420730d8408547920df1c3eed`.

During implementation, smoke-test the model bridge and both engines using generated PCM.

```sh
node tools/eval/r3-holdout.mjs --self-check
```

Before scoring, commit the development diagnosis, chosen configuration, `eval/r3/dev-results.json`, production sources, build inputs, evaluator, source-selection policy and complete new corpus. On the frozen revision run the following commands. Substitute the full 40-character Git commit.

```sh
node tools/eval/r3-holdout.mjs --preflight <full-freeze-commit>
node tools/eval/r3-holdout.mjs --frozen <full-freeze-commit>
```

Preflight verifies the Git tree and classifier identity, dev metrics, manifests, input size, source disjointness, declared audio hashes and a synthetic native-model run. It leaves holdout audio unopened. The `--frozen` command requires dev A3 ON and all-event A4 to pass, all four r2 dev recalls to be preserved and unchanged YAMNet, resampling, mapping, window scheduling and Med values. It exclusively creates `eval/r3/holdout.receipt.json`, checks the bytes of every new WAV against its frozen SHA-256 before any holdout inference, then classifies windows in manifest order. For each file a single in-memory window stream supplies every measured mode. The r2 baseline uses the pinned r2 engine and its own native-rate onset features on the same PCM. Both versions receive identical scores, model timings and window coordinates.

The scored files are `eval/r3/holdout-results.json` and its receipt. `metrics` contains r3 A2, A3 ON/OFF, A4, A5, overrun and per-class data. `pairedR2.metrics` contains the same endpoints on the new recordings. Negative groups additionally report total attenuated time, its percentage of negative duration and the longest continuous interval below gain 0.95. `audioGates` covers the three holdout criteria and paired classifier parity. Browser criteria belong in the release report.

An interrupted run retains the exclusive receipt and any completed records in `work/r3-holdout.rows.jsonl`. Inspect those records and report the interruption. The CLI refuses to acquire another run when it finds a receipt, results file, pending write, local journal or reachable Git evidence from a completed evaluation of this split. These are reproducibility controls for this repository. Copies on other machines require coordination with the release owner.
