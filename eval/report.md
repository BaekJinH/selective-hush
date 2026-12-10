# Selective Hush 출시 검증

**현재 설치판 0.8.2.4 · 일반 출시 보류.** 실제 Chrome에서 등록한 총성·금속음만 선택한 다섯 소리 혼합 장면의 금속음은 9.49 dB, 총성은 3.44 dB 줄었다. 대사·기타·독립 폭음의 변화는 각각 0.013 dB 이내였다. 첫 20 ms에서 이상적인 음소거 출력까지의 파형 오차는 0.02 dB만 개선됐다. 소리가 겹친 첫 타격부터 선택 성분을 음소거하는 요구는 미달이다. [최종 A1–A11 전체표](components-rt/report.md) · [같은 시점에서 원본·처리본 전환](components-rt/listen/index.html) · [설치 ZIP](../artifacts/selective-hush-components-0.8.2.4.zip) · [Claude 인계서](../docs/CLAUDE-HANDOFF-components-082.md)

개발 단계에서 네 개 동시 등록 파형을 처리하는 블록 시간의 99백분위가 5.23 ms에서 1.89 ms로 낮아졌다. 동결 후 다른 파형과 다른 배치로 한 번 검증한 Windows 출력의 최장 무음은 네 개 등록에서 600 → 25 ms, 여덟 개 등록에서 115 → 0 ms였다. 독립 시험에서 여덟 개를 겹치면 실제 효과음 감쇠는 1.04–1.81 dB에 그쳤다. [개발 및 동결 후 비교](components-rt/continuity.md)

| 최종 설치판 게이트 | 판정 및 실측 |
|---|---|
| A1 · 엔진 | PASS. 타입 검사 및 전체 테스트 152/152. |
| A2 · 재현율 | 미검증. 현재 분리 모델의 클래스별 독립 모집단 재현율이 없다. |
| A3 · 배경 오감쇠 | 배경 시험 FAIL. 같은 모델에서 새 낭독·음악 30.75분에 1,716회, 10분당 558.05회. 연속 출력이 6 dB 이상 꺼진 횟수다. 독립 블라인드 가드 ON/OFF 실측은 없다. |
| A4 · 감쇠 시간 | 복합음 FAIL. 같은 모델에서 150 ms 안에 20% 이하인 결과는 총성 0/9, 포격 2/9, 금속음 0/9. 전체 클래스 중앙값 미검증. |
| A5 · 감쇠 종료 | 미검증. |
| A6 · 출력 지연 | PASS. 새 Chrome 프로필 세 개의 Windows 출력 81·82·71 ms, 중앙값 81 ms. |
| A7 · CPU | 보고용. 최종 ZIP의 [YouTube 연속 재생 1,800.22초](components-rt/youtube-cpu-0.8.2.4.json)에서 데스크톱 논리 코어 하나의 21.28%, 재생 중 새 언더런 0건. 노트북 미검증. |
| A8 · 플레이어·피드백 | 재생 PASS 4/4. YouTube·Naver TV·VOA·[Twitch 생방송](components-rt/hybrid/twitch-directory.json). 실제 배지·화면 표시 확인, 팝업 종류별 횟수 미구현. |
| A9 · 오류 시 원음 | PASS. 처리기 오류 후 15,360표본의 출력 오차 0. |
| A10 · 외부 요청 | PASS. CDP·NetLog 각각 0건, 별도 양성 대조는 각각 1건. |
| A11 · ZIP | PASS. 370,424바이트, 19개 항목, 평가 음원 0개, 오프라인 재빌드 바이트 일치. |

소스 동결 `3414dafbb3b271cb86710a69d547e62525291619`. 설치 ZIP SHA-256 `0769c1083387800b366a1485144a44a266dc850db23c1e5f86017bf2a9c893ac`. [실제 YouTube 30초 화면 녹화](components-rt/film/requested/chrome-30s-muted.mp4) · [YouTube 플레이어 출력 수치](components-rt/hybrid/youtube.json)

## Historical r5 release gate and earlier component builds

The [0.8.2.0 release-gate report](components-r3/report.md) covers two earlier frozen candidates, matched Chrome audio, same-recording removal and background errors. The [0.8.1.0 findings](components-r2/report.md) document the first candidate's cold-start and repeat-alignment failures. [Interactive comparison](components-r3/listen.html)

The independent [0.8.0.1 selectable-component report](component-preview/report.md) covers per-sound reduction/mute on mixed audio, including actual Chrome output, background and early-onset measurements and YouTube playback.

The [0.7.0.1 fast preview report](fast-preview/report.md) covers the newer peak reduction/mute and expanded sound selection, with separate Chrome latency and playback measurements.

The later gunshot-component previews have separate results for [0.6.0.3 full-band fragments, independent explosions and actual Chrome comparisons](selective-context/report.md), [0.6.0.2 layered gunfire](selective-layered/report.md), and [0.6.0.1](selective/report.md). The A1–A11 results below apply to the whole-tab r5 build. Its archived ZIP was rebuilt byte-identically during the 0.6.0.3 pass; the selective preview does not change or revalidate these historical detection rates.

**HOLD. Candidate C is an installable research preview.** On a new human-annotated conversation supplement, confirmed clean audio produced **1 false reduction in 4.306 minutes, or 2.322 per 10 minutes**, with the guard ON. The paired r4 count was 3. The required independent 48-minute multi-genre holdout has **zero scoring attempts**. Its reference is incomplete, so it cannot establish a release rate. [Preview ZIP](../artifacts/selective-hush-0.5.0.2-preview-c.zip) · [Claude handoff](../docs/CLAUDE-HANDOFF-r5.md) · [Historical r4 report](report-r4.md)

| Release evidence | Status | Measurement and population |
|---|---|---|
| A1 · portable engine | PASS | 19 golden vectors. All 86 repository tests and both TypeScript checks passed. Eight synthetic regression cases exercise the release preflight. [Test inventory](evidence/v5-preview-c/unit-tests.json) |
| A2 · recall | DEV PASS / HOLDOUT UNVERIFIED | New isolated dev, scream **19/20**, gunshot **16/17**, explosion **14/18**, chewing **18/20**. All four exceed 0.70. Same classifier decisions as r4 across all 149 clips. [Paired results](r5/preview-development.json) |
| A3 · false starts, guard ON | CONVERSATION DEV FAIL / HOLDOUT UNVERIFIED | New conversation supplement **2.322/10 min ON and OFF**. Guard OFF is diagnostic. The predeclared gate needs ≤2 with guard ON across three genres. [All starts, strata and denominators](r5/supplement.md) |
| A4 · transient latency, guard ON | DEV PASS / HOLDOUT UNVERIFIED | **150.0 ms** all-trial median on 74 isolated new transients. 68 reached the endpoint and 37 reached it within 150 ms. Same trials with r4 measured 183 ms. [Development comparisons](r5/preview-engine.md) |
| A5 · other classes and overrun | REPORT ONLY | New isolated dev median **726 ms**, with 66/75 reaching the target. On the same 149 inputs, mean overrun was **926.0 ms for r4** (135 observed offsets) and **934.4 ms for C** (134 observed), 0 right-censored in either build. [Coverage and class breakdown](evidence/v5-preview-c/config-and-overrun.json) |
| A6 · added playback latency | PASS | **79.130 ms** median on three fresh Chromium profiles, with zero configured pre-delay. The individual trials were [74.470 ms](evidence/v5-preview-c/local-latency-default-1.json), [79.130 ms](evidence/v5-preview-c/local-latency-default-2.json) and [103.478 ms](evidence/v5-preview-c/local-latency-default-3.json). Physical speaker delay is unverified. |
| A7 · CPU | REPORT ONLY | **15.87% of one core** on a desktop i9-10900K (0.794% of the 20-logical-CPU machine). Guard ON, 1,800.248 s of verified YouTube playback in 1,807.063 s of wall time. This measures the extension renderer including its colocated worker. The midrange laptop is unverified. [YouTube renderer trace](evidence/v5-preview-c/youtube-cpu.json) |
| A8 · actual capture and feedback | PASS | YouTube, Twitch, VOA and Naver TV **4/4**, each with advancing media and audible captured output. The 30.000 s YouTube film contains 9 observations with gunshot gain below 0.20, the Korean overlay, amber native toolbar badge, and an increased popup count. [Film](evidence/v5-preview-c/youtube-duck-30s.mp4) · [Still](evidence/v5-preview-c/youtube-duck.png) · [Four-site evidence](evidence/v5-preview-c/real-sites.json) |
| A9 · fault handling | PASS | After real worker termination, the safe command arrived at 995.5 ms and measured gain entered the 0.20 ±0.02 band at **1,074.3 ms**. Recovery, tap error and module failure were also exercised. [Fault trace](evidence/v5-preview-c/local-final.json) |
| A10 · extension network | PASS | **0** attributable external requests in CDP and **0** in Chromium NetLog during local capture, inference, failure and restart. [Network trace](evidence/v5-preview-c/local-final.json) |
| A11 · offline package | PASS | **23 entries**, bundled YAMNet, two WASM builds, Korean and English, **0 fixture audio files**. A clean offline rebuild from committed source reproduced every ZIP byte. [Package inventory](evidence/v5-preview-c/package.json) · [Rebuild](evidence/v5-preview-c/source-build.json) |
| Background success | CONVERSATION DEV PASS / BALANCED HOLDOUT UNVERIFIED | On **72 fresh conversation mixes**, C reached **37** strict endpoints, r4 reached **36**, and r3 reached **37**. Timely endpoints rose from 0 for both baselines to **8**. Archived mixed coverage also recovered from 33/80 for r4 to 39/80 for C. [New paired mixes](r5/supplement-mix.md) · [Archived paired development](r5/preview-development.json) |

## Fresh development evidence

The natural corpus has 36 anonymous 80-second clips from 12 works per partition, with 16 minutes in each of conversation, gameplay and vlogs. Genre alone cannot establish what was audible. The blind listener receives only PCM and an eight-class rubric. It reports time bounds for targets and uncertainty. A mention of a gunshot in dialogue is ordinary speech. The optional examples use the same sentence with and without a recorded gunshot. The sources and all attempted methods are recorded independently of product output. [Dev sources](../fixtures/r5-dev/scenes/SOURCES.md) · [Holdout sources](../fixtures/r5-holdout/scenes/SOURCES.md) · [Examples and credits](../fixtures/SOURCES.md#two-listening-guide-examples)

Three independent local listeners were tested on 32 anonymous controls before use. Correct class and overlapping time on the 24 known target clips were **0/24** for Qwen2.5-Omni, **9/24** for EfficientSED and **11/24** for BEATs. Correct all-clear answers on eight known blanks were 6, 8 and 8 respectively. All three scored 0/3 for both chewing and sirens. Their results failed the predeclared first-stage criterion. No scene absence was inferred from these models, and the second qualification bank stayed closed. [Blind feasibility and individual files](r5/listener-feasibility.md)

An independent waveform check identified a mine explosion in one of the anonymous game recordings. At 1.500 s in the four-second excerpt, 192 ms of game audio matches the published Red Eclipse effect (correlation 0.682). Neither reversed nor randomized controls matched anywhere in 48 minutes. This establishes the presence of an explosion at one time. It provides zero certified target-free minutes and cannot determine how many other events occurred. [Four-second original audio](r5/matched-game-explosion.wav) · [Method, source, license and controls](r5/asset-match.md)

### Human-labelled conversation supplement

This independent auxiliary corpus uses the published, human-refined FSD50K evaluation annotations as **r5 development evidence**. Its 45 fresh recordings include three with explicit target labels, namely infant crying and screaming, a yell, and a siren. Twenty-seven had ambiguous co-labels. Fifteen had conversational labels and no target or confounding co-labels under the registered conservative rule. Only those 15 contributed to the measured clean time. Source labels apply to the entire recording and cannot locate target boundaries in the three positives. The natural scenes in the 48-minute roster are a different corpus. [Human refinement method](https://arxiv.org/abs/2010.00475) · [Recording ledger](../fixtures/r5-supplement/SOURCES.md)

| Auxiliary cohort | r4 ON, guard / classifier | C ON, guard / classifier | C OFF | C ON per 10 clean minutes |
|---|---:|---:|---:|---:|
| One recording per eligible creator, 7 clean / 19 selected, 2.090 min | 1 / 1 | **0 / 0** | 0 | 0.000 |
| All eligible works, 15 clean / 45, 4.306 min | 1 / 2 | **0 / 1** | 1 | **2.322** |

The remaining false start on C was a scream classifier decision. The full-inventory r4 ON/OFF rates were 6.967 and 4.645 respectively. The cohorts overlap. The two rates should not be pooled. All configurations received the same 8,039 native windows. The source tables and C settings were committed before inference. [Source and settings lock](r5/precision-selection.md) · [Paired on/off events](r5/supplement-results.json)

### Isolated targets and background

The 149 isolated positives use attributed source tags and a deterministic placement/trim clock. A2 measures the presence of a qualifying classifier window. A4 measures elapsed time from the annotated onset to wet gain ≤0.20 by the event's end. Unreached events sort last in the median. In real tab capture, the first two new-dev gunshots reached the endpoint at **30.5 and 31.4 ms**. Two explosions took **1,170.4 and 42.0 ms**. The four-file browser probe and 74-file portable A4 use different clocks and denominators. [Browser measurements](evidence/v5-preview-c/dev-browser-r5-preview-c.json)

| Transient class | r5 dev clips | C endpoint reached | C ≤150 ms | C all-trial median |
|---|---:|---:|---:|---:|
| Scream | 20 | 18 | 4 | 407.5 ms |
| Gunshot | 17 | 16 | 11 | 35 ms |
| Explosion | 18 | 16 | 12 | 43.5 ms |
| Glass break | 19 | 18 | 10 | 129 ms |

For the new conversation background check, all 15 clean supplementary recordings entered a fixed placement procedure at +9 dB. Twelve were used. Foregrounds and beds were disjoint. Two foregrounds were longer than the longest usable bed. Counting those as misses gives **37/74** for C, **36/74** for r4 and **37/74** for r3. C gained six and lost six individual hits relative to r3. By foreground class, C reached 14/20 screams, 6/16 gunshots, 4/18 explosions and 13/18 breaking-glass sounds among feasible mixes. The new isolated A4 median and the mixed-scene time to reduce are quite different. C's mixed median was **2,490 ms** with unreached trials sorted last and **612 ms** among successes. The experiment used 3,951 native windows shared by all four engines. [Predeclared allocation](../fixtures/r5-supplement-mix/assignment.json) · [Measured timing, duty and individual misses](r5/supplement-mix.md)

Of the eight new conversation mixes that C reduced within 150 ms, four contained gunshots and four contained glass breaks. None contained screams or explosions. Including the two infeasible placements as misses leaves the median over all 74 intended trials unreached. [Per-class counts](r5/supplement-mix.md)

C uses a 5 ms transient attack, additional short-term acoustic evidence, and 500 ms of recent Speech/Music context during weak classifier admission. The 15,600-sample model window, 1,600-sample hop, and Med thresholds are identical to r4. On the archived +9 dB mixes, strict recovery required a new in-event command from unattenuated gain at onset. The 39 C successes exchanged eight individual hits relative to r3. On the 40 minutes previously designated as negatives, r4 had 2 guard and 3 classifier starts, while C had **4 guard and 1 classifier start**. At 2× input amplitude with hard clipping, C produced **24 starts in 40 min (6.0 per 10 min, 23 guard and 1 classifier)**, compared with 9 for r4. That stress replay held the classifier window stream fixed to isolate acoustic behavior. [Mechanism and tradeoffs](r5/preview-engine.md) · [Input-level and sample-rate checks](r5/previous-dev-transport.json)

## Fresh holdout and artifacts

The new holdout contains 157 isolated positives and a distinct 48-minute, 12-work natural scene roster. Source acquisition, decoding and integrity checks are complete. The release detector has had **0 holdout scoring passes**. The dev reference lacks independent coverage of all eight classes over the natural scenes. The metadata-only preflight stopped with `BLIND_REVIEW_REQUIRED: dev; holdout unconsumed` before reserving a receipt. No balanced mixed trials were rendered from unreviewed beds. The r2–r4 holdouts supplied only source/identity exclusions. Distinct works by two publishers occur on both sides of the new natural partition. [Dev audit](../fixtures/r5-dev/scenes/acquisition-audit.json) · [Holdout audit](../fixtures/r5-holdout/scenes/acquisition-audit.json) · [One-shot protocol](../tools/eval/r5-protocol.json)

The preflight returned exit code 1 on evaluator commit `a7b0fad701752f3a1ade570643924d489d422e73`. Receipt, journal, output and completion files were all absent after the check. [Exact command, error and file inventory](evidence/v5-preview-c/preflight.json)

The preview source commit is `5859a77919c92a124b0fc4b418c173a0f16c7d83`. The 7,387,452-byte ZIP has SHA-256 `a8e5aecf68eb0d8171dc9054488247c9aa60e11c6baef94d22cb425e1681b87a`. Its Chrome manifest displays **r5 preview (candidate C)**. The release settings have not been frozen. No Chrome Web Store publication or external handoff was performed. [Download ZIP](../artifacts/selective-hush-0.5.0.2-preview-c.zip) · [Machine-readable report](report.json)
