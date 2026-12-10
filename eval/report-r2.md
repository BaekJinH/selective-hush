# Selective Hush r2 release gate

**FAIL** · A4 missed the release criteria. Fresh-install guard default **ON**. Version 0.2.0.

Frozen source and calibration `d9b5bdbb90ccd45ae2cd94b9e5393d7a01c206a7`. The [receipt](release-test.receipt.json) records one held-out inference pass over 100 original WAVs and 14,150 windows. Both guard modes replayed those same scores. The [dev decision record](calibration-search.json) predates this pass. Baseline `aa02cd3` contains the original report and fixtures.

## Release criteria

All signal measurements use guard ON unless the table says OFF. A1 and package inspection also cover mode-independent behavior. A5, A7 and site compatibility are reported separately from the ship decision.

| Row | Result | Observed on test or in the release browser |
|---|---|---|
| A1 | PASS | 12/12 portable envelopes and 48/48 tests passed. [Suite](evidence/v2/unit-tests.json) |
| A2 | PASS | scream 10/10, gunshot 9/10, explosion 10/10, chewing 9/10. Minimum 7/10 in every class. |
| A3 | PASS | ON 2 / 11.642 min = **1.72/10 min**. OFF 1 / 11.642 min = **0.86/10 min**. Gate ≤2/10 min. |
| A4 | FAIL | 230.0 ms (all 40), 40/40 reached, 230.0 ms among reached. Four transient classes, limit 150 ms. |
| A5 | REPORT | 441.5 ms (all 40), 37/40 reached, 411.0 ms among reached. Four remaining classes. |
| A6 | PASS | 82.14 ms, median of three retained default runs, pre-delay zero, limit 100 ms. [Paired runs](evidence/v2/A6.md) |
| A7 | REPORT | 16.20% of one logical core / 0.810% of desktop across 1,800.511 seconds of verified YouTube playback. Midrange laptop [UNVERIFIED]. [Trace](evidence/v2/youtube-cpu.json) |
| A8 | PASS | 4/4 live players passed tab capture, media advancement and nonzero post-gain RMS. Historical Vimeo 401 preserved. |
| A9 | PASS | After actual worker termination, command to 0.20 at 952.9 ms, actual post-gain RMS within ±0.02 at **1,011.6 ms** against a limit of 1,500 ms. [Fault and recovery](evidence/v2/local-final.json) |
| A10 | PASS | 0 attributable external requests in Chromium NetLog and 0 in CDP during local capture, inference and restart. [Requests](evidence/v2/local-final.json) |
| A11 | PASS | 23 ZIP entries match the unpacked build, two WASM variants, bundled model and 0 fixture audio files. [Archive inventory](evidence/v2/package.json) |

A4 blocks release. Only 10/40 transient clips reached 0.20 within 150 ms. Test medians were scream 178.0 ms, gunshot 311.5 ms, explosion 408.0 ms, and glass break 133.5 ms. A guard-started episode was observed in 15/40 transient clips. The limiting guard condition on each late clip is [UNVERIFIED]. The four-class dev median was also above target at 211 ms. All four required classifier recalls passed.

## Dev calibration

80 positives from distinct FSD50K development files (10 each) and 24.000 minutes of negative audio. Twelve independent works supplied four minutes each of conversation, music, vlogs, lectures, game audio and spoken Korean. Sources were chosen by labels, provenance and fixed crop rules before model output. [Per-file credits](../fixtures/SOURCES.md) · [Dev manifest](../fixtures/dev/labels.csv)

| Class | Med boundary¹ | Dev recall | Dev classifier-only episodes / 24 min |
|---|---:|---:|---:|
| scream | `0.05` | 10/10 | 0 |
| gunshot | `0.26171875000000006` | 9/10 | 0 |
| explosion | `0.19921875000000003` | 8/10 | 0 |
| chewing | `0.14843750000000003` | 9/10 | 0 |
| dog_bark | `0.14843750000000003` | 10/10 | 0 |
| siren | `0.10937500000000001` | 10/10 | 0 |
| baby_cry | `0.05` | 10/10 | 0 |
| glass_break | `0.14843750000000003` | 9/10 | 0 |

¹ Inclusive binary64 cutoffs. A stored value one ULP above a quantized score rejects equality at that model score. The search maximized class recall subject to ≤0.5 false ducks/10 min for each rule. Low sensitivity adds 0.10 and High subtracts 0.10, clamped to 0.05–0.90. [Exact values](../packages/engine/src/calibration.json)

Of 64 guard candidates, the locked one uses **24 dB**, **0.55** HF share and **-18 dBFS**. Speech/Music needs another 6 dB. Dev A3 ON 2 / 24.000 min = **0.83/10 min**, OFF 0 / 24.000 min = **0.00/10 min**. Dev A4 211.0 ms (all 40), 35/40 reached, 196.0 ms among reached. Dev A5 666.0 ms (all 40), 39/40 reached, 554.0 ms among reached. [All dev results](dev-results.json)

At the starting 12 dB / 0.35 / −30 dBFS settings with the new class cutoffs, dev had 59 false ducks in 24 min (24.58/10 min) and an A4 median of 174.5 ms. Seven of 64 guard candidates met the dev A3 limit. The selected candidate reached the 150 ms endpoint on 11/40 dev clips while meeting the false-duck limit.

## Held-out test

80 original positive clips and 20 negative clips. With guard ON, audible drops started with rule:dog_bark 1, transient 1. With guard OFF, they started with rule:dog_bark 1. Historical guard ON produced 77/11.642 min (66.14/10 min). Both modes replayed the same frozen thresholds, label mapping, guard parameters, timing and single inference pass.

| Class | Test recall | ON false ducks/10 min¹ | Reached | Median leak, all / reached (ms) | Mean overrun (eligible/total) |
|---|---:|---:|---:|---:|---:|
| scream | 10/10 | 0.86 | 10/10 | 178.0 / 178.0 | 1,509.8 ms (10/10) |
| gunshot | 9/10 | 0.86 | 10/10 | 311.5 / 311.5 | 987.4 ms (10/10) |
| explosion | 10/10 | 0.86 | 10/10 | 408.0 / 408.0 | 1,049.6 ms (10/10) |
| chewing | 9/10 | 0.00 | 9/10 | 1,364.5 / 910.0 | 580.4 ms (9/10) |
| dog_bark | 10/10 | 0.86 | 10/10 | 224.5 / 224.5 | 1,457.2 ms (10/10) |
| siren | 9/10 | 0.00 | 9/10 | 443.0 / 379.0 | 1,034.9 ms (9/10) |
| baby_cry | 10/10 | 0.00 | 9/10 | 495.5 / 459.0 | 1,226.8 ms (9/10) |
| glass_break | 10/10 | 0.86 | 10/10 | 133.5 / 133.5 | 1,415.3 ms (10/10) |

¹ The per-class column enables a single rule with guard ON. Total A3 uses all eight and coalesces overlapping attenuation. Recall requires an overlapping window scoring above the frozen class boundary. Timely audible reduction additionally requires smoothed gain ≤0.20 during the labeled span (reduce to 15%). Unreached endpoints sort after all finite leaks. A4/A5 latency uses controlled source placement. Natural event boundaries inside FSD50K recordings are [UNVERIFIED].

Under the old class grouping, test A4 was 260.5 ms across three transient classes (v1 1,065 ms), and A5 was 364.0 ms across five (v1 826 ms). [Per-file raw results](release-test.json)

## Mean overrun and runtime

On identical dev positives, v1 250 ms hop **1,113.2 ms (80/80)** → hop-only 100 ms **1,152.4 ms (80/80)**. This exceeded 700 ms and triggered the nominal end correction. With new guard and class cutoffs fixed, no correction **1,268.6 ms (74/80)** → end at last positive window end −500 ms **1,142.6 ms (74/80)**. A nonconfirming result starts release at arrival. A 250 ms timeout bounds stalled positives. Attack and release remained 15/300 ms.

Held-out v1 **968.0 ms** (pooled over 80/80 historical clips) → r2 **1,165.9 ms (77/80)**, 0 right-censored. Already recovered counts as zero. Unattenuated clips and right-censored tails are excluded from the mean.

Native LiteRT median inference per 15,600-sample window was dev 4.82 ms, test 5.15 ms (v1 5.92 ms). The portable harness delivers after timed inference on 5 ms ticks. The browser transfers 50 ms packets and runs WASM. Browser A6 measures the playback-path clock difference independently. [Method](../tools/eval/README.md)

A6 paired defaults 84.492, 82.144, 80.784 ms. Candidates measured 91.276, 70.071, 84.897 ms. Candidate must beat its paired default and be ≤68.01 ms in all three. Selected **default**. Acoustic speaker latency [UNVERIFIED]. Desktop A7 v1 8.57% → 16.20% of one core on Intel(R) Core(TM) i9-10900K CPU @ 3.70GHz (20 logical processors).

A7 traced the offscreen document and classifier worker to their isolated renderer. It used 292.75 CPU seconds over 1,807.047 wall seconds while the real YouTube player looped a short public clip, unmuted, at normal speed. The measurement branch used a silent output sink.

A6's four shipped capture-path scripts (offscreen, service worker, tap, detector worker) are byte-identical to the paired trials. The final popup adds a display-only check for rules set to 100%. A9/A10 and the live site/CPU tests ran on the packaged version. Installed [Chrome](evidence/v2/chrome-smoke.json) and [Edge](evidence/v2/edge-smoke.json) both reported an active captured tab.

## Browser feedback and live playback

In a real captured tab, holding the comparison button raised the measured gain to 1.0000. Releasing it restored 0.1500. The indicator was inert with pointer events disabled. Turning the indicator off preserved session accounting. [Popup and per-tab tests](evidence/v2/popup-tabs.json) · [Korean popup](evidence/v2/popup-ko.png) · [English popup](evidence/v2/popup-en.png)

| Player | Media time before → after | Peak post-gain RMS | Evidence |
|---|---:|---:|---|
| youtube | 5.03 → 36.78 s | 0.09877 | [Playback and URL](evidence/v2/youtube-playback.json) |
| twitch | 2.26 → 11.24 s | 0.35085 | [Playback and URL](evidence/v2/twitch-playback.json) |
| news | 1.55 → 9.22 s | 0.07204 | [Playback and URL](evidence/v2/news-playback.json) |
| naver | 1.16 → 9.52 s | 0.24797 | [Playback and URL](evidence/v2/naver-playback.json) |

In the 30.000 s recording, the real YouTube page showed **총성 · 15%**, the pinned native Chromium action painted its amber ▼ badge, and the live Korean popup's gunshot count went **0 → 2**. Eight samples captured all three alongside a confirmed gunshot and gain <0.20. The toolbar is a crop of the isolated browser window. The actual popup is composited beside the synchronized page so both are visible. Audio is the production gain node's output. The H.264/AAC recording used capture-only software compositing. Media SHA-256 `82d6f0ac0064e4d8d1462eabeb4077b4b220d8dd159fd98d5791aa77086d76c4`.

The Naver TV clip redirected to the Naver mobile player with serviceType=NTV. The same video element advanced and the captured tab produced measurable output. The archived Vimeo human-verification failure remains available.

[30 s YouTube gunshot recording with post-gain audio](evidence/v2/youtube-duck-30s.mp4) · [Gunshot frame](evidence/v2/youtube-duck.png) · [Historical Vimeo HTTP 401](evidence/vimeo-playback.json)

The archive `dist/selective-hush.zip` contains 7,381,622 bytes, SHA-256 `d1dfb455ad2b9cb3f446d57cdc2fc38b22db5dfcb9a230a85ce29607656a0fff`. An independent Git archive of the freeze reproduced identical ZIP bytes with an offline frozen-lockfile build. [Rebuild evidence](evidence/v2/source-build.json) · [Design and gate](../docs/DESIGN.md)
