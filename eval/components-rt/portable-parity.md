# Repeated-effect renderer timing and numerical equivalence

The 0.8.2.0 installed-Chrome stress test had 310 new underrun events at four simultaneously enabled registrations and 355 ms of continuous silence in process loopback. At eight registrations it had 141 new events and 170 ms of continuous silence. These samples were generated specifically for load testing and carry a continuous background tone. [Pre-fix native measurements](../components-r3/exact-native-stress.json)

The Node CPU profile on this workload showed full correlation fits repeatedly subtracting every active voice for each template alignment/phase and repeating its interpolation. The optimized matcher mirrors its input history for contiguous indexing, stores raw input squares, computes each needed shifted probe once, and shares the residual signal among checks with the same set of active voices. The residual keeps the original voice subtraction order and double precision. Each short voice block retains its most recently used interpolated waveform. Left/right rendering uses a shared lookup at the same timestamp and age. A cap of 16 reusable residual windows bounds scratch storage per matcher. Recomputing an evicted window preserves matching decisions. There is no new worker, deadline-driven skipping, future audio, or change to any class/registration setting.

## Matched four-second synthetic stress

Windows desktop i9-10900K, Node v22.20.0. Compare frozen commit c372925b60921a0203410dda1650f6ca2f771114 with the updated engine using the same locally generated stereo inputs, reference controls, 48 kHz rate and 128-sample callbacks. All three built-in impact controls were active. Each trial started with 640 warm-up blocks, then measured 1,500 callbacks. There were three paired trials with alternating baseline/candidate order. A separate Chrome playback soak ran on this host; these below-normal priority process timings include the effect of OS scheduling. The wall-time duty ratio is the time spent in the portable engine divided by simulated playback time.

| Simultaneous references | Median duty, old → updated | Median P95, old → updated | Median P99, old → updated | Late callbacks per trial, old → updated | Worst single callback, old → updated |
|---:|---:|---:|---:|---|---:|
| 0 | 17.32 → 17.71% | 1.22 → 1.29 ms | 1.56 → 1.58 ms | 0/0/0 → 0/0/0 | 2.35 → 2.17 ms |
| 1 | 20.85 → 19.38% | 1.30 → 1.27 ms | 1.72 → 1.75 ms | 1/0/1 → 9/0/0 | 3.37 → 3.92 ms |
| 4 | **64.09 → 25.52%** | **4.12 → 1.44 ms** | **5.23 → 1.89 ms** | **375/378/370 → 0/0/0** | **9.35 → 2.48 ms** |
| 8 | **46.61 → 30.75%** | **2.32 → 1.59 ms** | **3.08 → 2.19 ms** | **38/55/33 → 0/1/0** | **3.92 → 2.70 ms** |

The per-block deadline is 2.667 ms. The condition with four references had the highest pre-fix cost on these specific overlapping signals. The count of references alone does not capture how often they match competing alignments. Renderer averages and percentiles do not establish uninterrupted browser/device output. The new archive has a separate Windows Chrome/WASAPI comparison.

## Output checks

At 0, 1, 4 and 8 references, every pair of stereo renderings was byte-identical across 384,000 signed float32 samples per setting. All 12 paired trials reproduced their signed hashes. A second input family uses separate pseudorandom references with simultaneous repeats, opposite-polarity right channels, reconfiguration, removed then reinserted references and reads of earlier analysis samples. Six sample rates from 8 through 192 kHz matched the frozen baseline after rounding only this transition fixture to 10⁻⁶. The six stored regression hashes also passed in Vitest. No release holdout, native natural-scene capture or test score was used to choose the optimization. [Trial-by-trial data](portable-parity.json) · [Workload generator](../../tools/eval/component-reference-cost.mjs) · [Matched comparison](../../tools/eval/component-runtime-parity.mjs) · [Transition tests](../../packages/engine/test/repeated-runtime.test.ts)

Reproduce from the repository root with the generated inputs in an ignored work directory.

```powershell
node tools/eval/component-reference-cost.mjs . work/unused-runtime-result.json work/components-r3-realtime-inputs
node tools/eval/component-runtime-parity.mjs c372925 work/components-r3-realtime-inputs work/repeated-runtime-parity.json
pnpm exec vitest run packages/engine/test/repeated-runtime.test.ts --maxWorkers=1
```
