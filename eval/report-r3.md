# Selective Hush r3 release gate · 2026-11-06

**FAIL — A3 with guard ON.** The frozen build reduced median transient leak from 277 to **143 ms** on the same 80 new recordings. Gunshots reached target in a median **40.5 ms** and explosions in **46 ms**. All four required classifier recalls passed. The 24 minutes of new negatives produced **5 false ducks, or 2.0833/10 min**, above the limit of 2. The pinned r2 engine produced the same five episodes. Guard OFF passed its diagnostic comparison. The requested guard-ON gate blocks release.

[Versioned ZIP](../artifacts/selective-hush-0.3.0.zip) · [Claude handoff](../docs/CLAUDE-HANDOFF-r3.md) · [Machine-readable gate](report-r3.json) · [Single-pass receipt](r3/holdout.receipt.json) · [Previous r2 report](report-r2.md)

## Release gate

All audio timing uses guard ON, a 15% target, a 20% endpoint and zero pre-delay. A missed endpoint ranks last in the all-event median. A2 measures overlapping classifier hits independently of guard action. A3 enables all eight rules. Positive timing enables only the labeled rule.

| Row | Result | Measured value and criterion |
|---|---|---|
| A1 | PASS | 14/14 portable gain vectors and 58/58 tests. Separate engine typecheck passed using the ES-only TypeScript configuration. [Suite](evidence/v3/unit-tests.json) |
| A2 | PASS | Scream **20/20**, gunshot **17/20**, explosion **18/20**, chewing **16/20**. Lowest 0.80 vs minimum 0.70 each. Zero paired classifier decisions changed across 159 positives. |
| A3 | **FAIL** | ON **5/24 min = 2.0833/10 min** vs maximum 2. OFF **3/24 min = 1.25/10 min**. At this exposure at most four episodes pass. |
| A4 | PASS | Four-class median **143 ms** vs maximum 150 ms. 76/80 reached the endpoint during the event, 41/80 within 150 ms. Reached-only median 123 ms. |
| A5 | REPORT | Other four classes **806 ms** (all 79). 66/79 reached, median 628.5 ms among reached. Pooled mean overrun **1,045.6 ms** across 142/159 observed offsets. |
| A6 | PASS | Browser-added playback latency **72.116 ms** vs maximum 100 ms. Three fresh profiles yielded 82.781, 68.158 and 72.116 ms. The physical loopback returned zero target-marker pairs. Physical speaker delay [UNVERIFIED]. [Trials](evidence/v3/A6.md) |
| A7 | REPORT | **12.68% of one logical core**, 0.634% of the 20-thread desktop (i9-10900K). 1,800.252 s of verified YouTube playback, 229.156 renderer CPU s over 1,807.422 wall s. Midrange laptop [UNVERIFIED]. [30-minute trace](evidence/v3/youtube-cpu.json) |
| A8 | PASS | **4/4** with advancing playback and nonzero post-gain audio. Installed Chrome 156.0.8078.81 and Edge 156.0.4314.58 also captured an active tab. [Chrome](evidence/v3/chrome-smoke.json) · [Edge](evidence/v3/edge-smoke.json) |
| A9 | PASS | After terminating the real classifier worker, the command targeted 0.20 at **977.0 ms**. Post-gain RMS entered the ±0.02 band at **1,056.7 ms**, within 1,500 ms. The same run checked recovery, tap/module failure and teardown. [Fault probe](evidence/v3/local-final.json) |
| A10 | PASS | **0** attributable external requests in Chromium NetLog and **0** in CDP during local capture, bundled inference, fault and restart. [Network evidence](evidence/v3/local-final.json) |
| A11 | PASS | **23** ZIP entries, one bundled YAMNet model, two local WASM variants, Korean and English locales, **0** fixture audio files. An offline build from the frozen Git tree returned identical bytes. [Inventory](evidence/v3/package.json) · [Clean rebuild](evidence/v3/source-build.json) |

## Development measurements and freeze

The first diagnosis used only the 80 established dev positives and 24 minutes of dev negatives. With r2, the 15 ms attack took 45 ms on the evaluator clock to move from 1.00 to 0.20. That left 105 ms for the onset command. All ten explosions and six of ten gunshots lacked enough energy above 2 kHz in that interval. Only three gunshots met all onset conditions together. The Speech/Music veto blocked zero otherwise qualifying early frames in these 20 clips. The classifier often delivered its first hit after the timing budget had expired. The per-file trace separates acoustic evidence, classifier window end, delivery, gain command and endpoint. [Root-cause trace](r3/dev-diagnosis.md)

The new impact branch targets enabled gunshot/explosion rules. Its causal 30–250 Hz band must reach −14 dBFS and rise 12 dB above the strongest 30–120 ms earlier frame (18 dB with Speech/Music on top). Transient reductions use a 7 ms attack. The existing bright-onset branch, model, class map and exact Med values were retained. Worker packets now end on classifier window boundaries. With 10 ms tap delivery, the first complete 975 ms window is available to send at 980 ms instead of 1,000 ms. The 100 ms hop, PCM samples and window timestamps are identical. [Engine contract](../packages/engine/README.md) · [Transport tests](../packages/detector-yamnet/test/worker-packets.test.ts)

| Dev configuration | Gunshot | Explosion | Four-class A4 | Within 150 ms | A3 ON / 10 min |
|---|---:|---:|---:|---:|---:|
| Pinned r2 | 260 ms | 307 ms | 211 ms | 11/40 | 0.83 |
| 7 ms attack alone | 235 ms | 282 ms | 186 ms | 15/40 | 0.83 |
| Frozen r3 | **37.5 ms** | **34 ms** | **111 ms** | **24/40** | **1.25** |

Dev A2 remained 10/10, 9/10, 8/10 and 9/10 in gate order. Final dev A3 OFF was 0/24 min. With guard ON, the share of negative playback attenuated rose from 0.270% to 0.459%. Mean dev overrun changed from 1,142.6 ms (74/80 observed) to 1,122.5 ms (76/80).

On 40 additional dev stress placements over active real backgrounds, r2 and r3 medians were **945 and 706.5 ms**. Only **7/40** r3 placements reached target within 150 ms. The nominal 9 dB foreground reference applies to the onset placement. Realistic background performance remains a limitation. The dev record includes the 36-pair guard grid and the bounded follow-up screens. [Dev evidence](r3/dev-evidence.md) · [Mix recipe and sources](r3/dev-search.json)

A separate Chromium probe played the first two dev recordings of each requested class and measured actual dry/post-gain audio in matched 10 ms blocks. Gunshot endpoints changed from **177.9 → 49.4 ms** and **61.9 → 41.4 ms**. The first explosion went from unreached to **43.7 ms**, the second from **2,076.5 → 1,967.3 ms**. These four browser checks use different clocks and sample-rate paths from the portable replay. [r2 browser measurements](evidence/v3/dev-browser-r2.json) · [r3 browser measurements](evidence/v3/dev-browser-r3.json)

## Independent holdout

The source, both guard branches, thresholds, model, evaluator, dev decision, full holdout manifest and all 183 WAVs were committed at **cdb6c7483f36cd7b6885fbc40b0e9abdbfe0cb7e** before scoring. The source-only selection supplied **159 positives from 146 distinct recordists**, plus **24 minutes from 12 new works** spanning conversation, music, vlogs, lectures, gameplay and Korean speech. The audit excludes prior recording IDs, recordists, underlying negative works and WAV hashes. Positives retain natural dynamics and use a controlled lead-in. Labels mark placement of the source clip. Generic negative excerpts retain incidental sounds and lack frame-wise human annotation. [Selection policy](../fixtures/r3-holdout/policy.md) · [Audit](../fixtures/r3-holdout/audit.json) · [Licenses](../fixtures/SOURCES.md)

The evaluator acquired its receipt before opening holdout PCM for scoring. It ran native single-thread YAMNet **once over 29,578 windows**, median **4.364 ms** per window. r3 and pinned r2 consumed the same scores and delivery times, with each engine computing its own onset features from the same PCM. The r2 test recordings and their window scores were excluded from tuning. The table below uses only the new holdout. [Full results](r3/holdout-results.json)

| New holdout class | A2 hit / total | Paired r2 median | r3 median | r3 reached | r3 within 150 ms |
|---|---:|---:|---:|---:|---:|
| Scream | 20/20 | 384.5 ms | 359.5 ms | 19/20 | 3/20 |
| Gunshot | 17/20 | 207 ms | **40.5 ms** | 19/20 | 14/20 |
| Explosion | 18/20 | 252.5 ms | **46 ms** | 19/20 | 15/20 |
| Glass break | 18/20 | 193.5 ms | 168.5 ms | 19/20 | 9/20 |
| Chewing | 16/20 | 1,450 ms | 1,450 ms | 16/20 | 0/20 |
| Dog bark | 19/20 | 258.5 ms | 258.5 ms | 19/20 | 1/20 |
| Siren | 17/20 | 869 ms | 869 ms | 17/20 | 0/20 |
| Baby cry | 14/19 | 644 ms | 644 ms | 14/19 | 1/19 |

The four-class A4 improvement was **134 ms** on this common sample. Timely events rose from **20/80 to 41/80**. Scream and glass break still exceeded 150 ms at their individual medians. Mean overrun changed from **1,057.8 to 1,045.6 ms** (139 and 142 observed of 159, respectively, zero right-censored). Each mean uses events with measurable attenuation around the labeled offset.

### Why A3 blocked release

| Mode | False ducks / 24 min | Per 10 min | Negative time attenuated | Longest continuous duck |
|---|---:|---:|---:|---:|
| Guard ON, r2 and r3 | 5 | **2.0833** | 7.475 s (0.519%) | 2.305 s |
| Guard OFF, r2 and r3 | 3 | **1.2500** | 3.225 s (0.224%) | 1.345 s |

Two episodes on one conversation excerpt started with the transient guard. Classifier rules started the other three: explosion on one radio and one vlog excerpt, and baby cry on one lecture excerpt. All negative files had identical paired episode counts and attenuation durations. A3 missed by one episode at 24 minutes. The new impact branch added zero observed episodes over the paired r2 counts. The release rule requires guard ON. This holdout is consumed. Future revisions require independent dev evidence and a fresh holdout.

## Browser and ZIP evidence

The YouTube recording captures the real player, pinned native toolbar and live Korean popup side by side, plus post-gain audio. At **26.141 s** the overlay reads **총성 · 15%**, the badge is amber and the gain is **0.150**. The gunshot counter advanced from **1 to 3**. The clip contains 30.000 s of H.264 video and 29.992 s of AAC. In a separate popup check, hold-to-compare reached gain 0.9997 and release restored 0.1505. [30 s recording](evidence/v3/youtube-duck-30s.mp4) · [Screenshot](evidence/v3/youtube-duck.png) · [Media validation](evidence/v3/recording.json) · [Popup check](evidence/v3/popup-tabs.json)

Live-player advancement and peak post-gain RMS were 40.417 s / 0.05519 on YouTube, 6.775 s / 0.01902 on Twitch, 8.529 s / 0.12661 on VOA, and 8.766 s / 0.24240 on Naver TV. The historical Vimeo attempt received HTTP 401. [YouTube](evidence/v3/youtube-playback.json) · [Twitch](evidence/v3/twitch-playback.json) · [VOA](evidence/v3/news-playback.json) · [Naver TV](evidence/v3/naver-playback.json) · [Vimeo attempt](evidence/vimeo-playback.json)

Version **0.3.0**, **7,384,434 bytes**. ZIP SHA-256 **915703f88520e8cac1347cde30777e43dc10b2cbab968919270ac3a73e8b3bef**. The archive in this repository contains the same bytes used in browser QA. The report generator reads saved evidence and verifies hashes without running inference. After building the frozen sources, run `python tools/qa/r3_summary.py` to inspect it. The r3 evidence commit is `c3b288156f81e3fca91d8dbd734eced6dc8fc0d8`. The [receipt](r3/holdout.receipt.json) pins the raw result SHA-256 `8ea1b53f780aee6fdc920b69fa50470e25637660bd8fed7c827382639dc1ee2b`.
