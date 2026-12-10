# Claude 인계 · 총성 분리 프리뷰 0.6.0.2

사용자는 연발 총성이 대사·음악과 동시에 나와도 **발사음과 연결된 파편·폭음만** 부드럽게 줄이거나 키우길 원한다. 0%에서는 해당 소리가 사라지는 것이 목표다. T0는 250 ms 설정에서 개 짖는 소리가 잘 잡히고, 여러 효과가 섞인 총성에서는 날카로운 부분이 남는다고 보고했다. 기존 개 짖기 감지와 새 총성 성분 추정은 서로 다른 기능이다. 지금 제공하는 것은 **연구 프리뷰이며 출시 보류**다.

## 먼저 열 자료

1. [측정 보고서와 청취 파일](../eval/selective-layered/report.md). 기관단총에서는 이전보다 총성 묶음이 1.87 dB 더 작아졌다. 권총의 총성 감쇠 차이는 0.004 dB이며, 권총 배경은 더 잘 보존했다. [감쇠 전후](../eval/selective-layered/v3/compare-smg-reduce.wav) · [증폭 전후](../eval/selective-layered/v3/compare-smg-boost.wav)
2. [정식 Chrome의 성분별 결과](../eval/selective-layered/chrome-comparison.md), [음원 출처와 배포 조건](../eval/selective-layered/SOURCES.md), [개 짖기 실측](../eval/selective-layered/dog-youtube.md). 100% 출력은 지연을 맞추면 원본과 샘플 단위로 일치한다. 실사용 영상의 개별 소리에는 대조용 원본 트랙이 없다.
3. [선택 기준](../eval/selective-layered/decision.md), [학습과 탈락한 후보](../eval/selective-layered/model-method.md), [최종 보정값 전체](../eval/selective-layered/earlier-dev-calibration.json). 파라미터 선택에 사용한 이전 개발 데이터와 이후의 Chrome 비교를 구분한다.
4. [제품 설계](DESIGN.md), [스테레오 렌더러](../packages/engine/src/selective-gunshot.ts), [주파수별 성분 추정](../packages/engine/src/layered-gunshot-net.ts), [목표 성분 피크 제한](../packages/engine/src/component-mixer.ts), [브라우저 처리 경로](../apps/extension/src/selective/offscreen.ts).

## 다음 작업의 시작점

- **두 개의 오류를 따로 다룬다.** 기관단총 장면에서 발사음 −3.09 dB, 연결된 폭음 −3.39 dB와 달리 파편은 −1.33 dB만 줄어 고역이 상대적으로 남았다. 반대로 독립된 지뢰 폭음은 −10.27 dB 줄었다. 전자를 잡기 위해 모든 폭음을 더 줄이면 후자가 악화될 수 있다. 대사도 기관단총 장면에서 −1.69 dB 줄었다.
- 실제 야외 P90 연발을 쓴 별도 장면은 새 모델의 배경 손상과 총성 조절 효과가 **함께** 감소한 사례다. 총성/대사/음악 15% 결과는 −6.01/−4.07/−2.35 → −3.28/−2.58/−0.88 dB였다. 결과를 기관단총과 합산해 전체 개선으로 소개하지 않는다. Windows 출력 루프백의 추가 지연도 95.13 → 169.06 ms로 늘었다. [P90 음원](../eval/selective-layered/p90-v3-reduce-ab.wav) · [지연 측정](../eval/selective-layered/latency.md)
- 이전에 효과가 없던 9 mm 반복 샘플과 대사에서는 이제 15%가 총성 −6.24 dB, 대사 −0.75 dB이고, 200%가 총성 +3.40 dB, 대사 +0.61 dB다. 이 성공 예시 외에 깨끗한 대화, 다른 종류의 총과 실제 한 테이크 연발, 독립 폭음을 회귀 집합에 보존한다. [이전 예시의 실제 새 출력](../eval/selective-layered/rapid-reference/compare-original-then-reduced.wav)
- 현재 모델은 주로 16 kHz 원음에서 학습했다. 48 kHz 재생에서는 8 kHz 위의 마스크를 학습 대역 상단의 평균으로 이어서 추정한다. 다음 실험에서는 **44.1/48 kHz 원본에서 파편·발사 잔향을 따로 가진 자료**, 총성 없는 독립 폭음·금속·스네어 및 대사·음악을 함께 확보하는 편이 이 실패를 직접 검증할 수 있다. 재사용한 게임 에셋·동일 녹음 세션·같은 테이크의 변형은 같은 분할에 둔다.
- 새 후보를 고르기 전에 목표 감쇠와 동시 배경 허용 오차, 높은 대역의 기준음 대비 오차, 독립 폭음 보호 기준을 함께 고정한다. 현재 Chrome 입력과 결과는 공개된 개발 진단으로 보관하고, 다음 의사결정용으로는 출처가 다른 새 장면을 준비한다. r2–r5 릴리스 홀드아웃은 계속 봉인한다. 전체 탭에 게인을 적용하면 여기서 측정한 성분 분리를 대체할 수 없다.
- **이번 ZIP의 범위는 총성 한 종류다.** 개 짖기와 여덟 종류 감지는 [기존 r5](../eval/report.md)에 남아 있다. 사용자에게 두 확장의 캡처를 한 탭에서 동시에 켜거나 분리 성능을 수동으로 라벨링해 달라고 요청할 필요가 없다.

## 패키지와 재현

로컬 저장소는 `<local>/ai-sound`. 동결 소스 `e5955aac24d5c9957ad50b53090590fd5e707763`, 가중치 SHA-256 `dc7f8a2d556dc7a3b57fa79d41ec52fbb41b0bac7edefe99cca3451919b84620`. [ZIP 0.6.0.2](../artifacts/selective-hush-selective-gunshot-0.6.0.2.zip)의 SHA-256은 `917b912640f52f6ca92c6bf4d72f96d67185b46aae6fcc15586926b9baa5b669`이며 [오프라인 재빌드](../eval/selective-layered/source-build.json)가 일치했다. 245,910바이트, 16개 항목, 평가 음원 0개다. 이전 0.6.0.1 ZIP과 r5 ZIP은 각 버전으로 보관했다.

소스 타입 검사·단위 검증·빌드는 아래에서 재현할 수 있다. 브라우저 명령은 테스트 전용 임시 프로필을 연다. `--browser`에는 설치된 Chrome 실행 파일 경로를 사용한다.

```sh
pnpm typecheck
pnpm exec vitest run
node tools/build.mjs --selective-gunshot
python tools/qa/package.py --selective-gunshot
python tools/qa/rebuild.py --selective-gunshot --commit e5955aac24d5c9957ad50b53090590fd5e707763
python tools/qa/selective_controls.py --browser <chrome.exe>
```

청취 파일을 다시 만들 때는 [두 게임 장면의 입력 구성과 비교 방법](../eval/selective-layered/chrome-method.md) 및 [원본 연발 녹음의 절차](../eval/selective-layered/p90-method.md)를 따른다. Chrome 출력은 실제로 녹음하므로 파일 해시는 재생 때마다 달라질 수 있다. 배포 ZIP의 재빌드 해시는 고정이다. 마이크·물리 스피커까지 포함한 지연, 노트북 장기 부하 및 독립 실사용자 청취 품질은 미검증이다.
