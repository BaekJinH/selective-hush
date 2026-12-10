# Selective Hush 0.8.2.4 · Claude 인계

**2026-11-18 KST · 일반 출시 보류.** 최종 설치판은 0.8.2.4, 소스는 `3414dafbb3b271cb86710a69d547e62525291619`, ZIP SHA-256은 `0769c1083387800b366a1485144a44a266dc850db23c1e5f86017bf2a9c893ac`이다. 370,424바이트, 19개 항목, 평가 음원 0개이며 독립 오프라인 재빌드와 바이트 단위로 일치했다. 타입 검사와 테스트 152/152개를 통과했다. 이 PC의 저장소 경로는 `<local>\ai-sound`다. [설치 ZIP](../artifacts/selective-hush-components-0.8.2.4.zip) · [재빌드](../eval/components-rt/hybrid/source-build.json) · [테스트](../eval/components-rt/hybrid/tests.json) · [최종 A1–A11 및 A6/A7/A8](../eval/components-rt/report.md)

사용자가 원하는 출력은 대사·음악과 독립 효과음이 계속 원래대로 들리고 선택한 성분만 바뀌는 `배경 + 설정 음량 × 목표음`이다. 지연과 끊김을 줄이는 것, 첫 소리부터 목표음을 줄이는 것, 배경을 보존하는 것을 각각 측정한다. 15%는 추정된 성분에 적용하는 설정이다. 실제 출력의 목표음이 몇 % 남는지는 녹음별로 다르다.

최종 ZIP의 Windows 출력 추가 지연은 세 프로필에서 81·82·71 ms였다. i9-10900K에서 YouTube 영상 1,800.22초를 재생하는 동안 확장 렌더러는 CPU 384.50초를 사용했다. 논리 코어 하나의 21.28%이고 시험 중 추가 언더런은 0건이다. 사용자 지정 영상의 30초 녹화에는 실제 화면 표시와 황색 배지가 있다. 현행 팝업에는 클래스별 카운터와 마지막 다섯 건이 없다. 오류 주입 시 원음 표본 15,360개 모두 일치했고 패키지 워커를 포함한 외부 요청은 0건이었다. [지연](../eval/components-rt/hybrid/latency.json) · [30분 CPU](../eval/components-rt/youtube-cpu-0.8.2.4.json) · [녹화](../eval/components-rt/film/film.md) · [원음 복귀](../eval/components-rt/hybrid/fault-only/health.json) · [로컬 워커와 네트워크](../eval/components-rt/hybrid/health.json)

## 최종판을 듣고 확인하기

대사·기타·총성·금속음·독립 불꽃놀이 녹음 다섯 개를 섞었다. 아래 청취 페이지에서 같은 시간 위치로 설정을 전환할 수 있다. WAV로 들으면 **0초 원본 → 4.65초 기본 세 효과음 15% → 9.30초 등록한 총성만 0% → 13.95초 등록한 총성·금속음 0%** 순서다. 각 구간의 첫 총성은 0.55초에 시작한다. Chrome 157.0.8103.79에서 동결한 ZIP 하나로 열 조건을 측정했다. 모두 첫 재생에서 입력 정렬 기준을 통과했고 페이지 오류는 0건이었다. [같은 시점에서 전환](../eval/components-rt/listen/index.html) · [17.95초 비교 WAV](../eval/components-rt/listen/comparison.wav) · [작품별 원본·저자·라이선스](../eval/components-rt/listen/SOURCES.md)

| 혼합 장면 설정 | 총성 | 금속음 | 대사 | 기타 | 독립 폭음 | 첫 20 ms 파형 오차 중앙값 |
|---|---:|---:|---:|---:|---:|---:|
| 기본 세 효과음 15% | −1.97 dB | −1.34 dB | −2.14 dB | −0.84 dB | −1.12 dB | +3.19 dB |
| 등록한 총성만 0% | −1.85 dB | −0.04 dB | −0.015 dB | +0.002 dB | +0.0005 dB | 0.00 dB |
| 등록한 총성·금속음 0% | −3.44 dB | −9.49 dB | +0.012 dB | −0.00008 dB | +0.00058 dB | −0.02 dB |

소스별 값은 다섯 원음을 동시에 맞춰 구한 진폭 변화다. 첫 20 ms 열은 크롬 출력에서 이상적 출력을 뺀 파형 오차를 원래 제거해야 할 신호에 대해 계산했다. 선택 구간 전체의 오차는 기본 설정 +2.33 dB, 총성만 −0.93 dB, 총성·금속음 −3.45 dB였다. 두 소리를 등록하고 각각 단독으로 재생하면 전체 오차는 총성 −32.17 dB, 금속음 −25.71 dB였다. 해당 등록음이 빠진 대조 장면은 두 등록 설정 모두 크롬 입력과 출력이 표본 단위로 같았다. [설명과 원자료](../eval/components-rt/listen/comparison.md) · [입력·설정·평가법 동결](../eval/components-rt/listen/inputs.json)

## 끊김 수정과 남은 문제

- 오디오 스레드에서 중복 보간·증거 계산을 줄였다. 활성화되고 남길 음량이 100% 미만인 서로 다른 등록 파형이 최대 네 개면 동기 탐색을 쓴다. 다섯 개부터 여덟 개까지는 확장에 포함된 전용 워커가 탐색한다. 워커 대기열은 네 블록으로 제한하고, 제시간에 도착하지 않은 파형은 이미 지난 재생 시점에 적용하지 않는다. 대기열 누락, 늦은 일치, 실제 적용 표본 수를 따로 기록한다. [탐색 경로](../apps/extension/src/component/exact-stream.ts) · [DSP 계약](DESIGN.md)
- 처음 개발용 Windows 녹음에서 4개 등록의 최장 무음은 355 → 0 ms였다. 동결 후 새 부하에서 4개는 **600 → 25 ms**, 8개는 **115 → 0 ms**였다. 새 8개 부하에서는 2,028개 블록을 워커로 보냈지만 제시간에 적용한 일치 표본은 0개였다. 종류별 처리도 함께 켜진 출력에서 효과별 감쇠는 1.04–1.81 dB였다. [13초 Windows 출력 청취](../eval/components-rt/registered-four-comparison.wav) · [독립 부하와 표본 수](../eval/components-rt/continuity.md)
- 설정을 조정하려면 과거 및 이번 홀드아웃을 닫은 채 별도 개발 음원을 사용한다. 동시 발생한 약한 총성 첫 20 ms, 독립 폭음과 대사·기타 각각의 변화, 목표음 전체 잔류량을 함께 확인한다. 기존 30.75분 읽기·음악 대조의 배경 저하도 후속 모델에서 다뤄야 한다. [배경 측정](../eval/components-r3/clean-content.md) · [남은 출시 조건과 현행 측정](../eval/components-rt/report.md)

첫 등록 시도에서 별도 검증기가 양수 PCM16도 32768로 나눠 등록 해시가 다르다고 판정했다. 크롬의 양수 32767·음수 32768 규칙으로 같은 WAV를 변환하자 저장된 SHA-256과 일치했다. 이 두 건은 장면 재생 전에 끝났다. 이후 미재생 조건만 녹음했다. [등록 검증 전후 근거](../eval/components-rt/listen/comparison.md)

## 이전 0.8.2.0 비교 음원과 개발 기록

Open [the local A/B player](../eval/components-r3/listen.html). Select the cannon scene and switch at the same playback point between Original and the registered-sample mute. Compare all three repeats. Then select the burst and compare the music stem with the processed mix. The page embeds the licensed captured tracks and plays offline. The [isolated cannon WAV](../eval/components-r3/reference-isolated-cannon-comparison.wav) and [overlapping cannon WAV](../eval/components-r3/reference-artillery-comparison.wav) each play original at 0.00 seconds and registered mute at 4.65 seconds.

### Render deadline revision

The synchronous implementation `b8274b8bcc8cfbcce79dbd6da24a99e37aaa5552` reuses the same mathematical operations across candidate alignments and both channels. Three paired four-second stereo runs gave p99 durations of 1.89 ms for four active exact registrations and 2.19 ms for eight, down from 5.23 and 3.08 ms. All 12 paired sequences were sample-identical. The 0.8.2.1 ZIP contains 18 entries and hashes to `860767887108e0bce57ea9f92c24b2f077436f3c536f9e99fa2a74a2215e574f`. Offline rebuilding from that commit reproduced every byte. Two type checks and 147/147 tests passed. [Cache design and measurements](../eval/components-rt/portable-parity.md) · [Runtime gate and latest install](../eval/components-rt/report.md)

The optional worker prototype was frozen independently on local branch `codex/registered-worker-preview` at `58671522a13d1553f8198b5af8c3ad61e73becb3`. It moves only two or more exact registrations into a local dedicated worker. The render queue is bounded and stale corrections expire at the original 512-sample deadline. A late match can leave a target audible. Check real attenuation alongside continuity. Its independently reproduced ZIP digest is `a1a91af43be94712bcc1462b9d86130fbcb1e265f128a5e9ba4b4fd518a50773`. [Independent rebuild](../eval/components-rt/worker/source-build.json)

- [0.8.2.0 archive](../artifacts/selective-hush-components-0.8.2.0.zip), 358,507 bytes, SHA-256 `cd9aebe7b509b68608795771f0022b6cf69d96c31839711e00c34fb483fdd677`. Source `c372925b60921a0203410dda1650f6ca2f771114`. Model SHA-256 `3cbe6890ffbded3e37ad13a54e75d671d1783fa23c743c9cbd77dc86d437d164`.
- [0.8.1.0 archive](../artifacts/selective-hush-components-0.8.1.0.zip), SHA-256 `faa90548d5aff0c18fe668082e5cab2b8c871e7666c16dccf9fa27a6d7d66b1f`. Source `8fec8e8fcca6eb5195ad4b22803d05121f1a0b8b`, evidence `96a25b7`. [First iteration](../eval/components-r2/report.md)
- Extract an archive and load the directory containing `manifest.json` through Chrome’s unpacked-extension control. Capture a playing tab. The cleanest measured example used one short isolated mono WAV in the local example editor, the **동일 녹음 반복 제거** option enabled, its gain at zero, and all general categories disabled. An arbitrary recording of a similar sound is a different input. [Reference controls and native measurements](../eval/components-r3/exact-mode.md)

## Repairs and outstanding failures

1. **The initial training crop discarded early energy.** For gunfire and explosion, 22/63 and 21/63 source files lost over 5% of event energy in the audited crop. The first iteration backtracked through attacks, used past phase continuity and added a permanently connected aligned dry path. A worklet fault now leaves zero missing samples across the observed 15,360. [Onset data](../eval/components-r2/model.md) · [Failure injection](../eval/components-r3/health.json)
2. **Preceding silence became a class cue.** In independent development, the identical speech onset was reduced 16.48 dB after silence versus 0.05 dB after audible content. The second iteration balanced positive and negative starts and trained an impact head with explicit competition between the three categories. Strong false reductions on constructed dev starts fell from 151/160 to 10/160. Warm-state and signed multichannel parity are checked. [Training and dev strata](../eval/components-r3/model.md)
3. **A repeat could lock onto the wrong sample offset.** The first iteration selected an alignment 236 samples early in a forensic replay. The new matcher verifies two distinct waveform regions, permits alignment correction and checks whether the registered effect persists. Twelve isolated dev sources all reached 40 dB whole-event attenuation. New Chrome recordings gave a markedly smaller benefit when several sources overlapped. [Matcher design and dev](../eval/components-r3/exact-mode.md)
4. **The model still assigns parts of speech and music to effects during ordinary playback.** On new publisher-labelled speech and music, 1,716 digital dips across 30.75 minutes exceeded 6 dB for at least 40 ms. Of these, 1,459 occurred after 200 ms of ongoing content. Independent listeners have not exhaustively adjudicated natural target events. **558.05 dips/10 min** fails the continuous-background check. The original A3 with manually labelled natural scenes remains unverified. [Fresh and paired measurements](../eval/components-r3/clean-content.md)
5. **Multiple registered signals can miss the render deadline.** With four simultaneous exact references, frozen 0.8.2.0 had 355 ms of continuous silence in the Windows output. The same mixture with no reference had zero silent blocks. Native fault injection and real-time deadline overload require separate checks. [Render-load results](../eval/components-r3/runtime.md)

## Native quality and boundaries

The independent Chrome cohort comprises nine new recordings by nine credited authors. After the archive and settings were frozen, 15/15 candidate captures passed input-clock and output attribution checks, including one allowed failed-clock retry. At the 15% setting, first-20-ms / whole-selected changes were −0.66 / −4.17 dB for a burst, −0.35 / −0.43 dB for a cannon and approximately zero for a metal drop. In the burst the music alone lost 2.82 dB. Both class reduction and mute passed **0/3** joint scene gates. The high-frequency metal tail in the burst lost just 0.88 dB. Two other metal examples changed by approximately zero above 8 kHz. The default has genuine collateral and missed-target failures.

Opt-in identical-sample mute produced −48.73 dB residual on the isolated cannon and −33.06 dB on the isolated gunfire. In five-way mixes these were −4.77 dB and −3.17 dB. The third cannon onset remained intact even though the target exceeded the other audio by 4.2 dB in its first 20 ms. Clean negative controls for both registrations were bit-identical to input. For the six other category sliders, 0/96 held-author development mixtures attained full practical mute and bed preservation. Dog-bark median was −0.25 dB for 16 examples at 15%. The actual user-linked YouTube video completed the short three-condition check, but it has no individual reference stems. Use the native licensed comparisons for quantitative claims. [Quality report](../eval/components-r3/chrome.md) · [Source/background ratio](../eval/components-r3/overlap.json) · [YouTube](../eval/components-r3/youtube.json)

The separator has a 512-sample delay at 48 kHz. For added playback latency, CPU and real-site coverage of the selected archive, use the versioned release-gate table. [Current release gates](../eval/components-rt/report.md)

For the existing source-verified native mixes, the class-selected effect reached 20% actual amplitude within 150 ms on zero of nine gunfire occurrences, two of nine cannon occurrences and zero of nine metallic occurrences. Each isolated gunfire or cannon reached that mark on all three repeats. Misses remain in the denominator. [Event-level endpoint times](../eval/components-r3/component-endpoints.json)

## Reproduction and continuation

From the repo root, with the pinned Node dependencies available locally:

```powershell
pnpm install --offline --frozen-lockfile --store-dir .pnpm-store
pnpm typecheck
pnpm test
node tools/build.mjs --component-preview
python tools/qa/rebuild.py --component-preview --commit 3414dafbb3b271cb86710a69d547e62525291619 --delivered artifacts/selective-hush-components-0.8.2.4.zip
```

The portable engine estimates the component and repeat waveforms. The offscreen document owns the local worker and the aligned dry branch. The AudioWorklet emits the signed correction. [Component separator](../packages/engine/src/component-separator.ts) · [Repeat matcher](../packages/engine/src/repeated-sound.ts) · [Offscreen graph](../apps/extension/src/component/offscreen.ts) · [AudioWorklet](../apps/extension/src/component/worklet.ts)

For any new general-purpose separator, acquire separately credited dev sources, including natural overlaps with independently known foreground/background or reliable blind labels. Evaluate ongoing dialogue and music, weak first 20 ms, unrelated explosions, metallic tails, individual background tracks, and p99 processing time before using a new sealed trial. A 24-scene analysis with known stems found even an idealized magnitude mask in the tested representation reached the requested 40 dB onset + whole-event mute in 0/24 overlaps. A causal waveform estimator or a model estimating complex-valued source components is a candidate for a new dev experiment. This experiment does not establish an upper bound for those designs. [Mask experiment](../eval/components-r2/exact-mode.md)

Keep all consumed Chrome cohorts and r2–r5 release holdouts out of tuning. The authoritative source and license manifests accompany each evaluation. No Store release, external handoff or paid action was performed. [Design](DESIGN.md) · [Attribution](../fixtures/SOURCES.md)
