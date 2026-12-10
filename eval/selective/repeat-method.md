# Experimental repeating gunfire arm

The experiment uses only the six earlier-development validation gunshot recordings and the disjoint earlier-development bed recordings in the trained model's input ledger. Repeat each recorded effect at its original pitch to create both a fixed-rate pulse train and a second train with amplitude and timing jitter. Controls include unmodified speech/lecture beds, electronically repeated fragments of spoken audio, recurring synthetic drum and piano-like patterns, and single isolated shots.

Detect a short broadband energy onset in 2 ms steps, match its first 12 ms to two or three earlier detected onsets by normalized, preemphasized sample-level correlation, limit scaled-template gains to 0.25–4, and require gunshot class confidence of at least 0.65 in an independently matched pulse. Switch from the primary target estimate into the waveform template only while the emitted segment remains coherent. Use the same delay and post-UI smoothing as the learned model. Every control runs with the gunshot reducer already armed and at the same 15% gain request.

Promote the separate arm only if earlier-development tests yield median ≥3 dB extra projected target attenuation on repeated gunshots, median absolute background change ≤1 dB, and no more than a 0.25 percentage-point increase in audible control time moving >3 dB. Also report the number of affected fixed and jittered tests, false matches on the repeating distractors, and any change on a single shot. Independent R5 evaluation results and the private screen capture are outside candidate selection.

The onset-triggered version achieved only 0.10 dB of additional median reduction and matched repeated note attacks. A second bounded test on the same earlier-development data excludes an onset with self-correlation above 0.91 at lags of 1–6.75 ms. Once two trusted earlier pulses are correlated, it also searches for a subsequent copy around the predicted recurrence without requiring an independent amplitude-rise trigger. Keep the same promotion criteria and report both attempts. This second pass is development on a known regression set.

**Both attempts were rejected.** The tests used the same 24 rapid-fire pairs (six source shots, fixed or jittered timing, 0 or +9 dB), 12 single-shot pairs, four full natural bed recordings and 12 known repeated distractor controls. The combined median improvement target was 3 dB. No tested release package contains the repeat estimator.

| Earlier-development result at 15% | Onset-triggered | Tracking with note veto |
|---|---:|---:|
| Extra median gun attenuation over the 24 rapid pairs | 0.102 dB | 0.000 dB |
| Median absolute background change | 0.270 dB | 0.270 dB |
| Extra control time with >3 dB movement | +0.659 percentage points | +0.020 percentage points |
| Fixed-rate samples affected / 12 | 9 | 9 |
| Extra median gun attenuation on fixed-rate pairs | 0.597 dB | 1.552 dB |
| Jittered-rate samples affected / 12 | 5 | 3 |
| Extra median gun attenuation on jittered pairs | 0.000 dB | 0.000 dB |
| Single-shot samples affected / 12 | 0 | 0 |
| Repeated synthetic note controls matched / 4 | 4 | 0 |
| Repeated speech controls matched / 4 | 0 | 0 |
| Repeated drum controls matched / 4 | 0 | 0 |

Both attempts occasionally matched events in the four unmodified natural beds. The tracked version introduced nine additional audible 10 ms frames with a level change over 3 dB there. Sample correlation helped for some fixed assets at high SNR. Timing jitter, competing sounds, confidence requirements and ambiguous peaks restricted coverage. The experiments did not inspect the separate R5 mixtures or the user's recording.

[Onset-triggered per-file results](repeat-onset-only.json) · [Tracked per-file results](repeat-earlier-dev.json) · [Offline prototype](../../tools/eval/experimental/repeated-gunshot.ts)

```sh
python tools/eval/selective-repeat-probe.py prepare
node tools/eval/selective-repeat-probe.mjs
python tools/eval/selective-repeat-probe.py score
```
