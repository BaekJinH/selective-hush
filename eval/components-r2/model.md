# 0.8.1 development model

The new estimator recovers much more of a quiet first burst when all three effects are selected. On 128 overlapping development mixtures, 40 passed a 6 dB first-20-ms reduction with the concurrent bed within ±1 dB. The 0.8.0.1 baseline passed 29. Whole-event passes increased from 29 to 38 in these same cases. The 0% control did not achieve a 40 dB reduction from onset through the whole event in any of the overlapping scenes.

## Diagnosing the old pipeline

The old gunfire and explosion generator cropped each source randomly 1–14 ms before peak amplitude. On the 63 training files in each class, 29 gunfire and 29 explosion examples had a backtracked energy onset more than 14 ms before the peak. Cropping at the interval midpoint of 7.5 ms discarded more than 5% of event energy for 22 gunfire and 21 explosion sources. The 90th-percentile loss was 24.20% and 27.80%, respectively. This measures a mismatch between two training-data trims; the backtracked onset has no human timestamp. Development also previously began every mixture with a peak-normalized speech, music or percussion bed, even when testing quiet targets. [Training-source audit](training-onsets.json) · [Previous model](../component-preview/model.md)

The new generator backtracks through the original energy envelope for up to 260 ms, then takes the event through the post-peak decay. It varies the source level, speed and low-pass cutoff, includes quiet sources with silent or very low beds, and combines different background excerpts under the foregrounds. Fragment examples remain synthesized. The first nine-class model and all its output groups remain available.

## Architecture and candidate choice

The 512-point analysis window advances in 256-sample hops. The new impact estimator adds a past-only per-bin phase-advance comparison. Three consecutive spectral frames reveal whether a partial's phase progression and amplitude are persisting. A magnitude-weighted persistence feature per band feeds its first layer. Five local features refine each bin estimate: two envelope rises, magnitude relative to neighbors, phase-advance correlation and amplitude persistence. The nine-class model uses its existing features. Positive evidence for another selected or unselected non-impact class reduces the estimated impact share. Conditional gunfire/explosion/fragment weights from the nine-class model distribute that share among independently adjustable controls. No additional future audio is buffered. The output delay at 48 kHz is 512 samples (10.67 ms).

Two independent heads trained on 6,800 new mixtures and 1,950 updates each. One used magnitude alone and the other included phase progression. An initially stronger phase head reduced quiet explosions by 13.8 dB over the event but also reduced unrelated target sounds by 2.9 dB at the least aggressive initial offset 1.0. A third candidate used explicit three-class competition, 9,500 mixtures and 2,700 updates. Its corpus included more isolated non-targets, sudden speech/music edits and simultaneous unrelated foregrounds. The best admissible competitive candidate scored 102 joint early/whole successes across the six positive strata, versus 162 for the selected model; uneven gains on isolated and mixed scenes remain visible in the table. The final model uses a 1.3 logit offset, temperature 3, and a 1.25 weight on the non-impact evidence. The original coarse fragment override was disabled. All three architectures and all 61 settings were compared on author-held-out development data. [Selection and complete per-case results](development.json) · [Ranking and scope](model-protocol.md)

## Paired development results

Each row uses 32 clips. All three foreground gains are set to 15%. The first 20 ms start when the isolated target exceeds 1.5% of its own peak. Changes in the background are measured over active target intervals. The two quiet strata include silent beds, so a median zero for their background is not an overlap-preservation test. The 0% results in the last column count scenes meeting both early and whole −40 dB with the bed within ±1 dB.

| Stratum | First 20 ms, 0.8 → 0.8.1 | Whole event, 0.8 → 0.8.1 | Concurrent bed, 0.8.1 | Joint first / whole successes, 0.8.1 at 15% | Near-mute successes at 0% |
|---|---:|---:|---:|---:|---:|
| Quiet gunfire | −2.16 → −16.48 dB | −2.02 → −15.24 dB | 0.00 dB | 23 / 22 | 2/32 |
| Quiet explosion | −0.38 → −16.48 dB | −0.39 → −11.29 dB | 0.00 dB | 22 / 17 | 2/32 |
| Gunfire with bed | −1.00 → −5.31 dB | −1.27 → −3.00 dB | −0.48 dB | 6 / 3 | 0/32 |
| Explosion with bed | −0.65 → −3.02 dB | −0.76 → −2.56 dB | −0.38 dB | 4 / 1 | 0/32 |
| Synthesized fragment with bed | −10.95 → −13.62 dB | −11.61 → −13.38 dB | −0.16 dB | 27 / 29 | 0/32 |
| Three effects with bed | −0.53 → −3.48 dB | −4.11 → −6.94 dB | −1.15 dB | 3 / 5 | 0/32 |

The 32 bed-only control scenes changed by a median −0.01 dB. The 32 unrelated foreground controls changed by −0.88 dB and their beds by −0.08 dB. For three effects over a bed at mute, the new model reached median −3.99 dB over the first 20 ms and −7.92 dB over the event, with the concurrent bed at −1.30 dB. These RMS values describe stem attenuation. They do not measure false-duck starts per ten minutes or listening preference.

### Individual controls

When just the named class is set to 15%, the median whole-event changes in the single-effect-plus-bed strata are gunfire −0.88 dB, explosion −1.80 dB and synthesized fragments −13.06 dB. In the compound stratum, gunfire alone selected changed the gunfire stem by −1.19 dB and the unselected explosion by −1.08 dB. Explosion alone selected changed explosion by −1.39 dB and unselected gunfire by −1.46 dB. Fragment alone selected changed the fragment by −11.50 dB and the unselected gunfire/explosion by −0.14/−0.10 dB. The estimates still confuse individual gunfire and explosion stems. The grouped results above should not be used as a substitute for individual-control performance. All individual masks are applied to the same mixture, then measured on its known constituent stems. [Paired source rows](development.json)

## Reproduction

Use the [existing 275-train / 50-validation recording ledger](../component-preview/training-sources.json). All new Chrome IDs and authors are excluded explicitly before audio access, in addition to the previous eight exclusions. No external model, network or additional licensed recording entered this training pass. The neural weights used in the ZIP have SHA-256 `05fdbc6aaed363aa7f1cf2055a9b63c2e9e0e950c1706fb3bec1878092613118`. Training uses PyTorch on the local RTX 3060. Packed row-wise int8 weights supply the independent stereo golden; it passed the engine tests alongside unity, block and residual masking cases.

```powershell
python tools/eval/component_r2_onsets.py
python tools/eval/train_component_r2.py prepare
python tools/eval/train_component_r2.py magnitude
python tools/eval/train_component_r2.py phase
python tools/eval/train_component_competition.py
python tools/eval/score_component_r2.py magnitude phase competition --export
python tools/eval/component_r2_parity.py
pnpm exec vitest run packages/engine/test/component-separator.test.ts
```
