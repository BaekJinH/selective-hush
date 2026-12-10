# r3 development measurements

The pinned r2 engine replay identified a missing acoustic trigger on bass-heavy impacts. Only three of ten gunshots and zero of ten explosions qualified for the bright onset guard in the first 105 ms. With the 15 ms attack, the gain then needed another 45 ms on the 5 ms evaluation clock. The first available classifier commands and the measured endpoint for each clip are in the [r2 diagnosis](dev-diagnosis.md).

## Guard and gain comparisons

These rows use the same 40 original transient positives and 24 minutes of development negatives. A4 measures time from the annotated foreground onset to gain ≤0.20 within the foreground. A clip that misses the endpoint counts as infinity in the all-clip median.

| Development setting | Gunshot median | Explosion median | Pooled A4 | Reached / within 150 ms | All-rules A3 ON | Negative time with gain <0.95 |
|---|---:|---:|---:|---:|---:|---:|
| r2 | 260 ms | 307 ms | 211 ms | 35 / 11 of 40 | 2 episodes, 0.83/10 min | 0.270%, worst clip 3.242% |
| 7 ms transient attack alone | 235 ms | 282 ms | 186 ms | 35 / 15 of 40 | 2 episodes, 0.83/10 min | 0.270%, worst clip 3.242% |
| 7 ms and impact guard | 37.5 ms | 34 ms | 111 ms | 37 / 24 of 40 | 3 episodes, 1.25/10 min | 0.459%, worst clip 4.542% |

With the final guard enabled, scream reached a 190 ms median and glass break reached 61 ms. The guard-OFF negative replay produced zero episodes. On the original positives the locked classifier identified 10/10 screams, 9/10 gunshots, 8/10 explosions and 9/10 chewing recordings. The guard can reach the endpoint without a correct classifier prediction, which is why the explosion endpoint count of 10/10 exceeds the explosion classifier count. [Full class results and per-file timing](dev-results.json)

The grid compared six low-band level floors with six contrast thresholds. Twenty-one of 36 pairs met all three clean timing objectives, A3 ≤2/10 min and total negative duty ≤1%. The selection procedure preferred at most three incidents on the 24 minutes when feasible and then prioritized the number of original and mixed clips reaching the endpoint within 150 ms. The selected −14 dBFS absolute level and 12 dB contrast gave the best joint ranking. The minimum mixed median across these 21 feasible pairs was 706.5 ms. [Grid, ranking inputs and bed provenance](dev-search.json) · [Scoring implementation](../../tools/eval/r3-dev-fit.mjs)

## Active-background stress test

Each of the 40 transient positives was added to one active bed from the development negatives. The 40 deterministic pairings used all 24 beds. For each pairing the generator first found a non-silent second preceding the labeled foreground (source RMS ≥0.004). It scaled the bed to put that second 9 dB below the 90th percentile of the foreground's first 100 ms of 10 ms RMS frames, then applied a common divisor if needed to avoid clipping. The resulting pre-onset bed RMS ranged from −58.11 to −14.47 dBFS. The 9 dB reference describes the placement, not a constant SNR throughout the event. The generator records both files, offsets, gains and the resulting PCM-file hash. [Mix procedure](../../tools/eval/r3-dev-mix.py) · [Source records](dev-search.json)

| Active-bed replay | Median over 40 | Endpoint reached | Within 150 ms |
|---|---:|---:|---:|
| r2 | 945 ms | 23/40 | 2/40 |
| Attack alone | 920 ms | 23/40 | 3/40 |
| Selected r3 | 706.5 ms | 26/40 | 7/40 |

Only two of ten mixed gunshots reached the endpoint at all, so their all-clip median is infinite. Six of ten mixed explosions reached it, with an all-clip median of 548.5 ms. The pooled median therefore does not establish fast suppression on active backgrounds. These familiar development recordings also cannot independently establish how the guard generalizes.

Two further screens estimated what a second trigger could add. One evaluated 1,440 combinations of local band rise, absolute level, crest factor, high-frequency share, peak level and a Speech/Music veto. None improved the mixed within-150-ms count while adding at most one negative incident. A second screen tried 768 combinations of an acoustic onset and a recently delivered subthreshold YAMNet score. With zero additional negative incidents the best mixed median was 640 ms and eight of 40 were timely. Allowing one additional incident gave a best median of 597.5 ms and seven timely clips. The largest timely count across that larger budget was eight. This modest change and the additional classifier-trigger behavior led to retaining the single new impact guard.

These last screens estimate added opportunities by applying a 20 ms attack delay, merging negative opportunities within 1100 ms and ignoring opportunities within 80 ms of an existing downward command. The measured A3 figures above use the complete production envelope and include each transition below 0.95. [Additional candidate grids and screening counts](dev-alternatives.json)
