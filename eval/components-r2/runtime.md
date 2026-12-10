# Chrome integration measurements

## Why the old fault test missed a dropout

During normal playback 0.8.0.1 muted its dry path and played the worklet's full processed audio. When the processor threw, Chrome immediately silenced its output. Only the offscreen document's subsequent error event could reconnect the dry signal. A correctness check 700 ms later therefore missed the silent interval.

The updated observation worklet listened to the dry source and final Chrome output in the same render quantum. A local tab generated two continuous tones, all gains were at unity, and the active processing callback threw on command. The offscreen document's JavaScript thread was deliberately occupied for 180 ms during the throw. A 320 ms observer window on this Windows machine measured the effect in samples. It started at the exact failing render frame.

| Chrome 157.0.8103.79 / 48 kHz | Dry-active samples | Consecutive silent output | Aligned sample error after recovery |
|---|---:|---:|---:|
| Original 0.8.0.1 ZIP | 15,360 / 15,360 | **8,448 samples (176.0 ms)** | 0 |
| Development graph control, 0.8.0.1 model | 15,360 / 15,360 | **0 samples (0 ms)** | 0 |
| Frozen 0.8.1.0 ZIP | 15,360 / 15,360 | **0 samples (0 ms)** | 0 |

An early attempt to use the full UI runner for the legacy audio control timed out in Chrome's toolbar screenshot command. The separate fault-only check completed on the same legacy ZIP. [First observer trace](baseline-observer-timeout.json) · [Old fault waveform metrics](baseline-fault.json)

Before packaging the model update, a control copied the 0.8.0.1 ZIP with only its worklet and offscreen JavaScript rebuilt for the revised graph. It retained the original model and the same generated input. Across all 15,360 frames its maximum aligned sample error was zero, including at the render callback that threw. The historical-model control ZIP was used only during development. [Graph control](graph-control-fault.json)

The new graph keeps delay-aligned original samples permanently connected. Its worklet renders only the signed correction to add to the original. Compare smoothly ramps that correction to zero. On processor failure the zero correction emitted by Chrome immediately leaves the original intact. This also allows the first valid correction to ramp in on readiness. The previous graph waited an extra analysis window plus 10 ms before starting its startup ramp. [Built-in verification protocol](runtime-protocol.md)

## Frozen Chrome package and controls

All six integration checks passed on the installed 0.8.1.0 ZIP. Its maximum measured dry/terminal sample error was zero throughout the fault window. The other captured tab kept processing. The Korean popup retained gunfire at mute and explosions at 50% across dismissal/reopen. With only a local spectrum example enabled, its 1,500 Hz tone changed by −61.28 dB and the concurrent 2,800 Hz tone by −0.000066 dB. Holding compare restored both original tones, releasing it restored the 1,500 Hz reduction and removing the example restored aligned dry samples. One toolbar screenshot observer reattached after Chrome dismissed its panel; both screenshots were captured. [Results](health.json) · [Simultaneous settings](popup-multiple-ko.png) · [Registered example](popup-ko.png)

The product monitor reported zero uncaught exceptions. Both CDP and NetLog reported zero attributable external requests. The independent network-observer positive control registered its one localhost request at the server and in both browser observers. The injected processor exception was an intentional fault stimulus. [Network and fault trace](health.json)

The packed ZIP is 339,053 bytes and contains 18 files and 0 evaluation audio files. The source ledger has 325 entries and the bundled credit notice contains all 318 distinct credited recordings. The delivered archive was directly compared with a clean offline rebuild from `8fec8e8fcca6eb5195ad4b22803d05121f1a0b8b` (63 dependency packages reused, 0 downloaded). Both SHA-256 digests are `faa90548d5aff0c18fe668082e5cab2b8c871e7666c16dccf9fa27a6d7d66b1f`. Both TypeScript checks and 139/139 tests across 19 files passed. [Package](package.json) · [Source rebuild](source-build.json) · [Tests](tests.json)

## Native timing observer calibration

The original WASAPI test band-passed each generated marker and counted single threshold crossings separated by 130 ms. On the first three 0.8.1.0 profiles it counted 14 target crossings for seven emitted pairs, so no WASAPI latency could be calculated. The first crossing of each apparent pair coincided with the control-tone edge. Its refractory period expired during the real 800 Hz marker. Chrome output-clock measurements for those runs were 71.45, 81.71 and 82.34 ms. The original instrument completed all three baseline profiles. [Old instrument, previous ZIP](latency-0.8.0.1-band-observer.json) · [Old instrument, new ZIP](latency-0.8.1.0-band-observer.json)

A revised observer projects onto the separate 800 Hz and 2,200 Hz probes in integral-cycle windows and requires at least 18 ms of sustained energy. Validation used generated signals with known delays from 0 through 245 ms, including a target 20 times quieter than the reference and a reference-only negative control. It counted all seven markers in each positive case and zero target markers in the negative; maximum absolute error was 1 ms with abrupt markers and 4 ms across the tested envelopes. The numerical model and installed ZIP stayed frozen. [Calibration inputs and results](timing-observer-calibration.json) · [Observer code](../../tools/qa/timing_tones.py)

| Frozen build | Three matched WASAPI trials | Median | Median Chrome output clock |
|---|---|---:|---:|
| 0.8.0.1 | 71 / 81 / 82 ms | 81 ms | 81.45 ms |
| 0.8.1.0 | 94 / 80 / 71 ms | 80 ms | 81.33 ms |

All 84 direct/captured markers from the six new profiles paired successfully (42 two-frequency pairs per build). The one-millisecond difference between medians is smaller than the measured onset-observer uncertainty and per-profile variation. Both builds meet the 100 ms median requirement on this PC. The same synthetic 55 ms 800 Hz probe also exposes collateral reduction: with gunfire, explosion and fragments enabled, its WASAPI peak frequency amplitude relative to the direct 2,200 Hz control changed by −13.37, −14.89 and −14.17 dB in 0.8.1.0 versus approximately 0 dB in 0.8.0.1. This result concerns the short generated note. It does not provide a rate of false reductions on natural speech or music. [0.8.0.1 digital output](latency-0.8.0.1.json) · [0.8.1.0 digital output](latency-0.8.1.0.json)

Under the active nine-class engine's generic selections, the warmed stereo Node microbenchmark consumed a median 14.90% of one real-time thread over three eight-second inputs. Per-block P99 was 1.02–1.31 ms. The native YouTube test involved three shorter 30-second observations, with 20.99–21.79% of one core in the offscreen renderer including the observation worklet. The 30-minute soak was reserved for the subsequent candidate. [Portable microbenchmark](portable-cost.json) · [YouTube renderer samples](youtube.json)
