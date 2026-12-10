# Research preview development measurements

Candidate B reached 40 strict background endpoints on the earlier development mixes, compared with 39 on r3 and 33 on r4. It retained every r4 hit, recovered two of the six recordings that r3 alone had reached, and added five other recordings. At original playback gain, it added two guard starts on the earlier 40 minutes of genre-designated negatives. Its transient median on the fresh isolated development positives was **155 ms** against the 150 ms gate. These development results do not establish a release pass.

## Method and implementation

The initial loss investigation used only earlier r4 development material. In 80 mixtures, four conventional endpoint losses traced to classifier admission and two to the impact guard. A weak target score can exceed Med on a single window while its earlier scores remain consistently near Med under a competing speech label. A short broadband impulse can introduce energy in many previously quiet frequency bins without exceeding the fixed whole-band rise requirements.

Candidate B adds two optional decisions. The first requires the current score to cross the same Med threshold, with at least five of the last eight windows at half Med. The second can act after an abrupt spectral change or a measured rapid decay over 30 ms. Both use causal information. The release default uses r4 settings, while the preview injects the candidate calibration through an esbuild hook. [Exact coefficients](../../tools/eval/r5-candidate.mjs) · [Portable implementation contract](../../packages/engine/README.md)

In exploratory opportunity screens, moderate spectral changes led to both target hits and new opportunities on speech. The full-engine bench compared a stricter instantaneous-only arm, a less selective arm and arms requiring a subsequent decay. It also compared each to the classifier support change in isolation. Candidate B combines a 90% instantaneous share with a 70% pending share and 6 dB decay. It was designated before measuring it on new isolated positives. A separate comparison with two required classifier windows in the `other` family reduced true mixed endpoints and delivered the same number of earlier-development negative starts. [All old-development variants](previous-dev-engine.json)

## Earlier development material

Each engine received the same mixtures and original YAMNet window delivery stream. A **strict new endpoint** requires gain ≥0.95 at the annotated onset and a new downward command at or after that onset, reaching ≤0.20 by the end of the foreground. The older conventional endpoint count also includes clips already attenuating at onset. The sample contains 80 placements, with nominal +9 dB foregrounds and the earlier development background selection.

| Earlier development measure | r3 | r4 | Candidate B | B + 2-window `other` confirmation |
|---|---:|---:|---:|---:|
| Strict mixed endpoints | 39/80 | 33/80 | 40/80 | 37/80 |
| Strict endpoints within 150 ms | 2/80 | 1/80 | 8/80 | 8/80 |
| Pooled time at target during foreground | 17.40% | 15.70% | 20.54% | 20.25% |
| All starts on 40 minutes, guard ON | 31 | 5 | 7 | 7 |
| Starts per 10 min, guard ON | 7.75 | 1.25 | 1.75 | 1.75 |
| All starts on 40 minutes, guard OFF | 7 | 3 | 3 | 3 |

The r4 ON first commands comprised two guard starts and one classifier start each for baby cry, scream and glass break. Candidate B had four guard starts plus the same three classifier starts. The OFF runs had the same three classifier starts with both engines. Causes were captured from the command responsible for each actual downward crossing. The earlier negatives carried genre designations. The r5 natural-scene requirement needs independent time-bounded truth for incidental targets. [Strict endpoints, first reasons and per-file rows](preview-development.json)

## Fresh isolated development positives

All selected files in the four A2 and four A4 classes are represented below. YAMNet scores and Med boundaries are identical across the engines. The pooled A4 denominator is 74 clips. The five distinct classes in the table contain 94 clips in total.

| Class | Raw classifier hits | r4 → candidate B endpoint clips | r4 → candidate B all-clip median |
|---|---:|---:|---:|
| Scream | 19/20 | 18 → 18 | 277.5 → 277.5 ms |
| Gunshot | 16/17 | 16 → 16 | 45 → 40 ms |
| Explosion | 14/18 | 16 → 16 | 55 → 48.5 ms |
| Chewing | 18/20 | 18 → 18 | 924 → 924 ms |
| Glass break | 18/19 | 18 → 18 | 173 → 144 ms |

The all-clip pooled transient median was 210.5 ms on r3, 183 ms on r4 and **155 ms on B**. R4 had 33/74 within 150 ms and B had 37/74. Both reached the endpoint during 68/74 foregrounds. The fresh isolated comparison reads the pinned positive source cache. [Per-file scores and timing](preview-development.json)

## Guard sensitivity to playback and capture conditions

The following paired checks hold the 16 kHz classifier scores and original arrivals fixed and transform the audio only for the native-rate acoustic guard. The original sources are the same earlier 40 minutes and 80 placements. The higher-rate cases use FFmpeg resampling. The amplitude cases include hard clipping at ±1 when applicable.

| Guard input | r4 → B starts in 40 min | r4 → B strict mixed endpoints | r4 → B strict within 150 ms |
|---|---:|---:|---:|
| 16 kHz, original gain | 5 → 7 | 33 → 40 | 1 → 8 |
| 44.1 kHz, original gain | 5 → 7 | 33 → 41 | 1 → 9 |
| 48 kHz, original gain | 5 → 8 | 33 → 41 | 1 → 9 |
| 16 kHz, 0.5× amplitude | 4 → 5 | 32 → 39 | 0 → 6 |
| 16 kHz, 2× amplitude | 9 → 18 | 32 → 40 | 0 → 8 |

At twice the amplitude, 236,673 of 48,116,731 samples clipped (0.492%). Candidate B produced 4.5 starts per 10 minutes on these earlier negatives. This high-level stress case and the 155 ms new isolated A4 remain material limitations. For natural A3 and fresh source-disjoint background coverage use the independent blind-review protocol. [Rate and amplitude results](previous-dev-transport.json)

## Candidate C

C's 5 ms attack and contextual guard and classifier checks were pinned after the B development measurement. The portable implementation reproduced the selected trial. It reached the predeclared **150 ms** all-clip median on 74 fresh isolated transients. It reached 68/74 during the foreground and 37/74 within 150 ms. All eight raw classifier class counts matched r4 and B on the full 149 isolated positives. The additional classes outside the preceding table were dog bark 18/20, siren 11/15 and baby cry 20/20. [Selection, parameters and registration digest](precision-selection.md) · [Production-path replay](preview-development.json)

| Development measure | r4 | B | C |
|---|---:|---:|---:|
| Acoustic guard starts on the earlier 40 minutes, ON | 2 | 4 | 4 |
| Classifier starts on the earlier 40 minutes, ON | 3 | 3 | 1 |
| Total starts, ON / OFF | 5 / 3 | 7 / 3 | 5 / 1 |
| Strict mixed endpoints / within 150 ms out of 80 | 33 / 1 | 40 / 8 | 39 / 10 |
| Mixed foreground time at the target | 15.70% | 20.54% | 21.52% |
| New isolated A4 | 183 ms | 155 ms | 150 ms |

The sole C classifier start in both guard modes was baby cry. C had the same number of total ON starts as r4, with two more guard starts and two fewer classifier starts. Its 39 strict mixed endpoints equal the r3 count, with eight r3 hits lost and eight different recordings gained. C had 11/20 strict scream hits, 8/20 gunshots, 7/20 explosions and 13/20 glass breaks. On the original isolated positives, its scream median rose from r4's 277.5 ms to 407.5 ms, and its physical baby-cry endpoints went from 20/20 to 19/20. Gunshot, explosion and glass-break medians fell from 45, 55 and 173 ms to 35, 43.5 and 129 ms.

| Native guard input | C starts on the earlier 40 min | C strict mixed hits / within 150 ms |
|---|---:|---:|
| 16 kHz original gain | 5 | 39 / 10 |
| 44.1 kHz original gain | 5 | 39 / 11 |
| 48 kHz original gain | 5 | 39 / 10 |
| 16 kHz, 0.5× amplitude | 3 | 33 / 6 |
| 16 kHz, 2× amplitude with hard clipping | 24 | 37 / 9 |

At double amplitude the 24 C starts comprised 23 acoustic guards and one classifier. This is 6.0 starts per 10 minutes, compared with B's 4.5 and r4's 2.25 under the same fixed-score stress. The original-gain, new-isolated and earlier-development-mix outcomes do not qualify the required new natural-scene release gate. [Paired transport results and causes](previous-dev-transport.json)
