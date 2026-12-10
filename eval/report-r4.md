# Selective Hush r4 release gate · 2026-11-06

**FAIL. Guard-ON A3 is the only blocking row.** On the new 40-minute holdout, r4 reduced false ducks from 56 to **40**, or **10.00 per 10 minutes** against a limit of 2.00. The guard initiated **16** episodes and classifier rules initiated **24**. Even with the guard OFF the rate was 6.00. The same build had measured 1.25/10 min on the new development set. The selected reduction in false ducks did not generalize enough to ship.

The four required A2 recalls were 90%, 90%, 75% and 75%, identical to pinned r3 on these recordings. Pooled transient A4 was **138 ms**, below the 150 ms limit. One fewer explosion reached the target gain during its labeled event. The guard remains ON in the evaluation ZIP.

[Versioned ZIP](../artifacts/selective-hush-0.4.0.zip) · [Claude handoff](../docs/CLAUDE-HANDOFF-r4.md) · [Machine-readable report](report.json) · [Single-pass receipt](r4/holdout.receipt.json) · [Archived r3 report](report-r3.md)

## Release rows

A2 measures detections from overlapping classifier windows. A4 measures when audible gain reaches 0.20 with a 0.15 gain target and zero pre-delay. Missed in-event endpoints rank last in medians. The positive replay enables the labeled rule. Negative replay enables all eight rules. Guard ON is required for the release decision.

| Row | Result | Frozen r4 measurement |
|---|---|---|
| A1 | PASS | 16/16 portable golden vectors, 64/64 tests and ES-only engine typecheck. [Suite](evidence/v4/unit-tests.json) |
| A2 | PASS | Scream 18/20, gunshot 18/20, explosion 15/20, chewing 15/20. Each ≥0.70. Zero classifier decision changes across all 156 positives in the paired comparison. |
| A3 | **FAIL** | ON **40/40.0 min = 10.00/10 min**. OFF **24/40.0 min = 6.00/10 min**. At this exposure the gate permits at most 8 episodes. |
| A4 | PASS | All 80 transient recordings, median **138 ms**. 73/80 reached, 43/80 within 150 ms. Reached-only median 99 ms. |
| A5 | REPORT | Other classes 962.5 ms across all 76. 64/76 reached, median 860.5 ms among reached. Mean overrun across all observed offsets 1,014.4 ms (137/156). |
| A6 | PASS | Three fresh guard-ON browser profiles **83.143, 72.299 and 65.595 ms**, median 72.299 ms versus 100 ms limit. Physical speaker latency [UNVERIFIED]. [Trials](evidence/v4/A6.md) |
| A7 | REPORT | Desktop i9-10900K **12.53% of one logical core**, 0.626% of the 20-thread machine. 1,800.248 s verified YouTube playback, 226.5 renderer CPU s in 1,807.735 wall s. Midrange laptop [UNVERIFIED]. [Trace](evidence/v4/youtube-cpu.json) |
| A8 | PASS | YouTube, Twitch live, VOA and Naver TV **4/4**. Each player advanced with nonzero post-gain audio. Installed Chrome and Edge also captured a tab. [Chrome](evidence/v4/chrome-smoke.json) · [Edge](evidence/v4/edge-smoke.json) |
| A9 | PASS | After real classifier termination, safe-level command at **492.8 ms**, post-gain RMS in the 0.20 ±0.02 band at **572.5 ms**, within 1,500 ms. Recovery, tap/module failure and teardown checked. [Fault probe](evidence/v4/local-final.json) |
| A10 | PASS | 0 attributable external requests in Chromium NetLog and 0 in CDP during local capture, inference, fault and restart. [Network evidence](evidence/v4/local-final.json) |
| A11 | PASS | **23** ZIP entries including YAMNet, two bundled WASM variants and both locales. **0** fixture audio files. Clean offline build from the frozen production tree was byte-identical. [ZIP inventory](evidence/v4/package.json) · [Source rebuild](evidence/v4/source-build.json) |

## New dev · why the r3 guard and classifier ducked

The dev corpus had 160 positives (20 per class) and 24 negative excerpts of 100 s each. Twelve independent works supplied 40 minutes in six genres. First, replay the pinned r3 engine on all of it. For every negative crossing below 0.95 the trace identifies the first gain command, acoustic frame, top family and preceding/following classifier scores. Replaying with the guard OFF isolates classifier-only episodes. [Per-episode diagnosis](r4/dev-diagnosis.json) · [Source audit](../fixtures/r4-dev/audit.json)

| New dev initiator | r3 | r4 |
|---|---:|---:|
| Low-frequency guard | 23 | 1 |
| High-frequency guard | 1 | 1 |
| Classifier · scream / baby cry / dog bark / glass break | 3 / 2 / 1 / 1 | 1 / 1 / 0 / 1 |
| **ON total, rate per 10 min** | **31, 7.75** | **5, 1.25** |
| **OFF total, rate per 10 min** | **7, 1.75** | **3, 0.75** |

Sixteen low-band triggers came from two excerpts of one lecture. At 4.080 s in one excerpt, the low band reached −11.53 dBFS with a 23.62 dB rise and speech was the latest top family. The resulting gain crossed 0.95 at 4.085 s and recovered at 6.030 s. In contrast, one conversation excerpt sent a scream score of 0.0586 against Med 0.05. Its classifier command arrived at 57.385 s and physical gain crossed at 57.390 s. These are distinct intervention points.

**Guard change.** Check the 30–250 Hz impact level (≥−18 dBFS, rise ≥15 dB) together with either a broadband rise ≥27 dB or a >2 kHz level rise ≥18 dB in the same frame. Each band uses its own preceding maximum aged 30–120 ms with a −60 dBFS floor. In Speech/Music context add 6 dB to all rise requirements. This recognizes an abrupt multiband event while suppressing many voiced and rhythmic low-band onsets.

**Classifier change.** When Speech/Music is on top, wait for five consecutive above-threshold windows of the same class, or admit a score reaching Med +0.20 immediately (clamped at 1; other sensitivity tiers use the chosen threshold). Other contexts still admit the first hit. A >150 ms gap breaks the streak. The YAMNet model, sample stream, class thresholds, scheduler and pre-delay stayed fixed. Two, three and five confirmation windows yielded 8, 6 and 5 dev episodes; shortening the streak restored zero mixed-background endpoints. [Portable contract](../packages/engine/README.md) · [Ablations and rejected candidate](r4/dev-evidence.md)

On clean dev, A4 moved from **143.5 to 96.5 ms**, gunshot from 62.5 to 39 ms and explosion from 130.5 to 76 ms. Classifier A2 hits remained 20/20, 20/20, 17/20 and 18/20 in gate order. All previously reached endpoints were retained and one explosion was gained. Negative attenuation time fell from 57.810 to 9.695 s. On siren recordings the median delay increased from 848 to 1,319.5 ms. [Dev result and fingerprint](r4/dev-results.json)

**Active backgrounds.** Eighty additional dev placements were mixed over real dev backgrounds with a nominal +9 dB onset reference. Event-time gain at or below 0.20 fell from **17.40% to 15.70%**. Reached endpoints fell from **40/80 to 34/80**, timely endpoints from **3 to 2**. The all-event median was unbounded for both builds. Matched replays attributed four lost endpoints to classifier confirmation and two to the guard. One clip in each version already sat at target at onset. These are development stress observations. [Per-clip mixtures](r4/dev-stress.json) · [Mechanism comparison](r4/dev-stress-mechanism.json)

**Actual captured dev audio.** The first negative excerpt with a classifier start and the first with a guard start were replayed in isolated Chromium profiles with paired dry and post-gain taps. On the music excerpt, r3 produced four guard reductions and r4 produced zero. On the talk excerpt, **both builds produced one actual scream-rule reduction**, although r4's portable replay counted zero there. The browser uses a native-rate tap, render scheduling and WASM classifier; the precise cause of this discrepancy is unverified. Four fixed positive recordings had actual endpoint times of 382.0→42.4 ms and 69.6→60.0 ms for gunshots, and 420.5→393.0 ms and **132.5→1,193.7 ms** for explosions. These checks expose per-recording behavior that a pooled median can hide. [r3 negative audio](evidence/v4/dev-neg-browser-r3.json) · [r4 negative audio](evidence/v4/dev-neg-browser-r4.json) · [r3 positives](evidence/v4/dev-browser-r3.json) · [r4 positives](evidence/v4/dev-browser-r4.json)

## Independent holdout · one inference pass

The corpus and decision protocol were locked at `739600d043f28f07f4046467735af3ac55556c9e`. Production, dev evidence, protocol and evaluator were frozen at `7e96de848b4506f4a72f8d23419e2a6319bc92a7`. The exclusive receipt preceded inference over **180 WAVs and 38,195 windows**. Median native inference time was **5.729 ms**, mean 6.351 ms. Pinned r3 and r4 replays shared each score and arrival time while computing their own acoustic features. None of the r2/r3 holdout recordings or per-recording scores supplied tuning evidence. No production change or second holdout inference followed this run. [One-pass results](r4/holdout-results.json) · [Receipt](r4/holdout.receipt.json)

The new holdout contains **156 positives** and **40 minutes from 12 different negative works**, two per genre. Previous IDs and hashes, FSD recordist identities and cross-partition source hashes were used for exclusion. Baby cry recordings came from distinct Donate-a-cry app installations in each split. Human identity behind an installation remains unverified. Negative labels describe each work's intended content. Individual incidental sounds lack independent listener annotations. Every episode counts under the frozen protocol. [Holdout audit](../fixtures/r4-holdout/audit.json) · [Selection policy](../fixtures/r4-holdout/policy.md) · [Per-file credits](../fixtures/SOURCES.md)

| Holdout class | A2 hits | Paired r3 → r4 median | Reached, r3 → r4 | r4 within 150 ms |
|---|---:|---:|---:|---:|
| Scream | 18/20 | 217.5 → 217.5 ms | 19 → 19 | 7/20 |
| Gunshot | 18/20 | 120.5 → 120.5 ms | 19 → 19 | 11/20 |
| Explosion | 15/20 | 116 → 53.5 ms | 17 → 16 | 11/20 |
| Glass break | 18/20 | 86 → 86 ms | 19 → 19 | 14/20 |
| Chewing | 15/20 | 1,935 → 1,935 ms | 15 → 15 | 0/20 |
| Dog bark | 20/20 | 412.5 → 412.5 ms | 19 → 19 | 2/20 |
| Siren | 10/16 | 2,572 → 2,572 ms | 10 → 10 | 0/16 |
| Baby cry | 20/20 | 908 → 908 ms | 20 → 20 | 0/20 |

The four transient classes pooled to **143 → 138 ms**. Timely clips rose from 42 to 43 of 80. Mean overrun changed from 1,011.1 to 1,014.4 ms, with 138 and 137 observed offsets of 156 respectively. The machine-readable data retain unreached event endpoints.

| New holdout negatives | Paired r3 ON | r4 guard starts | r4 rule starts | r4 ON total |
|---|---:|---:|---:|---:|
| Conversation | 23 | 14 | 0 | 14 |
| Music | 1 | 0 | 0 | 0 |
| Vlog | 12 | 0 | 7 | 7 |
| Lecture | 0 | 0 | 0 | 0 |
| Gameplay | 17 | 0 | 17 | 17 |
| Korean speech | 3 | 2 | 0 | 2 |
| **All 40 min** | **56** | **16** | **24** | **40** |

The **16 guard starts** accounted for 40% of the observed episodes. The **24 classifier starts** included chewing 11, scream 4, glass break 3, explosion 2, and one each for siren, baby cry, dog bark and gunshot. The 17 gameplay episodes came from the two fixed excerpts of one game recording. Two conversation works and one Korean speech excerpt supplied all guard starts. The dev improvements were concentrated in a lecture and music, while the largest holdout errors came from conversation and gameplay. The per-event acoustic cause and presence of an incidental target sound remain unverified.

With the guard ON, attenuation duration decreased from **103.860 s (4.328%) to 59.840 s (2.493%)**. The longest continuous interval fell from 3.825 to 2.045 s. OFF, r3 and r4 counted **27 and 24** episodes (6.75 and 6.00/10 min), with 35.385 and 28.650 s attenuated. Switching off the guard still misses the limit. The holdout is consumed.

## Build and browser evidence

[Installable ZIP](../artifacts/selective-hush-0.4.0.zip) · **7,385,238 bytes**, SHA-256 `7a6feebc9edf4fe3d0da3447f80b69fa7834dacd0ef6f29ec4a4439fd36ba88d`. Raw holdout-output SHA-256 `7c78cfd8748b321ec79989465cf968f3c06dde80cd94949ba008ff9cbc6cde5c`. Running `python tools/qa/r4_summary.py` rechecks saved hashes and the full gate without opening audio for inference. Use `git log -1 --format=%H -- eval/report.md` for the evidence commit.

The YouTube capture shows the actual player, native amber badge, live Korean popup, and confirmed gunshot counter 1→3. At 6.485 s the gain was 0.150 with the visible “총성 · 15%” overlay. The native toolbar and popup are placed side by side. One final 20 fps frame was held to make the video exactly **30.000 s**. Its **29.992 s AAC** matches the original captured stream. Separate popup QA measured gain 0.9999 while held and 0.1503 after release. [Recording](evidence/v4/youtube-duck-30s.mp4) · [Still](evidence/v4/youtube-duck.png) · [Mux verification](evidence/v4/recording-mux.md) · [Timestamped evidence](evidence/v4/recording.json) · [Popup check](evidence/v4/popup-tabs.json)

Playback advanced on YouTube **34.424 s** (peak output RMS 0.02534), Twitch **9.183 s** (0.06396), VOA **8.437 s** (0.06312) and Naver TV **10.144 s** (0.02485). Chrome 156.0.8078.81 and Edge 156.0.4314.58 captured using version 0.4.0. One parallel Chrome startup recorded a recovered fault; a fresh isolated Chrome repeat captured normally. The historical Vimeo HTTP 401 attempt remains available. [YouTube](evidence/v4/youtube-playback.json) · [Twitch](evidence/v4/twitch-playback.json) · [VOA](evidence/v4/news-playback.json) · [Naver](evidence/v4/naver-playback.json) · [First Chrome attempt](evidence/v4/chrome-smoke-parallel-attempt.json) · [Vimeo](evidence/vimeo-playback.json)
