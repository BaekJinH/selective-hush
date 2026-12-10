# Selective Hush

> Chromium extension that turns down only the sounds you pick (gunfire, explosions, debris and more) inside a playing tab, on-device. Research preview, general release on hold.

## 한눈에 보기

**왜 만들었나**

영상을 보다가 총성이나 폭음 같은 특정 소리만 줄이고 싶을 때, 지금 쓸 수 있는 방법은 탭 전체 볼륨을 내리는 것뿐입니다. 그러면 대사와 음악도 같이 작아집니다. 이 프로젝트의 목표는 대사·음악·배경음은 그대로 두고, 사용자가 고른 소리만 줄이거나 끄거나 키우는 것입니다(배경 b, 고른 소리 s, 설정 음량 g일 때 출력 b + g·s, [설계 문서](docs/DESIGN.md) 1절). 탭 오디오는 서버로 보내지 않고 브라우저 안에서만 처리합니다.

**무엇을 했나**

- 탭 오디오를 브라우저 안에서만 처리합니다. 서버로 보내지 않습니다. 사전학습 분류 모델 YAMNet(Apache-2.0)으로 소리 종류를 찾고, 총성·폭음·파편 성분을 나누는 작은 분리 모델은 이 프로젝트에서 PyTorch로 새로 학습했습니다(학습 설계는 Claude, 학습 코드 작성과 실행은 Codex, 채택 여부 판정은 본인)(`tools/eval/train_*.py`, 학습 275개·작성자가 겹치지 않는 검증 50개, 혼합 예시 11,500개).
- 버전마다 출시 기준(릴리스 게이트)을 먼저 정해 두고, 실제 Chrome에서 측정한 뒤 통과·보류를 기록했습니다. 못 넘은 결과도 그대로 남겼습니다.
- 학습·평가 음원은 파일마다 출처·작성자·라이선스·SHA-256을 원장에 기록했습니다(`fixtures/SOURCES.md`).

**무엇이 얼마나 바뀌었나** (개발 측정, 출처는 각 보고서)

| 문제 | 이전 | 이후 |
|---|---|---|
| 조용하다가 처음 나는 소리를 효과음으로 잘못 보고 줄임 (첫 20 ms, 160개 중) | 159개 | 8개 |
| 선택하지 않은 소리까지 크게 건드린 사례 (160개 중) | 151개 | 10개 |
| 등록 예시 4개를 동시에 켰을 때 가장 긴 끊김 | 600 ms | 25 ms |
| 등록 예시 8개를 동시에 켰을 때 가장 긴 끊김 | 115 ms | 0 ms (단, 이 조건에서 워커가 제시간에 적용한 일치는 0건이라 끊김만 사라졌고 반복음 제거 효과는 없었음) |
| 대사·기타 위에 겹친 금속음과 총성 (Chrome 실측) | 원음 | 금속음 −9.49 dB, 총성 −3.44 dB, 대사·기타 변화 0.013 dB 이내 |

근거: [모델 진단과 재학습](eval/components-r3/model.md) · [최종 릴리스 게이트](eval/components-rt/report.md) · [Chrome 측정 조건](eval/components-rt/listen/comparison.md)

**라이선스**

코드는 MIT입니다(`LICENSE`). 이 프로젝트에서 학습한 분리 모델 가중치의 학습 데이터 고지는 `packages/engine/assets/*-MASK-NOTICE.txt`에 있습니다(학습 음원은 CC0·CC BY·CC BY-SA·Public Domain Mark이고 비상업 조건 NC는 없습니다). 사전학습 모델 YAMNet은 Apache-2.0(`packages/detector-yamnet/assets/`)을 따르고, 학습·평가 음원과 데이터는 각 원 라이선스를 따릅니다(`fixtures/SOURCES.md`).

**아직 안 되는 것**

- 소리가 시작되는 첫 20 ms는 대부분 남습니다. 기본 세 효과음을 15%로 두면 대사도 2.14 dB 줄어듭니다. 이 두 가지 때문에 일반 출시는 보류했습니다.
- 여러 소리가 동시에 겹칠 때는 분리가 부분적입니다.

**만든 방식과 내 역할**

저는 방향을 정하고, 단계마다 측정 결과를 보고 받아들일지와 출시를 보류할지를 결정했습니다. 그 아래에서 AI 에이전트 두 개에 역할을 나눠 맡겼습니다. 기획·설계 보조, 평가 방법, 인계 문서는 Claude(Anthropic)가 맡았고(`docs/CLAUDE-HANDOFF-*.md`), 코드 구현과 측정 실행은 OpenAI Codex가 맡았습니다. 이 저장소에는 그 과정의 기록(설계, 인계, 측정, 판정)이 그대로 남아 있습니다.

**공개본에서 뺀 것**

학습·평가용 WAV, 설치 ZIP, 팝업·재생 화면 캡처, 그리고 YouTube·Twitch 등 다른 사이트를 재생한 화면 기록과 측정 파일은 넣지 않았습니다. 그래서 아래 본문(버전별 기록)에서 설치 ZIP·WAV·청취 페이지·캡처로 가는 링크는 열리지 않습니다. 본문은 개발 당시 기록을 그대로 둔 것입니다. 음원은 `fixtures/SOURCES.md`에 적힌 원본 주소와 SHA-256으로 다시 받을 수 있습니다. 공개본의 데이터 분할 시드 문자열은 이름만 바뀌었고, 실제로 쓴 분할은 각 JSON에 기록돼 있습니다.

---

선택한 소리의 음량을 기기 안에서 조절하는 Chromium 확장입니다.

## 현재 시험판 · 0.8.2.4

**연구용 시험판이며 일반 출시는 보류했습니다.** 크롬에서 대사·기타 위에 총성과 금속음이 겹칠 때 두 녹음을 직접 등록하자 금속음은 9.49 dB, 총성은 3.44 dB 줄었습니다. 대사·기타·독립 폭음의 변화는 각각 0.013 dB 이내였지만 첫 20 ms의 목표음은 대부분 남았습니다. 기본 세 효과음을 15%로 설정한 조건에서는 대사도 2.14 dB 줄었습니다. [같은 시점에서 비교 듣기](eval/components-rt/listen/index.html) · [17.95초 비교 WAV](eval/components-rt/listen/comparison.wav) · [측정값과 녹음 조건](eval/components-rt/listen/comparison.md)

설치 ZIP을 풀고 Chrome의 `chrome://extensions`에서 **개발자 모드 → 압축해제된 확장 프로그램을 로드**를 눌러 `manifest.json`이 있는 폴더를 선택합니다. 재생 중인 탭에서 팝업을 열고 줄일 소리와 남길 음량을 선택합니다. 같은 파일이 반복될 때는 **내 예시 소리 → 예시 등록 → 동일 녹음 반복 제거**에서 1.2초 이하의 단독 모노 WAV를 등록할 수 있습니다. 체크하면 파형이 기기에 저장되고, 예시를 삭제하면 저장한 파형도 지워집니다. [0.8.2.4 설치 ZIP](artifacts/selective-hush-components-0.8.2.4.zip) · [등록 예시 사용법](eval/components-r3/exact-mode.md)

켜진 서로 다른 등록 파형이 4개 이하면 오디오 스레드에서, 5–8개면 로컬 워커에서 반복 위치를 찾습니다. 별도 부하 시험에서 동시 등록 4개의 최장 무음은 600 ms에서 25 ms로, 8개는 115 ms에서 0 ms로 줄었습니다(단, 8개 조건에서 워커가 제시간에 적용한 일치는 0건이었습니다). 여덟 효과음의 실제 감쇠는 1.04–1.81 dB였습니다. [Windows 출력에서 끊김 비교](eval/components-rt/registered-four-comparison.wav) · [최종 릴리스 게이트](eval/components-rt/report.md) · [Claude 인계서](docs/CLAUDE-HANDOFF-components-082.md)

소스 동결 커밋은 `3414dafbb3b271cb86710a69d547e62525291619`이며 ZIP SHA-256은 `0769c1083387800b366a1485144a44a266dc850db23c1e5f86017bf2a9c893ac`입니다. [재빌드 대조](eval/components-rt/hybrid/source-build.json) · [이전 0.8.2.0 결과](eval/components-r3/report.md)

## 여러 소리를 각각 줄이기 · 0.8.0.1

같은 YouTube 탭에서 총성, 폭음·포격, 파편 등 여러 항목을 함께 선택하고 각각 남길 음량을 정할 수 있습니다. 선택한 성분을 추정해 원본에 다시 섞는 연구 프리뷰입니다. 추정에서 빠진 첫 발은 들릴 수 있고, 비슷한 주파수의 대사·음악도 바뀔 수 있습니다.

1. [컴포넌트 프리뷰 ZIP](artifacts/selective-hush-components-0.8.0.1.zip)을 풀고 `chrome://extensions`의 **개발자 모드 → 압축해제된 확장 프로그램을 로드**에서 `manifest.json`이 있는 폴더를 선택합니다. 같은 탭에서 이전 버전이 캡처 중이면 먼저 끕니다.
2. YouTube를 재생하고 **Selective Hush · 선택 소리 분리**를 엽니다. 기본으로 **총성·연발음**, **폭음·포격**, **파편·낙하음**이 각각 15%에 설정되어 있습니다. 대사·음악을 포함한 원본과 비교하려면 **원본 듣기**를 누르고 있습니다.
3. 원하는 항목만 체크하고 남길 음량을 정합니다. **음소거**는 해당 추정 성분에 0%를 적용합니다. 기본 목록 밖의 효과음은 **내 예시 소리 → 예시 등록**에서 단독 소리가 든 WAV를 등록할 수 있습니다. 기기에는 이름·음량·주파수 특징이 저장됩니다.

[Chrome 원본 비교와 릴리스 판정](eval/component-preview/report.md) · [예시 소리의 측정된 한계](eval/component-preview/reference-method.md) · [Claude 인계서](docs/CLAUDE-HANDOFF-components.md)

## 빠른 소리 조절 프리뷰 0.7.0.1

연발음·포격·파편이 섞여도 디지털 피크가 설정값을 넘으면 첫 피크부터 탭 전체를 줄입니다. 팝업에서 큰 소리 구간을 음소거할 수도 있습니다. 이때 동시에 재생되는 대사와 음악도 함께 줄어듭니다. 작은 소리는 선택한 종류로 인식된 뒤 감쇠하며, 짧거나 배경에 묻히면 지나갈 수 있습니다.

1. ZIP을 풀고 Chrome의 `chrome://extensions`에서 **개발자 모드 → 압축해제된 확장 프로그램을 로드**로 `manifest.json`이 있는 폴더를 엽니다.
2. 재생 중인 탭에서 **Selective Hush · 빠른 소리 조절**을 누릅니다. 지연은 기본 **0 ms**로 둡니다. 이는 사용자가 추가하는 지연이며 Chrome 출력과 엔진 처리에는 시간이 걸립니다.
3. **큰 소리 즉시 줄이기**에서 피크 상한을 정합니다. 기본 표시인 **−12 dBFS**는 디지털 출력 피크를 최대 진폭의 25%로 제한합니다. 총성·폭발 등의 규칙에서는 감지 중 남길 음량을 따로 정합니다. 고급 설정에서 한국어나 영어로 소리를 검색해 추가할 수 있습니다. **원본 듣기**를 누르는 동안 같은 시점의 원음과 비교할 수 있습니다.

[설치용 ZIP](artifacts/selective-hush-0.7.0.1-fast-preview.zip) · [실제 Chrome 측정과 비교 음원](eval/fast-preview/report.md) · [Claude 인계서](docs/CLAUDE-HANDOFF-fast.md)

## 총성 성분 조절 프리뷰

프리뷰 0.6.0.3는 총성과 연결된 파편·폭음을 24 kHz까지 직접 학습하고, 독립 폭발·대사·음악을 보존하는 예시를 보강했습니다. 실제 Google Chrome의 원본·감쇠·증폭 비교와 실패 사례를 함께 제공합니다. 일부 소리의 구분은 개선됐지만 배경 손실과 목표음 조절이 장면마다 달라 **연구용 프리뷰이며 출시 보류**입니다. [현재 측정과 판정](eval/selective-context/report.md) · [청취 비교](eval/selective-context/listen.html) · [실험용 ZIP](artifacts/selective-hush-selective-gunshot-0.6.0.3.zip) · [Claude 인계서](docs/CLAUDE-HANDOFF-context.md)

이전 프리뷰의 자료도 보존합니다. [0.6.0.2 측정](eval/selective-layered/report.md) · [0.6.0.1 측정](eval/selective/report.md)

1. 같은 탭에서 기존 r5나 이전 총성 프리뷰의 캡처가 켜져 있으면 해당 팝업에서 끕니다.
2. Chrome의 `chrome://extensions`에서 **개발자 모드 → 압축해제된 확장 프로그램을 로드**로 `dist/selective-gunshot/extension`을 선택합니다. ZIP을 받은 경우에는 ZIP을 풀고 `manifest.json`이 들어 있는 폴더를 선택합니다.
3. 영상 탭에서 **Selective Hush · 총성 성분**을 누릅니다. 팝업에서 추정된 총성의 음량을 **0–200%**로 바꿀 수 있습니다. **100%**는 원본이며 **원본 듣기**를 누르는 동안에도 원래 음량으로 비교할 수 있습니다.

팝업의 15%는 추정 성분에 적용하는 설정값입니다. 소스에서 이 버전을 빌드하려면 `pnpm typecheck` 후 `node tools/build.mjs --selective-gunshot`을 실행합니다.

## 기존 탭 전체 감쇠 방식

기존 r5는 선택한 소리가 들릴 때 탭 전체 음량을 줄입니다. 대사와 배경음에도 같은 음량 변화가 적용됩니다. [r5 릴리스 판정](eval/report.md) · [r5 인계](docs/CLAUDE-HANDOFF-r5.md)

1. 제공된 ZIP을 폴더에 풀거나 아래 명령으로 빌드합니다.
2. Chrome의 `chrome://extensions` 또는 Edge의 `edge://extensions`에서 개발자 모드를 켭니다. **압축해제된 확장 프로그램을 로드**에서 `manifest.json`이 들어 있는 폴더를 선택합니다. 로컬 빌드 경로는 `dist/extension`입니다.
3. 소리가 나오는 일반 웹 탭에서 Selective Hush 아이콘을 누릅니다. 첫 클릭으로 탭 캡처가 시작됩니다. 아이콘을 다시 누르면 설정이 열립니다. 단축키는 `Alt+Shift+H`입니다.
4. 프리셋이나 소리별 음소거·남길 음량·민감도를 선택합니다. **이 탭의 소리 조절**을 끄면 캡처가 종료됩니다. 최대 세 탭을 개별로 켤 수 있습니다. 소리 설정은 활성 탭들이 함께 사용합니다.

처음에는 한국어로 열립니다. 오른쪽 위에서 English를 선택할 수 있습니다. 초록 배지는 동작 중, 주황 배지는 감쇠 중, 빨간 느낌표는 오류를 뜻합니다. 감지기 장애가 발생하면 기본 목표 음량은 20%입니다.

**고급 설정**에서 갑작스러운 소리를 먼저 줄이거나 재생음을 0–250 ms 늦출 수 있습니다. 지연을 늘리면 분류에 쓸 시간이 생기고 음성이 영상보다 늦게 나옵니다. 기본 추가 지연 설정은 0 ms입니다. 실제 처리 지연과 클래스별 감지 결과는 [평가 보고서](eval/report.md)에 있습니다.

소리를 줄이면 영상 오른쪽 위에 `총성 · 15%`처럼 남은 음량이 1.5초 동안 표시됩니다. 고급 설정에서 이 표시를 끌 수 있습니다. 도구 모음의 주황 배지는 음량을 줄이는 동안 켜집니다.

팝업에서 **원본 듣기**를 누르고 있으면 잠시 원래 음량으로 들을 수 있습니다. 손을 떼면 현재 설정으로 돌아갑니다. **이 탭에서 줄인 소리**에서 종류별 횟수와 최근 5건을 확인할 수 있습니다. 재생 위치를 읽을 수 있는 영상은 영상 시간을, 그 밖의 경우는 현지 시각을 표시합니다. 탭 캡처를 끄면 해당 기록이 초기화됩니다.

## Build and verify

The r5 research preview is built with `pnpm typecheck` followed by `node tools/build.mjs --r5-preview-c`. Load `dist/r5-preview-c/extension` as an unpacked extension in Chromium. Its manifest identifies candidate C. The blind natural-scene release gate is pending. [r5 evaluation](eval/report.md) · [Claude handoff](docs/CLAUDE-HANDOFF-r5.md)

Use Node.js 22 and pnpm 10.33.0. Package installation requires network access once. The release includes the model, WASM and runtime scripts.

```sh
pnpm install --frozen-lockfile
pnpm test
pnpm build
```

The build type-checks the sources and verifies the bundled model hash and label names. It writes the unpacked extension to `dist/extension/` and a manifest-at-root archive to `dist/selective-hush.zip`. Chromium 127+ is required. For r5 offline WAV replay, follow the [decision protocol](tools/eval/r5-protocol.json) and [evaluation commands](tools/eval/README.md). The runner checks the blind reference and passing development results before it can reserve a holdout attempt.

## Implementation

- [Portable engine](packages/engine/README.md) · capture-clock input, 16 kHz analysis output, transient guard, rule holds, fault recovery and golden vectors.
- [YAMNet adapter](packages/detector-yamnet/) · 15,600-sample analysis windows, 1,600-sample hop, eight score groups. The browser runs the bundled classifier in a dedicated worker.
- [Extension](apps/extension/) · the service worker acquires a tab stream after user activation. One offscreen document owns a stereo delay/gain path and a separate mono analysis tap per active tab. Only the smoothed gain command couples the paths.
- [Design](docs/DESIGN.md) · current design and release-gate protocol. [Fixture credits](fixtures/SOURCES.md) · per-recording authors, sources, modifications and licenses.
