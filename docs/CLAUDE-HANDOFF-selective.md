# Claude 인계 · Selective Hush 총성 성분 조절

사용자가 확인하고 싶은 동작은 대사나 음악 위에 겹친 총소리만 부드럽게 줄이거나 키우고, 0%에서는 총소리만 사라지는 것이다. 제공된 화면 녹화에는 기존 r5로 처리한 소리만 들어 있다. 새 프리뷰는 이 목표를 향한 첫 총성 전용 구현이며 **제품 판정은 보류**다. 이 문서는 로컬 인계용이다.

## 먼저 확인할 자료

1. [최종 결과와 같은 장면 A/B](../eval/selective/report.md). 8.5초짜리 목표 기준음, 실제 ZIP 출력, 강하게 줄인 후보의 결과가 있다. 각 파일은 원본 4초 → 0.5초 쉼 → 같은 4초 순서다.
2. [기존 녹화의 관찰](../eval/selective/capture-diagnostics.md)과 [설계 §1](DESIGN.md#1-goal). r5는 탭 전체에 한 개의 게인을 적용했다. 녹화에서 관찰한 각 무음 구간의 원인은 원본과 대조할 수 없다.
3. [데이터·평가 정의](../eval/selective/method.md), [모델 선택 규칙](../eval/selective/trained-selection.md), [검증된 ZIP 재현 기록](../eval/selective/reproducibility.md). 동결된 제품 소스는 `11c3ba04892799136ab62cbd1c6bc0ce0033dcff`이며 보고서와 실험 도구는 이후 증거 커밋에 있다.
4. [이식 가능한 렌더러](../packages/engine/src/selective-gunshot.ts), [로컬 마스크 추정기](../packages/engine/src/gunshot-mask-net.ts), [MV3 확장 소스](../apps/extension/src/selective/), [단위 검증](../packages/engine/test/selective-gunshot.test.ts). 한국어에서 시작한다. 네트워크·서비스 계정 없이 탭의 스테레오 혼합음만 처리한다.

## 결정과 미해결

- v2의 UI에서 0–200%는 **추정해 낸 성분**에 적용하는 진폭이다. 실제 목표음과 배경음은 원래부터 겹쳐 있다. 최종 15%에서 16개 개발 대화 조합의 중앙값은 총성 −0.92 dB, 대화 −0.10 dB였다. 실제 브라우저 연발 예시는 각각 −0.07 dB, −0.04 dB였다. 이 결과로 완전 음소거, 충분한 증폭, 기존 여덟 클래스 지원을 약속할 수 없다.
- 강한 v1은 총성을 더 줄이지만 깨끗한 대화의 28.8% 프레임을 3 dB 넘게 바꿨다. Waveformer의 고정 마스크와 반복 파형 탐색도 시험했다. 원시 결과에 사용 데이터·중앙값·실패한 조건을 남겼다. 설치 ZIP에는 v2만 들어 있다. [강한 후보](../eval/selective/stem-metrics-v1.json) · [Waveformer](../eval/selective/neural-reference.md) · [반복 실험](../eval/selective/repeat-method.md)
- **다음 개발 비교는 분리 추정기에서 시작한다.** 브라우저의 전체 게인을 되살리면 대사가 다시 끊긴다. 후보마다 동일한 개발 원본으로 총성 변화, 동시 대사·음악 변화, 총성이 없는 구간의 왜곡을 별도로 기록한다. 연발·단발·게임 효과음과 분포가 다른 음원을 포함하고, 목표 성분을 잘못 뺀 경우와 빼지 못한 경우를 나눈다. 새로운 선택 기준과 평가 자료는 점수를 보기 전에 기록한다. 입력 전체에 리미터를 걸거나 기준음을 경로로 넣으면 분리 성공으로 판정할 수 없다.
- r5의 감지형 A1–A11 및 30초 동영상은 기존 아티팩트에 귀속된다. 봉인된 r2–r5 오디오를 다음 모델 훈련·선택·디버깅에 열지 않는다. 새 제품의 실제 YouTube 장시간 결과, 장치 지연, 노트북 부하와 자연 장면 분리 성능은 미검증이다. 이번 작업의 자료는 개발 진단에서 끝났다. [기존 릴리스 기록](../eval/report.md)

## 로컬 재현

저장소는 이 PC의 `<local>/ai-sound`다. [제공 ZIP](../artifacts/selective-hush-selective-gunshot-0.6.0.1.zip)의 SHA-256은 `744950647a177bcf9e55c248ec9306cf8a22f878e470e3be062c410ac084d2be`다. 확장 기능을 직접 비교할 때는 r5에서 해당 탭의 캡처를 먼저 끄고, ZIP을 푼 뒤 `manifest.json`이 있는 폴더를 Chrome 개발자 모드에 로드한다. 프리뷰 아이콘을 한 번 누르면 캡처가 시작되고 다시 누르면 설정이 열린다.

```sh
pnpm typecheck
pnpm exec vitest run
node tools/build.mjs --selective-gunshot
python tools/qa/package.py --selective-gunshot
python tools/qa/rebuild.py --selective-gunshot --commit 11c3ba04892799136ab62cbd1c6bc0ce0033dcff
python tools/qa/selective_controls.py --browser <chromium-executable>
python tools/qa/selective_playback.py --browser <chromium-executable>
```

위 명령은 로컬 빌드와 측정용이다. Chromium 청취 결과를 별도로 보존하려면 `selective_playback.py --output-dir <새-폴더>`를 함께 지정한다. 개발 WAV와 Python 의존성은 저장소의 기존 평가 환경을 사용한다. 개인 녹화와 평가 음원은 설치 ZIP에 들어가지 않는다.
