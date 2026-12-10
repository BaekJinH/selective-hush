# Selective Hush r5 · Claude 인계서

**출시 보류.** 새 대화 녹음에서 C의 오감쇠가 r4의 3회에서 1회로 줄었다. 목표음이 없다고 독립 판정한 부분은 4.306분이고, 1회는 10분당 2.322회다. 상한 2회를 넘는다. 대화·게임·브이로그 전체에 대한 검증은 아직 열 수 없다. 새 홀드아웃 실행은 0회이며, C는 설치 가능한 내부 검토용 빌드다. T0가 직접 녹음을 듣거나 파일을 제출할 일은 없다.

같은 PC의 저장소는 `<local>/ai-sound`다. [릴리스 게이트 A1–A11](../eval/report.md) → [검증 설계 §9–11](DESIGN.md#9-development-and-sealed-validation) → [선택한 엔진 설정](../eval/r5/precision-selection.md) → [블라인드 참조의 현재 상태](../eval/r5/listener-feasibility.md) 순서로 읽는다. 머신 판독용 측정치는 [report.json](../eval/report.json)에 있다.

## 확인한 것

| 조건 | r4 → C | 해석할 때 필요한 분모 |
|---|---|---|
| 실제 대화, 가드 ON | 가드 1→0회, 분류기 2→1회 | 사전 전수 검토된 45개 중 15개, 깨끗한 대화 4.306분. C의 남은 1회는 비명 분류. OFF에서도 1회. [원인별 기록](../eval/r5/supplement.md) |
| A2, 새 단독 음원 | 양쪽 모두 비명 19/20, 총성 16/17, 폭발음 14/18, 씹는 소리 18/20 | 전체 149개에서 r4와 같은 분류 결정. [원자료](../eval/r5/preview-development.json) |
| A4, 새 단독 순간음 | 183→150 ms | 74개 전체의 중앙값. C가 목표 음량에 도달한 것은 68개, 150 ms 안에는 37개. 비명만 보면 C의 중앙값은 407.5 ms. [클래스별 수치](../eval/report.md#isolated-targets-and-background) |
| 새로운 대화 배경 속 감쇠 | 성공 36→37/72, 150 ms 이내 0→8/72 | r3도 37/72. C의 8건은 총성 4, 유리 파손 4. 비명과 폭발은 0. 실패 포함 중앙값 2,490 ms. 길이 때문에 배치하지 못한 2개도 실패로 세면 C는 37/74. [짝지은 실험](../eval/r5/supplement-mix.md) |
| 입력 레벨 스트레스 | 2배 진폭·클리핑에서 9→24회/40분 | C는 가드 23회, 분류기 1회. 보관한 dev 점수 창을 고정하고 가드 입력만 바꾼 진단이다. [원자료](../eval/r5/previous-dev-transport.json) |

질문이었던 “전부 말소리인가?”는 원본으로 한 건 답할 수 있다. **게임 녹음에서 공식 지뢰 폭발음과 192 ms 동안 일치하는 파형을 찾았다.** 출처·장르·Hush 예측을 숨긴 상태에서 일치 후보를 저장한 뒤 원작과 대조했다. 4초 발췌의 1.500초에서 일치가 시작된다. 이 결과로 증명한 무사건 시간은 0분이다. 블라인드 검수자는 소스 키와 해당 정답을 보지 않은 사람으로 배정한다. [4초 원음](../eval/r5/matched-game-explosion.wav) · [원작·효과음·대조군](../eval/r5/asset-match.md)

## 이어갈 지점

1. 대화·게임·브이로그는 dev와 홀드아웃에 각각 12작품·36클립·48분씩 있다. 두 파티션의 원작과 PCM은 분리되어 있지만 두 게시자는 양쪽에 다른 작품을 제공했다. 8개 목표음과 불확실 구간의 독립 참조가 필요하다. 같은 익명 묶음을 여러 검수자에게 나눌 수 있다. 대안은 해당 장르·목표음 전체에 대해 독립적인 시간 라벨과 출처별 이용 조건이 확보된 공개 자료다. 자료를 교체할 경우 새 분할·선택 규칙과 기존 소스 제외를 먼저 등록한다. [참조 규칙](../tools/eval/r5-protocol.json) · [소스 원장](../fixtures/SOURCES.md)
2. 기존 자동 검수기 세 개는 숨겨진 목표 구간 24개 중 0개·9개·11개만 확인했다. 세 검수기 모두 씹는 소리와 사이렌은 0/3이었다. 이들이 소리를 보고하지 않은 구간을 음성 라벨로 채우면 A3 분모가 부풀 수 있다. 검수자는 실제 들리는 사건과 확신할 수 없는 구간을 구분한다. 독립 청취나 동등한 공개 정답으로 유효 노출 30분 이상, 장르별 8분 이상, 불확실 구간 10% 이하인지 확인한다.
3. dev 참조와 배경 배치를 커밋한 뒤 가드 ON·OFF를 같은 창으로 재생한다. 깨끗한 구간에서 처음 감쇠를 시작한 원인을 가드와 분류기로 나눠 장르별로 기록한다. 우선 확인할 곳은 높은 입력 레벨에서 가드가 여는 구간, 대화 중 비명 분류가 여는 구간, 배경 속 폭발음의 늦은 감쇠다. 모델·임계·가드 변경은 dev에서 결정한다. 단독 음원 A4와 배경 속 성공 횟수를 따로 비교한다.
4. 실제 배포 설정으로 dev 게이트가 모두 통과하면 사용할 후보를 기본값에 반영하고 기본값으로 다시 측정한다. 독립 홀드아웃 참조·배경 배치까지 준비해 코드, 설정, 채점기, 소스 원장, dev 결과를 한 커밋에서 동결한다. 메타데이터 점검 후 새 홀드아웃을 **단 한 번** 채점한다. 실행 중 중단된 영수증도 1회로 취급한다. r2–r4 홀드아웃, 이번 보조 자료의 개별 오답, 향후 열릴 r5 홀드아웃으로 임계를 골라내지 않는다.

### 로컬 명령

현재 PC에는 `work/r5-listen-dev/index.html`와 별도의 홀드아웃 검수 묶음이 있다. 새 체크아웃에서는 먼저 `python tools/eval/r5-listen.py dev`로 dev용 익명 묶음을 만든다. 검수가 완료된 후에만 아래 순서로 진행한다. 꺾쇠괄호는 실제 파일 경로나 커밋 해시로 바꾼다.

```sh
python tools/eval/r5-listen.py dev --import-review <dev-review.json> --seal-human
python tools/eval/r5-mix.py dev
# Commit the reviewed dev reference, source ledger and mixture placements.
node tools/eval/r5-run.mjs --dev-preview-c
# After choosing the production configuration on dev, run its normal entry point.
node tools/eval/r5-run.mjs --dev
# Independently seal the holdout reference and build its registered mixes.
# Commit the passing development report and freeze all release inputs.
node tools/eval/r5-run.mjs --preflight <full-freeze-commit>
node tools/eval/r5-run.mjs --frozen <full-freeze-commit>
```

실행기 커밋 `a7b0fad701752f3a1ade570643924d489d422e73`에서 메타데이터 점검은 `BLIND_REVIEW_REQUIRED: dev; holdout unconsumed`로 중단됐다. 실제 종료 코드는 1이고 영수증·실행 저널·결과 파일은 모두 생성 전이다. [실행 기록](../eval/evidence/v5-preview-c/preflight.json) · [실행기](../tools/eval/r5-run.mjs)

## 빌드와 확인 자료

- C 소스 커밋 `5859a77919c92a124b0fc4b418c173a0f16c7d83`. 현재 인계서가 저장된 커밋은 `git log -1 --format=%H -- docs/CLAUDE-HANDOFF-r5.md`로 확인할 수 있다. C는 5 ms 어택과 500 ms의 직전 Speech/Music 문맥을 사용한다. 15,600샘플 창, 1,600샘플 홉, 클래스별 Med는 r4와 같다. [엔진 계약](../packages/engine/README.md) · [후보별 차이](../eval/r5/preview-engine.md)
- [C ZIP](../artifacts/selective-hush-0.5.0.2-preview-c.zip) · 7,387,452바이트 · SHA-256 `a8e5aecf68eb0d8171dc9054488247c9aa60e11c6baef94d22cb425e1681b87a`. 커밋 소스로 오프라인 재빌드한 ZIP과 바이트 단위로 일치했다. [재빌드 검증](../eval/evidence/v5-preview-c/source-build.json)
- 로컬에서 `pnpm typecheck` 후 `node tools/build.mjs --r5-preview-c`로 재현한다. Chromium 확장 프로그램에서 `dist/r5-preview-c/extension`을 압축 해제된 확장으로 로드한다. 기본 `pnpm build`는 정식 설정 경로를 사용한다.
- [실제 YouTube 총성 30초](../eval/evidence/v5-preview-c/youtube-duck-30s.mp4) · [화면 캡처](../eval/evidence/v5-preview-c/youtube-duck.png) · [4개 사이트 확인](../eval/evidence/v5-preview-c/real-sites.json). 영상에는 감쇠 후 소리, 한국어 오버레이, 주황 배지와 증가하는 팝업 횟수가 담겼다. 외부 스토어 게시·Claude 발송은 실행하지 않았다.
- A6는 독립 Chromium 프로필 3회 중앙값 79.13 ms였다. 데스크톱 i9-10900K에서 가드 ON으로 YouTube를 1,800.25초 재생했을 때 확장 렌더러 CPU는 코어 하나의 15.87%였다. 중급 노트북은 미측정이다. [30분 CPU 기록](../eval/evidence/v5-preview-c/youtube-cpu.json)
