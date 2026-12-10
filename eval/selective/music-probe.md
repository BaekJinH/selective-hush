# Fixed v2 on overlapping music and gunshots

The nominated v2 reduced the gunshot by **1.31 dB** at the requested 15% level in three music mixes; the simultaneous music fell **0.76 dB** (per-work medians). None of the three gunshots fell by 6 dB. One captured firearm and two designed game effects were mixed with three freshly synthesized rhythmic music beds. These results are a small development stress check. They do not establish performance on recorded songs or games. [Predeclared sources, licensing and procedure](music-probe.method.md) · [Per-case results](music-probe.json)

| Requested target | Median gunshot, dB | Median music, dB | Music within ±1 dB | Music-only 10 ms frames moving >3 dB |
|---|---:|---:|---:|---:|
| 0% | −1.56 | −0.91 | 2/3 | 0/2,400 |
| 15% | −1.31 | −0.76 | 2/3 | 0/2,400 |
| 100% | 0.00 | 0.00 | 3/3 | 0/2,400 |
| 200% | +1.32 | +0.82 | 2/3 | 0/2,400 |

| 15% request | All placements, gunshot / music in dB | Overlapping rapid placements | Separated placements |
|---|---:|---:|---:|
| Actual 9 mm forest recording | −2.95 / −1.33 | −1.79 / −0.71 | −5.57 / −2.25 |
| Red Eclipse rifle | −1.31 / −0.76 | −1.58 / −1.54 | −0.44 / −0.13 |
| Red Eclipse shotgun | −0.06 / −0.02 | −0.08 / −0.03 | 0.00 / 0.00 |

In music alone at 15%, the largest overall level loss was 0.002 dB over an eight-second piece. The paired examples retained nearly all of the shotgun. The 100% output was bit-identical to each delayed dry input after applying the fixed 256-sample alignment. All three pieces used full 16 kHz dual mono. The overlapping examples reuse one shot per work at fixed intervals, so the result reflects three foreground excerpts, not 36 independent shots.

The six inputs were registered before the candidate was nominated. The first preflight identified a stale v1 weight filename and stopped before reserving the run or processing a sample. Binding the hash to the actual esbuild dependency closed the mismatch. The single render then used v2 SHA-256 `56bb1f505ff11a443b7654b99f2c6bfaca2629e47acb68ab84b87a97be1fd9dd`, portable bundle SHA-256 `a11c9cd09f362e5e2880554b661594aad90f1f403c436f9ebe8d3b6f871bb406` and unchanged case manifest SHA-256 `74129181ef2467cf51edea5eca76735cce1ffb420cf4a875186f7e77a4d33ed0`. This diagnostic did not inspect any protected holdout audio or scores and made no post-result model changes.
