# Why gunshots and explosions ducked late on r2 dev

These measurements replay the r2 engine and the native window scores on the development split. Times below are milliseconds after the labeled placement. All eight rule settings and the engine clock match the r2 protocol.

A 15 ms time constant needs 42.5 ms to move gain from unity to 0.20 with a 0.15 target. The 5 ms evaluator grid measured 45 ms. This leaves roughly 105 ms for an onset command. Every explosion and six of ten gunshots lacked a frame with 55% energy above 2 kHz in that budget. Three gunshots met all thresholds together. The family veto blocked zero jointly qualifying early frames on these twenty recordings.

| Dev file | First rise / absolute / HF pass | Joint frames ≤105 ms | First gain command | First overlapping classifier end → delivery | Gain ≤0.20 in event |
|---|---:|---:|---|---:|---:|
| audio/gunshot-160590.wav | 10 / 20 / — | 0 | rule:gunshot 290 | 285 → 290 | 335 |
| audio/gunshot-255216.wav | 4 / 14 / 14 | 3 | transient 14 | 59 → 64 | 59 |
| audio/gunshot-371548.wav | 2 / 12 / 2 | 0 | rule:gunshot 137 | 127 → 137 | 182 |
| audio/gunshot-184275.wav | 5 / 15 / 5465 | 0 | rule:gunshot 255 | 250 → 255 | 300 |
| audio/gunshot-396276.wav | 4 / 4 / 4 | 3 | transient 4 | 149 → 154 | 49 |
| audio/gunshot-266105.wav | 5 / 5 / 505 | 0 | rule:gunshot 175 | 170 → 175 | 220 |
| audio/gunshot-378563.wav | 7 / 7 / 7 | 3 | transient 7 | 212 → 217 | 52 |
| audio/gunshot-216315.wav | 5 / 15 / — | 0 | —  | — | — |
| audio/gunshot-108045.wav | 5 / 45 / 775 | 0 | —  | 1930 → 1935 (after offset) | — |
| audio/gunshot-159706.wav | 4 / 214 / 2824 | 0 | rule:gunshot 274 | 269 → 274 | 319 |
| audio/explosion-120955.wav | 5 / 15 / — | 0 | —  | — | — |
| audio/explosion-165910.wav | 10 / 40 / 530 | 0 | rule:explosion 2025 | 2015 → 2025 | 2070 |
| audio/explosion-183870.wav | 10 / 10 / — | 0 | rule:explosion 165 | 155 → 165 | 210 |
| audio/explosion-323316.wav | 4 / 224 / 2304 | 0 | rule:explosion 414 | 409 → 414 | 459 |
| audio/explosion-80498.wav | 2 / 12 / 912 | 0 | rule:explosion 232 | 227 → 232 | 277 |
| audio/explosion-80401.wav | 9 / 9 / — | 0 | rule:explosion 129 | 124 → 129 | 174 |
| audio/explosion-366088.wav | 2 / 2 / — | 0 | rule:explosion 292 | 287 → 292 | 337 |
| audio/explosion-388329.wav | 1 / 1 / — | 0 | rule:explosion 201 | 196 → 201 | 246 |
| audio/explosion-268557.wav | 3 / 3 / — | 0 | rule:explosion 123 | 118 → 123 | 168 |
| audio/explosion-331369.wav | 1 / 121 / — | 0 | —  | — | — |

The first-pass columns can refer to different frames. An em dash means the condition or target was never reached during the foreground; classifier results additionally show the first scored overlapping window even when delivery fell after the labeled offset. [Raw 5 ms trace summaries](dev-diagnosis.json)
