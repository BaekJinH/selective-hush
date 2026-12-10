# Chrome 장애 복구·통신·팝업 검증

2026-11-18에 동결한 0.7.0.1 ZIP을 임시 프로필의 Google Chrome 157.0.8103.79에 로드했다. 입력은 527 Hz, 진폭 0.12의 합성 사인파였다. QA용 관측 코드는 DevTools를 통해 연결했고 ZIP에 든 코드는 그대로 실행했다.

| 항목 | 판정 | 관측값 |
|---|---|---|
| A9 분류기 장애 | PASS | 실제 분류 워커를 종료한 뒤 996.5 ms에 안전 게인 0.20 명령이 도착했다. 출력 RMS가 직전 기준값의 0.20 ± 0.02에 처음 들어온 시점은 1,075.7 ms였다. 제한은 1,500 ms다. 이후 워커가 재시작하고 감지가 재개됐다. |
| A10 런타임 통신 | PASS | 캡처·분류·워커 장애·재시작 동안 확장에 귀속된 외부 요청은 CDP 0건, NetLog 0건이었다. CDP에서 번들 요청 10건, NetLog에서 전체 Chrome 요청 작업 5건을 관측했다. |
| A11 오프라인 패키지 | PASS | 설치 가능한 루트 매니페스트, 모델, WASM 2종, 한국어·영어를 포함한 24개 파일을 확인했다. 평가용 오디오는 0개였다. 별도 오프라인 재빌드가 배포 ZIP과 바이트 단위로 일치했다. |

CDP와 NetLog를 독립적으로 점검하기 위해 별도 임시 프로필에서 QA용 확장이 같은 PC의 루프백 주소에 HTTP 요청 한 건을 보냈다. 수신 서버, CDP, NetLog가 각각 한 건을 기록했고 NetLog의 요청 출처가 QA 확장 ID와 일치했다. 제품 네트워크 실측 당시의 0건과 대조 결과를 함께 보존했다. [장애·통신 원시 측정값](health.json) · [패키지 목록](package.json) · [오프라인 재빌드](source-build.json)

실제 한국어 툴바 팝업에서 소리 521개를 읽고 ‘포격’을 추가한 뒤 감지 음량을 0%로 지정했다. 팝업을 닫고 다시 열어 선택과 음량이 유지되는지 확인한 다음 포격을 제거했다. 키보드로 원본 듣기를 누르고 놓을 때 우회 상태가 전환됐다. 캡처 정지 후 오프스크린 문서가 닫혔고 재시작 뒤 두 번째 탭을 추가해 둘째 탭만 닫자 첫 탭의 캡처가 유지됐다. 관측한 확장 컨텍스트의 처리되지 않은 런타임 예외는 0건이었다. [한국어 팝업 캡처](popup-ko.png)

이 실행에서 장애를 주입한 대상은 분류 워커다. 피크 처리기와 분석 탭 처리기의 별도 오류, 세 번째·네 번째 탭의 상한은 이번 검증 범위 밖이다. 오디오 우회 전후 파형은 [Chrome 비교 결과](report.md)에 있다.

## 재현

PowerShell에서 저장소 루트를 기준으로 실행한다. 브라우저 경로를 설치 환경에 맞춘다.

```powershell
$qaBrowser = 'C:/Program Files/Google/Chrome/Application/chrome.exe'
$qaArchive = 'artifacts/selective-hush-0.7.0.1-fast-preview.zip'
$qaDigest = '68edf0f60560b7ef3d83784d898abe2e03501dbeacaf3b4c6f6a8d56296cf0ad'
python tools/qa/fast_health.py --browser $qaBrowser --archive $qaArchive --sha256 $qaDigest
python tools/qa/fast_network_control.py --browser $qaBrowser --archive $qaArchive
```
