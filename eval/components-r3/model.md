# Onset diagnosis and repaired impact model

On newly generated development inputs, the 0.8.1.0 model frequently treated the first sound after silence as an impact. Replacing its three-impact head reduced severe acoustic interventions on 160 unselected examples from 151 to 10. Retaining separation of several concurrent sources remains a release blocker in this experiment. [Study and selection rules](model-protocol.md) · [Per-scene results](development.json)

## What caused the erroneous reductions

An independent counterfactual used the exact same following speech or music PCM. Only the preceding audio changed: digital silence or an unrelated speech/music excerpt extending up to the first nonzero sample. The mask from each mixed input was applied to the same isolated reference, excluding the conditioning audio from its measured level. On 32 speech examples, preceding silence produced median −16.48 dB over the first 20 ms, compared with −0.05 dB after audio. On 32 music examples the medians were −16.48 dB and −0.007 dB. The 15% gain setting itself corresponds to −16.48 dB. The old model had effectively assigned most of the onset to the selected effects after silence. [Paired measurements and diagnostic method](context-diagnosis.json)

On 96 trials per stratum from the 0.8.1 training generator, the first 25 ms were below −75 dBFS on 88 gunfire and 87 explosion solo examples, versus one bed-only and zero unrelated examples. Silence provided a strong shortcut to the class label. A genuinely running worklet also has a steady-state response to silent input due to learned biases. In the independent comparison, priming the same model with 40 additional silent frames raised erroneous sustained onset reductions from 101 to 151 out of 160. The magnitude of the paired context intervention is directly measured. The training imbalance is evidence for why the model learned this behavior.

## Training and model choice

Use the original 275 training and 50 author-disjoint validation entries. No previous Chrome or protected release waveform was used. Ten newly reserved recordings and credited authors were added to the excluded identity set before loading the corpus. Speech/music-only starts, unrelated recorded target classes and tonal interface distractors now have leading gaps, absolute levels and fade times drawn from the same distributions as positive starts. Single quiet examples and simultaneous events over existing and starting beds are included. Digital silence and low recording levels occur in both positive and negative training examples. Each new fit used the same 11,500 mixtures and 2,350 updates.

Two architectures were compared: an improved binary phase head and a competing per-class gunfire/explosion/fragment head. Model fitting explicitly covered a cold state plus states primed with 12 and 40 silent feature frames. The latter head supplies three band logits and five learned coefficients for causal local magnitude and phase features. The relative logits divide predicted impact energy between the three individual controls. The other six groups retain their shares in the residual. One quantized competitive head at offset 0, temperature 4.5 and non-impact penalty 1.25 was selected over 32 candidate settings. The optional coherence/history logit penalties were not selected. Runtime remains 512 analysis samples at 48 kHz, 256-sample hop, with no added future frames. Weights SHA-256 `3cbe6890ffbded3e37ad13a54e75d671d1783fa23c743c9cbd77dc86d437d164`.

## Independent development measurements

Each of the 12 strata had 32 validation mixtures at seed 9410105. A severe onset dip requires at least two consecutive active frames with 6 dB or more attenuation in the first 160 ms. The first-20-ms-only error count fell from 159/160 to 8/160. Three speech starts, one music start and six unrelated foreground starts still had a severe dip. Neither the 32 tonal interface examples nor the 32 continuous clean beds had a severe dip. The median speech and music onset changes were −0.01 dB and −0.03 dB. These are counts across deliberately constructed short starts, not a rate per hour.

| Three impact levels at 15% | 0.8.1 first 20 ms | 0.8.2 first 20 ms | 0.8.2 whole target | 0.8.2 concurrent bed |
|---|---:|---:|---:|---:|
| Quiet gunfire | −16.48 dB | −11.51 dB | −11.51 dB | 0.00 dB |
| Quiet explosion | −16.48 dB | −6.09 dB | −8.76 dB | 0.00 dB |
| Gunfire over a bed | −16.46 dB | −4.84 dB | −6.64 dB | −1.31 dB |
| Explosion over a bed | −16.47 dB | −2.42 dB | −1.51 dB | −0.20 dB |
| All three effects over a bed | −16.46 dB | −3.94 dB | −10.78 dB | −3.38 dB |
| All three effects and bed start together | −16.48 dB | −6.37 dB | −10.32 dB | −5.03 dB |

Counting first and whole target success separately and requiring concurrent bed loss ≤1 dB in each case, the model retained 118/147 of the prior count in quiet strata and 12/16 in overlapping strata. These are counts on paired scenes, not the number of identical prior successes retained. The development retention floors were 75% and 65%. The lower sensitivity means several true onsets are still missed. At mute, no overlapping case reached −40 dB over both the onset and the full event with the bed preserved.

On three-effect mixtures with only one selector at 15%, gunfire-only changed median gunfire by −2.46 dB and unselected explosion by −1.57 dB. Explosion-only changed explosion by −4.71 dB and unselected gunfire by −3.05 dB. Fragment-only changed synthetic fragments by −11.11 dB and unselected gunfire/explosion by −0.22/−0.10 dB. This remains partial separation. The portable regression checks independently calculated signed stereo samples, source-control combinations and the first 20 ms of a waveform following 24,576 silent samples. All five engine tests passed.

Reproduce from repository root using `python tools/eval/train_component_r3.py`, `python tools/eval/score_component_r3.py`, `python tools/eval/component_r3_context.py`, then `python tools/eval/component_r3_parity.py` and `pnpm exec vitest run packages/engine/test/component-separator.test.ts`. The [per-recording source ledger](../component-preview/training-sources.json) documents the input recordings. Source-isolated training fragments are synthesized; no field-recorded fragment-performance claim follows from this development set.

## The other six sliders

After freezing both models, 96 additional development mixtures were generated with separate target, bed and occasional distractor stems. Only the named source was set to 15%. The table gives whole-event medians over 16 examples per row. The controls have a measurable effect, but most selected sources remain audible. Across these 96 cases at 0% none met a −40 dB onset and whole-event reduction with background within ±1 dB. This development comparison supplies no independent release-set recall figure. [Each source and co-occurring distractor](other-selectors.json) · [Reproduce](../../tools/eval/component_r3_other_classes.py)

| Selected sound | 0.8.1 target | 0.8.2 target | 0.8.2 bed | 0.8.2 joint ≥6 dB and bed ±1 dB |
|---|---:|---:|---:|---:|
| Breaking glass | −0.71 dB | −2.28 dB | −0.45 dB | 1/16 |
| Dog bark | −0.11 dB | −0.25 dB | −0.06 dB | 0/16 |
| Scream | −0.42 dB | −0.64 dB | −0.13 dB | 1/16 |
| Chewing | −0.97 dB | −0.97 dB | −0.27 dB | 0/16 |
| Siren | −0.10 dB | −0.07 dB | −0.13 dB | 0/16 |
| Baby cry | −0.14 dB | −0.20 dB | −0.07 dB | 0/16 |
