# Target-only playback experiment

The requested output for a mixture of gunfire `s` and other audio `b` is `b + g*s`. The control acts on an estimate of `s`. A 15% setting describes the requested amplitude of that estimate. It takes separate sources to measure how much gunfire and background actually survived.

## Inputs and comparisons

- Use all 16 feasible gunshot/conversation mixtures in the pre-existing [development assignment](../../fixtures/r5-supplement-mix/assignment.json). One more gunshot in that assignment exceeded every available speech recording. Both original waveforms, the foreground placement, common peak divisor, license and digests are in the [source ledger](../../fixtures/r5-supplement-mix/SOURCES.md). Reconstruct and verify the quantized mixture before processing.
- The repeated-fire example mixes the project's existing synthetic sentence and the CC0 `9mm.mp3` shot from its [listening guide](../../fixtures/SOURCES.md#two-listening-guide-examples). Crop the shot around its first main peak, taper the tail, and repeat every 111 ms in three bursts. The underlying voice runs continuously. Test a voice-only copy as a control. The user's video remains on their PC and supplies no training material or separated reference.
- Run default r5 preview C with only its gunshot rule enabled, guard ON and 15% whole-tab attenuation. Native YAMNet windows enter on their measured availability clocks. Test the selective algorithm from sample zero at estimated target gains of 0, 0.15, 1 and 2, without using event labels for processing. Include unchanged clips in every aggregate.
- For the on-device implementation, remove only the processor's declared fixed delay when comparing samples. Within each foreground interval, fit the output to the known overlapping shot and bed together by least squares. Report the estimated target and bed gains in dB, plus the remaining error relative to the bed. Components absent from the model's reference can land in that residual. A bed coefficient near 0 dB by itself is insufficient to establish intelligibility. Ideal attenuation at the 15% slider setting is −16.48 dB. True mute requires the foreground to disappear.
- The Chromium probe uses the actual extension action, a local development page with known sources, and synchronized taps on the input and the processed output. Keep one gain scale for every downloadable comparison. A standalone model bench, this one repeated stimulus in Chrome, and listening quality on arbitrary videos have different scopes. The r2–r5 release holdouts remain outside the experiment.
- Additional background-only controls use all 15 registered human-source-labelled clean conversations (258.36 seconds), one standalone synthetic voice, and a deterministic kick/snare/harmonic sequence. On conversation-only frames, count audible 10 ms windows and report those that changed by more than 3 dB. Report the separate 3-work music cohort and the earlier-development repeated-waveform prototypes under their own protocols. [Music](music-probe.method.md) · [Repeated gunfire](repeat-method.md)
- The ideal listening comparison comes directly from the known dry stems. In the second half the speech samples are identical before final PCM quantization, and gunfire alone is scaled to 0.15. The actual comparison WAVs use independently captured 100% and 15% outputs at one shared gain *within each pair*. Use the first four seconds of the same scene for both sides and separate them with half a second of silence.

Run from the repository root with the pinned evaluation dependencies installed:

```sh
python tools/eval/r5-supplement-mix.py
python tools/eval/selective-stems.py
node tools/eval/selective-render.mjs
python tools/eval/selective-score.py
node tools/build.mjs --selective-gunshot
python tools/qa/selective_playback.py --browser <chromium-executable>
```
