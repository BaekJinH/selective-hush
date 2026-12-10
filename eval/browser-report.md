**Historical v0.1.0 evidence** · Baseline `aa02cd3`. The v0.2.0 release gate is in [report.md](report.md).

## Browser and package acceptance

Tests below used the unpacked extension on Windows. The live-site runner invoked the actual toolbar action in isolated profiles and sampled the output of the production gain node. For A6, headed Chromium measured output-device timestamps. Live-site screenshots and the recording cover the test browser page. Installed Chrome 156.0.8078.81 and Edge 156.0.4314.58 also captured a local audio tab and reported a transient gain target of 0.30. [Chrome](evidence/chrome-smoke.json) · [Edge](evidence/edge-smoke.json) · [ZIP contents](evidence/package.json)

| Row | Result | Measurement |
|---|---|---|
| A1 | PASS, local CI mode | `CI=true pnpm test` passed 6/6 portable JSON vectors (±0.02) and 18/18 tests overall. The workflow is checked in. A hosted CI run is unverified. |
| A6 | FAIL | **81.92 ms** added at pre-delay 0 vs ≤50 ms. Three fresh-profile run medians were 91.21, 81.92 and 64.32 ms, seven paired markers per run. |
| A7 | Desktop PASS; target laptop [UNVERIFIED] | **8.57% of one logical core** (0.429% of the 20-thread machine). 154.875 renderer CPU seconds in 1,807.062 s wall, covering **1,800.249 s** of verified YouTube playback. 15 s sample p95 12.88%, peak 14.63% of one core. The specified midrange laptop was unavailable. [Final-build samples](evidence/youtube-cpu.json) |
| A8 | FAIL | Real processed audio on **3/4** sites: YouTube, Twitch live and VOA. Vimeo's player returned HTTP 401 before it exposed any video. The required YouTube recording is included. |
| A9 | PASS | After real worker termination, the extension commanded 0.2 at **957.1 ms**. Actual post-gain RMS reached the ±0.02 band at **1,016.5 ms** (limit 1,500 ms). A replacement worker recovered. A separate failed-worklet probe stayed at 0.2 until explicit stop. [Final-build fault probe](evidence/local-final.json) |
| A10 | PASS | **0 external requests** attributable to the extension during live capture, bundled inference and worker restart. CDP observed 8 local worker, JS, WASM and model reads. Process-wide NetLog observed 7 URL jobs. [Final-build network evidence](evidence/local-final.json) |
| A11 | PASS | TypeScript checks and `pnpm build` succeeded. The unpacked extension and manifest-at-root ZIP contain 22 files, zero fixture WAVs, and the local model, JS and both WASM variants. The ZIP is 7,369,604 bytes, SHA-256 `658f93328d8cbf11baaaac9b6efbc65d4cd5599d40ec72eac81c2c32df3ec221`. |

### Live player evidence

| Site | Playback and signal | Evidence |
|---|---|---|
| YouTube | Media time advanced 4.668 → 36.927 s. With only dog/siren rules selected and guard off, 107 observations showed a class hit. A frame shows `rule:dog_bark` and gain 0.300. Peak sampled output RMS was 0.1409. | [30 s screen recording with processed audio](evidence/youtube-duck-30s.mp4) · [frame](evidence/youtube-duck.png) · [observations and URL](evidence/youtube-playback.json) |
| Twitch live | Media time advanced 2.128 → 10.253 s. Peak sampled output RMS was 0.2314. The earlier clip did not start. | [screen](evidence/twitch-playback.png) · [observations and URL](evidence/twitch-playback.json) |
| News player, Voice of America | Media time advanced 1.732 → 9.130 s. Peak sampled output RMS was 0.0972. | [screen](evidence/news-playback.png) · [observations and URL](evidence/news-playback.json) |
| Vimeo | The page requested human verification. Its player endpoint returned 401 and displayed “We couldn't verify the security of your connection.” No video element was available for a playback test. | [screen](evidence/vimeo-attempt.png) · [attempt and URL](evidence/vimeo-playback.json) |

The YouTube capture is 30.000 s with H.264 video and AAC audio. The lower strip displays actual sampled engine state and gain. The audio track comes from the post-gain signal. The viewed dog-bark video belongs to Dayhan RV. The capture is supplied as private evaluation evidence. [Original video](<third-party-video-url-removed>)

The final build was reproduced from the committed sources with a frozen lockfile, offline package cache, 18 passing tests and a byte-identical ZIP. [Independent rebuild](evidence/source-build.json)

The Korean and English popups were exercised with real captured tabs. Chrome reported three active streams, displayed the limit on the fourth tab, and reported a stopped stream after the master switch was turned off. The source playback clock continued. [Korean popup](evidence/popup-ko.png) · [English popup](evidence/popup-en.png) · [popup and tab evidence](evidence/popup-tabs.json)

### CPU measurement

Windows 11, Intel Core i9-10900K desktop (10 physical cores, 20 logical processors, 31.92 GiB), Chromium 156.0.8078.4. The measured process included the offscreen document, YAMNet worker and colocated extension service worker. A clean YouTube tab played a 21.581 s dog-bark clip at normal speed, wrapping naturally 83 times. Pre-gain RMS peaked at 0.27179. All 121 observations had positive RMS and zero observed faults. The audio graph used a silent output sink. A longer course stopped with a YouTube player error and a live-radio player timed out before playing. Long-form content and performance on a midrange laptop remain [UNVERIFIED]. [Benchmark](evidence/youtube-cpu.json) · [Course attempt](evidence/youtube-cpu-vod-attempt.json)

### Latency and stop conditions

The A6 measurement subtracts direct playback from captured playback against a simultaneous uncaptured control. It includes tab capture and browser scheduling. Their individual contributions are unmeasured. Requesting a 1 ms AudioContext latency hint measured 72.58 ms. Requesting low-latency capture with audio processing disabled measured 68.00 ms. Both fell within the default trial range. The shipped build keeps the interactive AudioContext and original capture options. An earlier headless single-clock comparison gave 131.78 ms and lacked the direct control used above. The independent Windows browser-process audio recording returned zero samples above silence even in the control, so acoustic output latency and duplicate sound at the physical speaker are unverified. [Latency trials, methods and raw data](evidence/local-qa.md)

The bundled YAMNet worker classified real audio under the shipped MV3 policy and changed the gain on YouTube. No §11 stop condition was established in these runs.


