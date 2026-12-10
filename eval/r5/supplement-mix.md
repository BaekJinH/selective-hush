# R5 auxiliary conversation-background check

Fixed candidate C initiated a new duck reaching the endpoint in **37/72** feasible mixtures, versus 36/72 for r4 and 37/72 for r3. Counting both infeasible placements as misses gives **37/74** for C. This diagnostic overlays isolated foreground events on conversation recorded in the wild. The registered conversation/game/vlog gate and its blind holdout are separate.

| Build | Strict reached / 72 | Strict reached / intended 74 | Strict ≤150 ms | Median over 72, ms | Median over intended 74, ms | Reached-only median, ms | Conventional reached / timely | Pre-ducked | Event time at target / reduced |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| r3 | 37/72 | 37/74 | 0 | 2571.5 | unreached | 515 | 37 / 0 | 0 | 22.73% / 35.62% |
| r4 | 36/72 | 36/74 | 0 | unreached | unreached | 616.5 | 36 / 0 | 0 | 20.47% / 32.61% |
| B | 38/72 | 38/74 | 3 | 1319.5 | 1767.5 | 555 | 38 / 3 | 0 | 23.85% / 37.60% |
| C | 37/72 | 37/74 | 8 | 2490 | unreached | 612 | 37 / 8 | 0 | 22.72% / 34.51% |

| Foreground | Feasible / intended | r3 reached / timely | r4 reached / timely | B reached / timely | C reached / timely |
|---|---:|---:|---:|---:|---:|
| scream | 20/20 | 17 / 0 | 17 / 0 | 17 / 0 | 14 / 0 |
| gunshot | 16/17 | 3 / 0 | 2 / 0 | 3 / 1 | 6 / 4 |
| explosion | 18/18 | 6 / 0 | 6 / 0 | 6 / 0 | 4 / 0 |
| glass_break | 18/19 | 11 / 0 | 11 / 0 | 12 / 2 | 13 / 4 |

| C compared with | Newly reached | Previously reached and now missed |
|---|---:|---:|
| r3 | 6 | 6 |
| r4 | 6 | 5 |

All 15 human-labelled clean conversation recordings were eligible before allocating the 74 fresh isolated transients. Twelve bed recordings were used six times each. Two candidate beds were shorter than the shortest padded foreground (3.755 s). The final unused bed never met the registered 0.004 pre-onset RMS requirement (maximum 0.00219 across otherwise eligible placements). One gunshot (31.732 s) and one glass-break (30.556 s) exceeded even the longest available bed (29.981 s). Neither waveform was shortened or looped.

All feasible mixtures used the registered +9 dB onset reference and exactly the same 3,951 native classifier windows with their measured arrivals in each build. Each fresh engine enabled only the labelled rule and ran guard ON. The strict result requires a new post-onset reduction reaching gain ≤0.20 during the event. A pre-existing reduction counts as a strict miss, even if a conventional endpoint is obtained. Medians include every miss ranked last. All-file lower/upper counts and per-file paired gains/losses are preserved in the JSON. Reused speech beds, clip-level human labels and the deterministic onset-only SNR limit interpretation. No candidate was tuned using this measurement.

[Frozen method](../../fixtures/r5-supplement-mix/policy.md) · [Assignment and exclusions](../../fixtures/r5-supplement-mix/assignment.json) · [Per-mixture source credits](../../fixtures/r5-supplement-mix/SOURCES.md) · [Pre-run receipt](supplement-mix-start.json) · [Results](supplement-mix-results.json)
