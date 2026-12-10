# r4 evaluation

Start from the r3 evidence revision `c3b288156f81e3fca91d8dbd734eced6dc8fc0d8`. The full corpus and decision contract were committed at `739600d043f28f07f4046467735af3ac55556c9e`. The freeze validator compares both splits with that tree. New dev and holdout fixtures have separate source lists. Old split metadata is used for source and recording exclusion. The implementation and parameter search use development evidence only. [Decision and gate definitions](r4-protocol.json)

Run `node tools/eval/r4-holdout.mjs --self-check` with the repository's installed Node dependencies and the pinned local Python LiteRT runtime. It exercises the shipping preprocessor, native model and both portable engines on generated audio.

Before the **first** holdout run, commit the candidate, dev measurements, evaluator, labels, WAVs, licenses, selection policy and both source audits. A metadata and synthetic preflight on the clean freeze is safe. The scoring invocation consumes the new holdout even if interrupted.

```sh
node tools/eval/r4-holdout.mjs --preflight <full-freeze-SHA>
node tools/eval/r4-holdout.mjs --frozen <full-freeze-SHA>
```

The second command exclusively creates `eval/r4/holdout.receipt.json`, validates every WAV hash, then opens one sequential model stream. Both versions and both guard states reuse each window's scores and delivery timestamp. The result and its SHA are in `eval/r4/holdout-results.json` and the receipt. The process also journals completed rows under `work`. A local journal, result, receipt, partial write or reachable Git receipt prevents a second run. Coordinate any clone with the evaluation owner.

After scoring, use `python tools/qa/r4_summary.py` for a read-only verification of the results and release artifacts. It has no model inference path. Reserve a different holdout for future revisions.
