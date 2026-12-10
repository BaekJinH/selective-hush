# 0.8.2.0 Chrome playback and distribution

## Release decision

**General release is on hold.** The default playback path meets the desktop latency limit and the aligned fail-through test. Simultaneous registered effects uncovered a distinct render-thread load problem on the same desktop. Four registered effects playing together caused a 355 ms continuous silence in the Windows output. Source-specific success and clean-scene error rates are evaluated separately from this integration check.

## Delay and continuity

The frozen ZIP added **81, 82 and 71 ms** in three fresh installed Chrome profiles, for a median **81 ms**. The median Chrome output timestamp estimate was **80.67 ms**. Both the previous build's matched 80 ms measurement and this build's median satisfy A6's 100 ms limit on the tested PC. The 512-sample DSP delay at 48 kHz is 10.67 ms. Hardware after Windows and wireless devices are outside this digital measurement. The short, unrelated 800 Hz marker's peak changed by +0.04 to +0.05 dB relative to the uncaptured reference. The same control lost 13.37–14.89 dB in 0.8.1.0. [Final timing](latency.json) · [Previous matched timing and observer validation](../components-r2/runtime.md)

An initial toolbar handover on an already-playing tab is a separate interval. With every selector off and a continuous generated tone, the frozen build measured **103 ms below −30 dB**, while a reference in another tab remained uninterrupted. Settled level change was under 0.00001 dB. A development prototype that created a silent output context earlier reduced the median from 104 to 97 ms, but in two of three pairs it lengthened the gap. The existing initialization remained in the candidate. [Frozen startup waveform metrics](startup-0.8.2.0.json) · [Three paired development controls](startup-development.json)

Failure during running playback was tested by making the actual processor throw and delaying its document's handler by 180 ms. The continuously connected dry audio remained exact from the failing render quantum across all 15,360 measured samples, with zero silent frames and zero maximum sample error. The other tab continued. The old 0.8.0.1 graph had lost 8,448 frames in the same fixture. [Frozen error recovery](health.json) · [Older graph failure](../components-r2/baseline-fault.json)

## Simultaneously registered samples

The portable warmed stereo cost for the generic engine was a median **16.18% of real-time duration** over three eight-second runs. A separate generated stress case tested overlapping exact registrations along with three enabled built-in classes. Four simultaneously recurring reference signals consumed 63.7% of real-time duration in Node, with P99 5.47 ms per 128-sample call (2.67 ms of source audio). The eight-signal mixture was cheaper in this trial. Computation depends on which candidate offsets and active copies pass matching checks. [Built-in cost](portable-cost.json) · [Registration stress](exact-cost.json)

The same generated workload was then played through the frozen ZIP in a real Chrome tab. A continuous stereo bed was present. For each condition, the table shows the central 3.99 seconds of the isolated browser's WASAPI recording and the change in the offscreen context's native underrun counters during a separate five-second observation of that playback.

| Exact registrations / effects present | 5 ms output blocks below −80 dBFS | Longest consecutive silence | Reported underrun events / duration |
|---|---:|---:|---:|
| 0 / 4 | 0 / 798 | 0 ms | 0 / 0 s |
| 4 / 4 | **479 / 798** | **355 ms** | **310 / 3.10 s** |
| 8 / 8 | 35 / 798 | 170 ms | 141 / 1.41 s |

The graph continued to report ready during these underruns. Thus the processor-error recovery check alone cannot establish uninterrupted output when live processing exceeds its deadline. The 0-reference and 4-reference conditions used the identical four-effect mixture. No user WAV, release quality fixture or website audio was used in this stress test. [Native output and browser counters](exact-native-stress.json)

## Browser controls, sites and package

The installed Korean popup persisted simultaneous gunfire mute and explosion 50% settings after reopening. The original-compare action, example removal and stop/close of just one tab passed. The synthetic 1,500 Hz spectrum example measured −61.10 dB while the concurrent 2,800 Hz tone changed by −0.000079 dB. The CDP and NetLog observers saw zero product off-device requests. A separate calibration extension produced one local test request, observed by each instrument. No uncaught product exceptions were observed. [Health and calibration](health.json) · [Popup](popup-multiple-ko.png)

Naver TV, VOA news and a publicly listed live Twitch channel each produced audible dry and terminal signals with advancing media time. Naver advanced 7.79 s, VOA 7.75 s and Twitch 7.80 s; peak observed terminal RMS values were 0.1150, 0.0701 and 0.0312, respectively. The previously selected Twitch channel had no playable source at the check and its generic fallback selector timed out. A normal Twitch page listed the public live channel used in the successful retry. [Initial site attempts](sites.json) · [Live Twitch retry](twitch-retry.json)

YouTube also passed three 30-second comparisons on the supplied dog-barking video played alongside the local mixed scene. Separate longer attempts on that URL reset to zero with a player error after 30.07 and 30.05 verified media seconds respectively (45.11 and 45.06 wall seconds). The extension still reported active processing. YouTube displayed “문제가 발생했습니다. 새로고침하거나 나중에 다시 시도해 보세요.” The second run observed an anonymous account request returning HTTP 401 and an aborted YouTube fetch. These do not identify the underlying media failure. The 30-minute measurement then used the same public A7 reference clip that had completed a prior project run. [Short real-site comparisons](youtube.json) · [First interrupted attempt](youtube-cpu-attempt1.json) · [Second interrupted attempt](youtube-cpu-attempt2.json) · [Sustained-run measurements](youtube-cpu.json)

Build source `c372925b60921a0203410dda1650f6ca2f771114`. Both TypeScript checks and **141/141 tests** across 19 files passed. The installed ZIP contains 18 files, 358,507 bytes, Korean/English locales, all 318 credited recordings' notices, one local model, and zero evaluation audio. The independent Git-archive rebuild used 63 packages already present in the local store, zero downloads, and reproduced SHA-256 `cd9aebe7b509b68608795771f0022b6cf69d96c31839711e00c34fb483fdd677`. Five older build profiles also reproduced their respective historical digests. [Package](package.json) · [Offline rebuild](source-build.json) · [Tests](tests.json) · [Other profiles](legacy-builds.json)

## Sustained desktop playback

On the alternate 21.581-second public Labrador clip, Chrome credited **1,800.228 seconds of media** over 1,806.796 seconds of wall time and 83 native player loops. Default gunfire, explosion and fragments were at 15% with no added examples. The traced extension renderer consumed 384.547 CPU seconds on an Intel Core i9-10900K, or **21.28% of one logical core** and **1.064% of the 20-logical-core machine**. The working set started at 104.60 MiB, peaked at 121.31 MiB and ended at 120.52 MiB. The browser recorded zero additional underrun events during the measured interval. Of 122 periodic observations, 77 input and 76 terminal readings exceeded 0.0002 RMS. The 15-second snapshots sample a clip with quiet intervals. [Playback measurements and site diagnostics](youtube-cpu.json)

Chrome rendered the graph into its silent sink during this soak. This measurement excludes hardware playback, the separate audio service, GPU and YouTube renderer. Short, below-normal-priority development jobs ran in other processes during part of the interval. The CPU numerator is the traced renderer's own time. Laptop sustained CPU remains unmeasured. [Source playback](<third-party-video-url-removed>)
