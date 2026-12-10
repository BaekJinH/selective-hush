# R5 auxiliary conversation check

The source is the human-refined FSD50K evaluation collection. Each retained recording carries the raw Conversation tag. The narrow clean subset has no target tag or confounding co-label. Uncertain and target-present clips contribute no time to the false-duck rate. Each clip starts with fresh engine state. The three configurations share native scores and arrival times. The paper describes exhaustive refinement in section III-G (the section number in the locked primary policy is a citation error). [Human refinement](https://signalprocessingsociety.org/sites/default/files/uploads/publications_resources/docs/FSD50KFonseca.pdf) · [Primary policy](../../fixtures/r5-supplement/policy.md) · [Secondary policy](../../fixtures/r5-supplement/all-policy.md) · [Sources and credits](../../fixtures/r5-supplement/SOURCES.md).

| Inventory | Whole clips | Clean clips / min | Unknown clips / min | Target-present clips / min |
|---|---:|---:|---:|---:|
| Primary, previously unseen uploaders | 19 | 7 / 2.090 | 12 / 4.053 | 0 / 0.000 |
| All eligible original IDs | 45 | 15 / 4.306 | 27 / 8.973 | 3 / 0.814 |

The primary sample keeps one original for each of 19 new uploaders. It is contained within the 45-recording secondary sample, which has 33 uploaders. Shared uploaders, related recording situations, short durations and frequent engine resets limit generalization. Only conversation is represented. No electronic gameplay capture was established by the source descriptions. Vlog was not sampled.

| Inventory | Engine | Guard | Clean false starts | Guard / classifier / fault | Per 10 clean min | Clean time reduced | All-recording possible false count |
|---|---|---|---:|---:|---:|---:|---:|
| Primary | r4 | ON | 2 | 1 / 1 / 0 | 9.569 | 2.305% | 2–6 |
| Primary | r4 | OFF | 1 | 0 / 1 / 0 | 4.785 | 0.754% | 1–5 |
| Primary | candidateB | ON | 2 | 1 / 1 / 0 | 9.569 | 2.305% | 2–6 |
| Primary | candidateB | OFF | 1 | 0 / 1 / 0 | 4.785 | 0.754% | 1–5 |
| Primary | candidateC | ON | 0 | 0 / 0 / 0 | 0.000 | 0.000% | 0–4 |
| Primary | candidateC | OFF | 0 | 0 / 0 / 0 | 0.000 | 0.000% | 0–4 |
| All 45 | r4 | ON | 3 | 1 / 2 / 0 | 6.967 | 1.947% | 3–29 |
| All 45 | r4 | OFF | 2 | 0 / 2 / 0 | 4.645 | 1.194% | 2–28 |
| All 45 | candidateB | ON | 3 | 1 / 2 / 0 | 6.967 | 1.947% | 3–30 |
| All 45 | candidateB | OFF | 2 | 0 / 2 / 0 | 4.645 | 1.194% | 2–28 |
| All 45 | candidateC | ON | 1 | 0 / 1 / 0 | 2.322 | 0.792% | 1–25 |
| All 45 | candidateC | OFF | 1 | 0 / 1 / 0 | 2.322 | 0.792% | 1–24 |

| Known clean false starts by initiating reason | ON | OFF |
|---|---|---|
| Primary, r4 | rule:dog_bark × 1, transient × 1 | rule:dog_bark × 1 |
| Primary, candidateB | rule:dog_bark × 1, transient × 1 | rule:dog_bark × 1 |
| Primary, candidateC | none | none |
| All 45, r4 | rule:dog_bark × 1, rule:scream × 1, transient × 1 | rule:dog_bark × 1, rule:scream × 1 |
| All 45, candidateB | rule:dog_bark × 1, rule:scream × 1, transient × 1 | rule:dog_bark × 1, rule:scream × 1 |
| All 45, candidateC | rule:scream × 1 | rule:scream × 1 |

The possible-count interval counts every start in known-clean time as false. Its upper end also counts every unresolved start from present and uncertain clips as false. The published presence-only tags do not identify the timestamps of those events. These bounds are counts, and the point rate uses only clean minutes.

The larger inventory includes these whole-clip target annotations from the human refinement:

- baby_cry, scream, 27.06 s. [Freesound recording 59586](https://freesound.org/s/59586/)
- scream, 9.14 s. [Freesound recording 238204](https://freesound.org/s/238204/)
- siren, 12.67 s. [Freesound recording 378252](https://freesound.org/s/378252/)

Original waveforms were resampled once for local replay. No setting was selected from these results. The material is separate from the registered natural development scenes, holdout, and release gate. [Pre-run receipt](supplement-start.json) · [All measured episodes](supplement-results.json).
