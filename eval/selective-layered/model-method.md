# Contextual gunfire mask · development and selection

The renderer keeps a delay-aligned stereo dry signal. At each frequency it estimates the fraction attributable to the gunfire foreground, multiplies the original complex spectrum by that estimate, and overlaps successive windows. The user's requested change is added to the dry channels. The two channels have independent estimator history. Four later magnitude frames provide context for determining whether an attack interrupts continuing speech or music. At 48 kHz the 1,024-sample window, four 512-sample hops and 120-sample peak-protection buffer total **3,192 samples, or 66.50 ms**. This is the internal signal delay.

The v2 network already randomized training-window durations to approximate 48/44.1 kHz processing. Its per-frame confidence ramp could suppress the entire estimated spectrum, and all bins above the supervised 8 kHz band reused the same last-bin probability. V3 predicts an individual logit for each of 129 frequency bins. An embedding of absolute and frame-normalized magnitudes feeds two temporal context layers and a direct projection from all three representations. Its receptive field spans 40 past hops and four later hops. Native frequencies are mapped onto the training grid and back. Between 8 and 9 kHz the renderer crosses into the mean estimate from 6–8 kHz; higher frequencies use this extrapolation. All training recordings originate at 16 kHz in this corpus. Actual high-band stems in the independent Chrome fixtures are important for evaluating that limitation.

## Source and optimization

The complete author, original URL, terms, working-file digest and source partition per real recording are in the [frozen earlier-development roster](../selective/gunshot-training.json). Its SHA-256 at training was `2036f574ff5c597bd3c9b1eab9aaf151b6a8405475ab2d24e1f59c58e6f9c530`. Use the 23 firearm, 12 bed and 128 other-sound files in its training partition. The reserved authors provide six firearms, four bed excerpts and 32 other sounds. Source PCM hashes are checked before reading. R5 supplemental, Red Eclipse, demo gunshot, private capture, linked dog video and release holdout audio are outside training and model selection. The [bundled notice](../../packages/engine/assets/GUNSHOT-MASK-NOTICE.txt) includes attribution and modifications.

- Construct controlled mixtures from distinct foreground and background stems. A foreground can combine a recorded or generated report, random-pitch and level jitter, a low blast tail, metallic impacts and echoes at different delays. Backgrounds include overlapping recorded voices, existing music, newly generated melody/percussion and unrelated occasional blasts or impacts. Fixtures define which effects belong to the shot. In natural recordings that relationship can be ambiguous.
- The first 9,600 training mixtures and 640 validation mixtures used seed 612170 and its successor. Select the minimum earlier-author validation objective over 30 epochs (epoch 26). Train on power-ratio labels from the two isolated components with higher weights on audible frequency bins. Matrices use one int8 scale per output row. [First training history](training.json)
- The first model met the earlier mixed-background selection limits at logit bias 2.4 but reduced the established synthetic snare regression by **3.057 dB** at requested mute. Reject it because the existing maximum tolerated loss is 1 dB. Continue from its quantized weights with **5,760 newly generated mixtures**, emphasizing repeated independently struck noise percussion with tonal or recorded beds. A portion also contains real gunfire. With seed 622071, select the minimum validation objective across 18 epochs on a separate 640 mixtures (epoch 17). The final estimate changes the same snare regression by **−0.000002 dB**. This is one procedural negative example. [First native calibration](first-pass-calibration.json) · [Refinement history](training-refinement.json) · [Regression test](../../packages/engine/test/selective-gunshot.test.ts)
- For the refined model, compare the six declared per-bin logit biases, with and without a fixed rule protecting narrow frequency ridges that persist on both sides of a frame. Rank configs using the predeclared ≤1 dB absolute mixed-bed median and ≤5% clean-frame movement limits, then prefer stronger target attenuation. **Selected offset 2.4 with the learned mask alone.** The ridge helper remains in the offline comparison. All candidate results and case counts are available. [Selection criteria](decision.md) · [Every calibration candidate](earlier-dev-calibration.json)

## Earlier-development native-rate results

Native 48 kHz replay used the six reserved firearm works, four reserved real bed excerpts and the controlled generator. The 128 pairs alternate report-only or compound-foreground synthesis; some "report-only" examples still carry the original firearm recording's own tail. These are 128 different compositions using six real firearm source works plus generated shots. Only the four complete natural bed excerpts contribute the 400 seconds of clean-background controls. An incidental sound within a source-labelled bed has not been independently adjudicated. The estimates below are pre final headroom mixing. Actual browser recordings include headroom management.

| Requested 15% and scope | v2 target / bed | v3 target / bed | v3 ≥6 dB target attenuation |
|---|---:|---:|---:|
| 128 mixed pairs, per-pair medians | −0.49 / −0.15 dB | −2.51 / −0.73 dB | 18/128 |
| 64 with linked secondary effects | See calibration rows | −2.40 / −0.63 dB | 6/64 |
| 64 without generated linked blast/impact layers | See calibration rows | −2.92 / −0.74 dB | 12/64 |

At 15%, the bed stayed within 1 dB in 80/128 pairs. In real background alone 121 of 39,853 audible 10 ms frames changed by more than 3 dB (0.304%). At 200%, median pre-headroom projections moved **+2.25 dB target, +0.78 dB bed**. In the frozen 15% waveform comparison the median squared error to the ideal remix changed by **−2.69 dB relative to dry**, versus −0.41 dB for v2. Median residual after jointly fitting the two true stems rose from −11.07 to −9.75 dB relative to the bed, so some distortion increased alongside stronger removal. [Per-case waveform errors](earlier-dev-waveform.json)

## Reproduce from the repository root

Training used a local RTX 3060 and installed PyTorch/SciPy/NumPy. A fresh training run overwrites candidate weight and attribution files. For a read-only comparison use the frozen-model waveform check below; it writes its diagnostic JSON. GPU training determinism across platforms is unverified. The extension uses the committed weights and a separate deterministic ZIP build.

```sh
python tools/eval/train-layered-gunshot.py
python tools/eval/calibrate-layered-gunshot.py
python tools/eval/train-layered-gunshot.py --refine-percussion
python tools/eval/calibrate-layered-gunshot.py --compare-ridges
python tools/eval/calibrate-layered-gunshot.py --frozen-waveform
python tools/eval/calibrate-layered-gunshot.py --parity-only
pnpm exec vitest run packages/engine/test/selective-gunshot.test.ts
```

Model SHA-256 `dc7f8a2d556dc7a3b57fa79d41ec52fbb41b0bac7edefe99cca3451919b84620`. Independent Python/TypeScript numerical vectors exercise active estimated masks at both 16 kHz and 48 kHz. [Portable runtime](../../packages/engine/src/layered-gunshot-net.ts) · [Golden vectors](../../packages/engine/test/selective/layered-mask-parity.json)
