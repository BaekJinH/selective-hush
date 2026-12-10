# Registered-effect output in Windows Chrome

The original eight generated examples and their continuous stereo background are identical across revisions. Each run used a new installed Chrome 157 profile. Each timed cell covers roughly four central seconds of the process-loopback output, with simultaneous native Web Audio counters observed for five seconds. The neutral control and four-registration case use exactly the same four-signal mixture. A separate paired observation estimates per-source gain against the generated stems and the input before processing.

| Development build and condition | Silent 5 ms blocks by trial | Longest silence by trial | New Web Audio underruns by trial | Registered-source gains in the paired trial |
|---|---|---|---|---|
| 0.8.2.0, four synchronous | 479, 356 | 355, 325 ms | 310, 224 | −16.07 to −17.98 dB |
| 0.8.2.0, eight synchronous | 35, 0 | 170, 0 ms | 141, 0 | −1.92 to −3.15 dB |
| 0.8.2.1, four optimized synchronous | 0, 0, 0 | 0, 0, 0 ms | 1, 2, 4 | −12.89 to −13.52 dB |
| 0.8.2.1, eight optimized synchronous | 20, 0, 0 | 95, 0, 0 ms | 11, 0, 0 | −1.91 to −3.10 dB |
| 0.8.2.3, four worker | 7, 0, 0 | 35, 0, 0 ms | 4, 0, 0 | −1.24 to −1.61 dB |
| 0.8.2.3, eight worker | 0, 0, 0 | 0, 0, 0 ms | 0, 0, 0 | −1.68 to −3.19 dB |

The gain estimates above include seven aligned events per condition and preserve the bed within 0.007 dB. Worklet estimates can still contain output during periods in which the operating system's audio rendering misses deadlines. The native Windows output supplies the continuity check. The development trials after the initial comparisons alternated worker, synchronous, synchronous and worker to reduce systematic order bias. The native counters include underruns shorter than the 5 ms numerical-silence criterion. [Protocol](stress-protocol.md) · [First 0.8.2.0 measurements](../components-r3/exact-native-stress.json) · [Repeated 0.8.2.0](native-original-0.8.2.0.json) · [Synchronous trial 1](native-original-0.8.2.1.json) · [Trial 2](native-original-0.8.2.1-trial2.json) · [Trial 3](native-original-0.8.2.1-trial3.json) · [Worker trial 1](native-original-0.8.2.3.json) · [Trial 2](native-original-0.8.2.3-trial2.json) · [Trial 3](native-original-0.8.2.3-trial3.json)

## Selected implementation on the development workload

The selected 0.8.2.4 build keeps up to four distinct enabled exact registrations synchronous and moves five or more to a dedicated worker. On the common development workload, 4, 5, 6, 7 and 8 registrations had zero silent Windows 5 ms blocks in the primary trial. Chrome reported one new ten-millisecond underrun with four registrations. Counts for 5–8 were zero. Known foreground projection ranged from −1.23 to −3.20 dB across the 5–8 cases, with bed change smaller than 0.002 dB. This falls well short of the requested 0% endpoint. [Routing-boundary output and foreground results](native-original-0.8.2.4.json)

The four-registration result was sensitive to what Chrome delivered to the extension. In the first trial, dry-to-reference correlation was approximately 0.966 and the four source gains ranged from −1.25 to −1.60 dB. In another fresh profile, playback was scheduled on a 512-sample source-clock boundary. Dry correlation rose to approximately 0.996. For both 0→4 and 8→4, the extension reported synchronous processing and the four source gains ranged from −12.52 to −13.39 dB. Eight activated the worker and gave −1.95 to −3.14 dB. Under the same scheduling rule, 0.8.2.1 gave −16.07 to −17.46 dB with four. These native observations establish variability at this dense overlap; they do not isolate the underlying resampler or acquisition phase. [Hybrid transition](native-transition-0.8.2.4.json) · [Synchronous control](native-transition-0.8.2.1.json)

To separate the two implementations from the waveform they received, the archived 0.8.2.1 and 0.8.2.4 worklets then processed each of four original development captures as identical dual-mono input. All four registered examples were enabled. The two builds produced **identical output on every one of 923,648 input frames**. On the ordinary weak input, both attenuated the four known signals by just 1.54–1.93 dB. On the other three captured inputs both delivered 13.80–19.81 dB attenuation. A separate controlled phase shift measured waveform error against an ideal mute for 0, 0.125, 0.25, 0.375 and 0.5 samples of shift. Error was respectively −5.25, −4.56, −4.63, +1.29 and 0 dB relative to unchanged playback. The sample grid measurably changes cancellation accuracy. Native capture also changes the waveform and these tests do not determine the contribution of each acquisition effect. [Identical archived-worklet replay](dev-captured-replay.json) · [Controlled fractional shift](phase-dependence.json)

The 13-second comparison presents the same 4.00-second generated scene three times at its original recorded level. At 0.0 s hear the unprocessed Chrome output, at 4.5 s hear 0.8.2.0 with four examples at mute, and at 9.0 s hear 0.8.2.4 with the same four settings. Each take was aligned to the same first media frame and includes all silence and OS discontinuities. In the actual exported older take, **422/800 blocks** fell below −80 dBFS, with **355 ms** of continuous silence. The final take had **0/800**, with **0 ms** of continuous silence. [Listen to the Windows output](registered-four-comparison.wav) · [Gain, hashes and offsets](registered-four-comparison.json)

## Reserved staggered workload

The selected source was fixed at `3414dafbb3b271cb86710a69d547e62525291619` and the ZIP at `0769c1083387800b366a1485144a44a266dc850db23c1e5f86017bf2a9c893ac` before a single fresh profile per build received the changed sound signatures. The two runs used identical pre-generated files. **The zero-interruption criterion failed** for four registered sounds. All other conditions had zero new underruns and zero silent Windows blocks on 0.8.2.4.

| Registrations / sounds present | Older silent 5 ms blocks | Final silent 5 ms blocks | Longest gap, old → final | Native underruns, old → final |
|---|---:|---:|---|---|
| 0 / 4 | 0 / 798 | 0 / 798 | 0 → 0 ms | 0 → 0 |
| 8 / 0 | 0 / 798 | 0 / 800 | 0 → 0 ms | 6 → 0 |
| 1 / 1 | 1 / 800 | 0 / 798 | 5 → 0 ms | 1 → 0 |
| 4 / 4 | 418 / 796 | 5 / 800 | 600 → 25 ms | 276 → 3 |
| 8 / 8 | 26 / 798 | 0 / 802 | 115 → 0 ms | 14 → 0 |

| Paired native source result | Older gain | Selected gain | Selected background gain |
|---|---|---|---|
| Single effect | −33.57 dB | **−4.16 dB** | −0.025 dB |
| Four simultaneous effects | −9.31 to −11.83 dB | **−9.69 to −13.36 dB** | −0.009 dB |
| Eight simultaneous effects | −4.00 to −16.00 dB | **−1.04 to −1.81 dB** | +0.0006 dB |
| No registered effect present, eight enabled | Total output −0.000015 dB | Total output −0.000006 dB | Whole generated bed |

The paired probes aligned all eight test events in every active condition. Source-to-live-input correlations for the selected one-, four- and eight-effect runs were 0.992, 0.972–0.973 and 0.939–0.953. In the eight-effect run, the worker reported zero applied frames after 2,028 submitted blocks. That run provides no evidence of timely waveform-specific corrections; ordinary built-in masks remained active and the output still contained most of each registered effect. The per-effect rows also show why quieter output and fewer stutters alone cannot establish a successful mute. The independent results were retained without changing the selected settings or installation package. [Original measurements](native-reserved-0.8.2.0.json) · [Selected release measurements](native-reserved-0.8.2.4.json) · [Frozen inputs](stress-fixtures.json)

## Sustained resource measurement on the selected ZIP

An isolated installed Chrome profile played the public 21.581-second Labrador video in its ordinary YouTube player at 1× across 83 natural loops. The three default selections were at 15% and there were no reference examples. Over **1,800.222 seconds of verified media** and **1,806.797 seconds of wall time**, the extension's traced renderer consumed **384.500 CPU seconds**, or **21.28% of one logical Intel i9-10900K core** and **1.064% of the 20-logical-core desktop**. Working set was 101.62 MiB initially, peaked at 119.50 MiB and ended at 115.69 MiB. All 122 observations showed a healthy engine and no player error. The 15-second snapshots exceeded 0.0002 RMS in 78 dry readings and 75 final-output readings. One native underrun preceded the timed interval. The interval added zero. Absolute hardware output is excluded because the captured graph used Chrome's silent sink during this long run. GPU, the separate audio service and the video-page renderer are outside the measured process. Laptop CPU remains unmeasured. [Final 0.8.2.4 desktop trace](youtube-cpu-0.8.2.4.json) · [Earlier 0.8.2.0 trace on the same source](../components-r3/youtube-cpu.json) · [Public YouTube source](<third-party-video-url-removed>)
