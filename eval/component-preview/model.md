# Causal component training and development

The renderer can apply distinct gains to gunfire, explosions, fragment-like sounds, breaking glass, barking, screams, chewing, sirens and infant crying. It estimates each component of each stereo channel. A 0% setting requests removal of the estimate. The mixture still contains the part the model missed.

## Architecture

At 48 kHz the transform spans 512 samples and advances by 256. Each channel uses its own past-only context, including spectrograms aggregated into 52 bands. The two neural networks share each channel’s current input features. The first partitions each band across the nine foreground classes and residual background. The second estimates the combined share of gunfire, explosions and fragments. It predicts how strongly to use each bin’s recent amplitude change, its level above a longer baseline, and its prominence compared with neighboring frequencies. A conservative, sharpened posterior adjusts the total impact share, and conditional allocation keeps the three controls independent. The model’s own fragment assignment has priority in bins where it is confident.

The transform reuses the mixture phase and overlaps sine-windowed frames. The output equals the delayed input minus only the requested estimated components. Built-in shares sum to at most one. Optional local reference masks can consume a fraction of the remaining spectrum. The dry and processed samples stay aligned and unity reproduces the delayed dry samples exactly. No broadband fallback duck or event-classification wait is introduced. One full analysis window gives 10.67 ms of algorithmic delay at 48 kHz. The true tab-to-output delay is measured in Chrome.

## Sources and split

The frozen [source ledger](training-sources.json) contains 275 training recording entries from 183 credited authors and 50 development validation entries from 47 other credited authors. The two sets of normalized author names have zero intersection. All eight author/file exclusions registered by Chrome QA were applied before fitting; two prior development entries were actually removed. Earlier release holdout audio was not used. Aliases and incomplete source credits are outside this identity check.

The training roster contains 63 gunfire recordings, 63 explosions, 22 background entries and six other sound classes. Only two explosion titles explicitly say “howitzer.” One additional explosion title refers to tank fire and two gunfire titles refer to distant tank shots and a cannonball. These are source descriptions. They do not establish performance on a new artillery population. The network also saw real mixed explosion/debris recordings. The separately labeled fragment stems used for fitting and development validation are synthesized bursts of ringing metal and filtered noise. Naturally recorded isolated fragment identification requires independent measurement.

## Development and candidate choice

The initial nine-way model used 4,800 training mixtures and 1,250 updates. The second fitted 10,500 new mixtures over 2,600 updates, adding a causal spectral-rise feature and giving active foreground bands more loss weight. The binary impact group used 7,600 mixtures and 2,100 updates. The group dataset regularly superimposed all three impact components on speech and music. Levels varied across sources, including below-background events. Earlier analytic redistribution of new per-bin energy damaged fragment/background discrimination and was dropped. [Initial fit](training-initial.json) · [Second fit](training-dev.json) · [Rejected detail candidates](detail-development.json)

The final model choice used 32 cases each of gunfire-led, explosion-led, fragment-led and compound mixtures, plus 32 clean and 32 non-impact controls. All gains below describe the **three impact controls selected together**. The first 20 ms start when the isolated target first exceeds 1.5% of its own peak. Whole-event measurements use the source-active interval. Background gain is measured through the same mask on the actual overlapping reference stem. These values are floating-point model selection results on development, with quantized runtime parity checked separately.

| Stratum, requested gain | First 20 ms median | Whole target median | Concurrent bed median | Whole target ≥6 dB and bed ±1 dB |
|---|---:|---:|---:|---:|
| Gunfire-led, 15% | −2.44 dB | −4.40 dB | −0.73 dB | 1/32 |
| Explosion-led, 15% | −0.84 dB | −0.81 dB | −0.17 dB | 0/32 |
| Fragment-led, 15% | −9.97 dB | −11.93 dB | −0.49 dB | 18/32 |
| Compound, 15% | −3.78 dB | −4.76 dB | −0.44 dB | 9/32 |
| Compound, 0% | −4.21 dB | −5.39 dB | −0.49 dB | 10/32 |

In the compound stratum, removing the separate impact estimator gave −6.16 dB target and −1.95 dB bed at 15%, with two joint successes. The selected model gave nine joint successes and less median target attenuation. Across all four foreground strata the chosen model recorded 54 aggregate joint successes when summing whole-event and first-20-ms checks (128 trials for **each** check, with the same mixtures used twice), compared with 27 without the impact estimator. The 12 settings and all selected per-trial measurements are in [joint-development.json](joint-development.json). Regression numbers for the original nine-way model alone describe a different candidate.

## Frozen individual selectors

After the model freeze, all nine selectors were scored independently using the packed weights on the same 24 held-author development cases per class employed by the base-model test. At 15% applied to the estimated class, the following are median changes to the first 20 ms, the whole target and all concurrent unselected components. A joint success requires at least 6 dB of target reduction and unselected energy within ±1 dB.

| Only selected class | First 20 ms | Whole target | All unselected | Joint / 24 |
|---|---:|---:|---:|---:|
| Gunfire | −1.65 | −1.27 | −0.47 | 0 |
| Explosion | −1.39 | −1.15 | −0.17 | 0 |
| Synthetic fragment | −11.56 | −12.54 | −0.39 | 15 |
| Breaking glass | −1.24 | −2.07 | −0.36 | 5 |
| Dog bark | −0.13 | −0.25 | −0.09 | 0 |
| Scream | −0.53 | −0.89 | −0.10 | 0 |
| Chewing | −0.61 | −1.41 | −0.43 | 0 |
| Siren | −0.16 | −0.29 | −0.19 | 0 |
| Infant crying | −0.21 | −0.44 | −0.08 | 0 |

These numbers characterize partial estimates. Most single-source controls do not remove enough real target in this small development set. The [0% and 15% single-selector results](single-selectors.json) retain each mixture and outcome; they did not inform tuning.

## Verification

The packed int8 matrices have independent row scales. Source builds bundle the committed JSON. A separate PyTorch and NumPy implementation decodes those matrices and computes the expectation for a deterministic stereo golden. Vitest checks signed samples and RMS at four simultaneous settings, exact unity across 8–192 kHz, arbitrary in-place block lengths, and complementary custom masks. The [portable cost test](portable-cost.json) measured three eight-second, two-channel runs of the packed model on an i9-10900K. Median elapsed time was 13.71% of simulated playback duration; P99 per 128-sample block ranged from 1.06 to 1.30 ms. Browser capture, custom reference inference, laptop performance and physical device latency have different costs.

The production JSON SHA-256 is `e6cfb5d1604cb27118cd461fcaaeffef36f3b8bf5e27074686fd9a451460d2ca`. The credit notice in the ZIP includes links and licenses for the development recordings. The release gate and native Chrome playback measurements are recorded separately in the main report.

Reproduction starts from the [expanded source roster](../../fixtures/selective-context-dev/sources-expanded.json). From the repository root, run `python tools/eval/train-components.py`, `python tools/eval/refine-component-masks.py`, then `python tools/eval/train-impact-group.py`. The latter writes the final combined JSON. `python tools/eval/component-parity.py` generates the packed-weight golden and `node tools/eval/component-cost.mjs` measures the portable runtime. Exact training bytes can depend on GPU kernels and library versions; the committed production model is the input to the deterministic ZIP build.
