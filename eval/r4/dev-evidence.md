# r4 development gate

On the locked new development set, r4 reduced false ducks from **31 to 5 in 40 minutes** with the guard on. The all-clip transient median moved from **143.5 to 96.5 ms**. All 160 raw classifier decisions matched r3. Every original positive that reached the 0.20 endpoint on r3 also reached it on r4. One additional explosion reached it. In the separate active-background stress test, six fewer clips reached the endpoint.

## Attribution before selection

The first full measurement used the committed r3 engine and detector at `c3b288156f81e3fca91d8dbd734eced6dc8fc0d8`. Each native window stream and its measured serial delivery times were reused throughout development. The manifest contains 20 positives per class and two 100-second excerpts from each of 12 negative works across six genres. All-rule negative episodes begin when the physical gain falls below 0.95 following recovery. The 5 ms envelope replay also recorded attenuated time and longest uninterrupted attenuation. An episode's first command determines its cause. [Baseline per-file traces, scores, neighboring windows and acoustic features](dev-diagnosis.json)

| Initial cause | r3 episodes | r4 episodes |
|---|---:|---:|
| Low-frequency impact | 23 | 1 |
| Bright onset | 1 | 1 |
| Scream classifier | 3 | 1 |
| Baby cry classifier | 2 | 1 |
| Dog bark classifier | 1 | 0 |
| Glass break classifier | 1 | 1 |

Sixteen of the 23 r3 impact episodes occurred in two excerpts of one lecture. Five occurred in a folk-music work and two in vlogs. All but a music onset at 80 ms had a preceding Speech/Music result. The one lecture's 16 episodes cleared the existing extra 6 dB requirement. Its band levels ranged from roughly −14 to −11 dBFS and its band rises were approximately 18–26 dB. The remaining classifier episodes included short near-cutoff runs. Two scream windows peaked at 0.0586 in a talk and a single dog-bark window reached 0.1992 in a vlog.

## Selection and paired results

The impact arm now requires simultaneous evidence from broadband or upper-band energy as well as a low-frequency onset. It can admit a quieter bass impact (−18 dBFS floor) when corroborated. The full production criteria are in the [portable engine contract](../../packages/engine/README.md). An initial acoustic opportunity screen considered 1,800 combinations on the development set. The shortlist was replayed with the complete gain envelope, the original bright guard and classifier decisions. [Acoustic screening data](dev-acoustic-screen.json) · [Full replay comparisons](dev-search.json)

With the selected guard, leaving classifier admission immediate gave 9 episodes in 40 minutes. For weak Speech/Music-conflicted hits, two, three and five adjacent windows gave 8, 6 and 5 episodes respectively at the same immediate strong-score margin of +0.20. All three produced the same A4 median, timely count and per-class endpoint counts. These variants also had the same development siren median of 1,319.5 ms, compared with 848 ms in r3. Applying five-window confirmation to every top family reduced false ducks further but lost foreground endpoints for chewing, baby cry and other classes. The shipped rule preserves immediate admission for the `other` family. The YAMNet model, 15,600-sample window, 1,600-sample hop and eight Med thresholds remain fixed.

| Measure | Pinned r3 | Selected r4 |
|---|---:|---:|
| A3 ON | 31 / 40 min = 7.75 per 10 min | 5 / 40 min = 1.25 per 10 min |
| A3 OFF | 7 / 40 min = 1.75 per 10 min | 3 / 40 min = 0.75 per 10 min |
| Negative time below 0.95, ON | 57,810 ms (2.409%) | 9,695 ms (0.404%) |
| Longest continuous attenuation, ON | 4,415 ms | 3,815 ms |
| A4 all-clip median | 143.5 ms | 96.5 ms |
| A4 within 150 ms / reached | 42 / 78 of 80 | 49 / 79 of 80 |
| Gunshot / explosion all-clip medians | 62.5 / 130.5 ms | 39 / 76 ms |
| Scream / glass break all-clip medians | 183.5 / 95.5 ms | 190 / 95.5 ms |
| A5 all-clip median | 668.5 ms | 708 ms |
| Mean overrun | 979.01 ms (152 observed) | 978.07 ms (153 observed) |

| Class | Raw detected, both engines | In-event gain ≤0.20, r3 → r4 |
|---|---:|---:|
| Scream | 20/20 | 20 → 20 |
| Gunshot | 20/20 | 20 → 20 |
| Explosion | 17/20 | 18 → 19 |
| Chewing | 18/20 | 17 → 17 |
| Dog bark | 20/20 | 20 → 20 |
| Siren | 17/20 | 17 → 17 |
| Baby cry | 20/20 | 20 → 20 |
| Glass break | 20/20 | 20 → 20 |

The r4 output binds its label digest and engine source digest to the actual configuration. Each paired row includes gains, losses, timing changes and continuous time at the target. [Machine-readable development result](dev-results.json)

## Active-background limitation

The separate development stress comparison placed all 80 transient positives on active development negatives at nominal +9 dB. Pinned r3 reached the endpoint on 40/80 and reached it within 150 ms on 3/80. Selected r4 reached it on 34/80 and within 150 ms on 2/80. The all-clip median was infinite for both. Event time at or below 0.20 fell from 17.40% to 15.70%. Each engine already had one clip at the endpoint at labeled onset. [Mixture construction, per-file endpoint and time at target](dev-stress.json)

Disabling contextual confirmation with the r4 acoustic guard restored four endpoints. Using the old acoustic guard with r4 confirmation restored two. Shortening confirmation to two or three windows restored none of the six. One additional causal probe admitted weak evidence immediately when both broadband and upper-band levels rose at least 12 dB in the newer half of the scored window, at broadband RMS ≥−24 dBFS. This achieved the same 34/80 mixed endpoints, 2/80 timely and 5/40 min clean false ducks. The probe was discarded. This comparison used development recordings only. [Mechanism comparison](dev-stress-mechanism.json) · [Confirmation durations](dev-stress-confirmation.json) · [Additional probe](dev-anchor.json)
