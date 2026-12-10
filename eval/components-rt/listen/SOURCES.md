# Chrome 음원 비교에 사용한 녹음

4초 장면에 다섯 작품을 섞었다. 시간과 음량, 원본과 등록 예제의 SHA-256, 출처별 다운로드 URL을 크롬 재생 전에 고정했다. 녹음 5건 모두 이전 검증 자료의 식별자 1,016개, 저자 표기 945개, 해시 3,043개와 일치하지 않았다. 식별 정보가 바뀐 재업로드까지 판별할 수 있는 범위는 아니다. [고정 입력과 출처별 기록](inputs.json)

| 역할 | 작품·저자 | 이용 조건 |
|---|---|---|
| 총성 | [machine and pistol shots.wav · ingsey101](https://freesound.org/s/51055/) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| 겹치는 독립 폭음 | [Shells1.mp3 · Mr Sensible](https://freesound.org/s/14742/) · 불꽃놀이 녹음 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| 금속 파편음 대용 | [coindrop1.wav · jmaimarc](https://freesound.org/s/19778/) · 금속 상자에 떨어진 동전 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |
| 대사 | [voiceprint accepted.wav · epanody](https://freesound.org/s/97834/) | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| 음악 | [Rock/Metal Guitar Riff 1.wav · furbyguy](https://freesound.org/s/368068/) · 가상 악기로 만든 기타 리프 | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) |

48 kHz 모노 변환, 발음·어택을 포함하는 구간 추출, 레벨 조정, 페이드, 음성 반복, 믹싱을 적용했다. 청취 WAV에는 설정별 크롬 출력을 구간 이름으로 구분했다. 각 작품의 원저자에게 그 작품의 권리가 있다. 연구 데이터셋 작성자는 Eduardo Fonseca, Xavier Favory, Jordi Pons, Frederic Font, Xavier Serra다. [FSD50K 배포 자료](https://zenodo.org/records/4060432) · [고정한 배포본](https://huggingface.co/datasets/Fhrozen/FSD50k/tree/ccf1acaff12f3f4a4c10052dddafbb6d22152c9b)
