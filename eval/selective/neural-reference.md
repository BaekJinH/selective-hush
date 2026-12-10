# Offline Waveformer comparison

On 16 real gunshot recordings mixed with independently labelled conversations, the official pretrained extractor reduced the gunshot by **4.20 dB** at the requested 15% setting. The simultaneous conversation fell **1.30 dB**. A fixed mixture-phase mask preserved more of the conversation (−0.83 dB) while yielding almost the same gunshot reduction (−4.30 dB). A 15% gain would reduce the actual target by 16.48 dB. **Neither method reached within 3 dB of that target on any of the 16 mixtures.** [Per-file results and runtime](neural-reference.json) · [Registered mask formula](neural-mask-method.md)

| Requested gunshot level | Direct gunshot / conversation, dB | Masked gunshot / conversation, dB | Conversation within ±1 dB, direct / masked |
|---|---:|---:|---:|
| 0% | −5.21 / −1.55 | −5.35 / −0.99 | 6/16 / 8/16 |
| 15% | −4.20 / −1.30 | −4.30 / −0.83 | 7/16 / 9/16 |
| 100% | 0.00 / 0.00 | 0.00 / 0.00 | 16/16 / 16/16 |
| 150% | +1.77 / +0.68 | +1.80 / +0.45 | 12/16 / 12/16 |
| 200% | +3.23 / +1.31 | +3.28 / +0.88 | 7/16 / 9/16 |

Every input is from the fixed supplemental **development** assignment. We replayed all feasible gunshot pairs, 77.365 s total. The model received the original mixture and one class query, `Gunshot_or_gunfire`; it never received the two reference stems. For each action, output = original + (requested gain − 1) × estimated target. No per-recording tuning, scale normalization, time shift, limiter or event gating was applied. The sample-accurate reference stems, onsets, offsets, background multipliers, mixture and hashes come from the previously registered assignment. We used the 16 kHz mixture as stored and resampled it to and from the model's native 44.1 kHz with SciPy polyphase filters. [Mixture assignment and credits](../../fixtures/r5-supplement-mix/SOURCES.md) · [Benchmark script](../../tools/eval/selective-waveformer-reference.py)

The table reports per-clip medians. Least squares jointly fits the aligned foreground and conversation over the annotated target interval. It measures the part of each reference still present in the output. It can miss audible nonlinear distortion. At 15%, the remaining RMS distortion after fitting both references was −11.61 dB relative to the conversation for the direct estimate and −11.63 dB for the masked estimate. RMS error to the *ideal actual 15% remix* fell 3.09 dB and 3.32 dB respectively compared with leaving the mixture alone. Both methods achieved at least 6 dB gunshot reduction on six recordings. During foreground-free parts of those recordings, the 15% edit changed the output by −33.41 / −36.52 dB RMS relative to the bed (direct / masked). At 200% gain 1,044 / 1,188 samples of 1,237,838 exceeded digital full scale before any playback limiter.

**Timing and scale.** For every recording, the highest normalized correlation with the true target over ±32 ms was at exactly zero samples of shift. Zero-lag correlations ranged from 0.299 to 0.953 (median 0.722). At zero lag the direct estimate contained a median 0.451 share of the target amplitude and 0.163 share of the conversation amplitude in the two-reference fit. This explains why subtraction removed only part of the target and also reduced speech. The model's returned waveform has no per-clip confidence value. These correlations use the true stems for retrospective diagnosis and cannot drive a live confidence gate.

**Rapid-fire listening example.** The separate constructed clip combines credited synthetic speech with repeated copies of a CC0 gunshot. Raw model output at 15% changed the repeated gunshots by −6.55 dB and the simultaneous synthetic speech by −3.22 dB. The residual mask gave −6.62 and −3.55 dB on this case. The reproducible listening files use one shared playback gain of 0.602526 across all ten versions, including the ideal stem remixes. This keeps levels comparable without clipping. Their local paths after running the script are `work/selective-neural/rapid-fire/{original,reduce15,masked-reduce15,ideal-reduce15,mute,masked-mute,ideal-mute,boost200,masked-boost200,ideal-boost200}.wav`. No private recording was used. [Speech/gunshot credits](../../fixtures/SOURCES.md#two-listening-guide-examples) · [Sample construction](../../tools/eval/selective-stems.py)

**Compute and applicability.** PyTorch 2.13.0 ran whole-file inference on CPU with one intra-op and one inter-op thread. The 16 forwards took 52.387 s for 77.365 s of input (real-time factor 0.677). Timing excludes model loading, resampling, mask processing, browser capture and playback scheduling. MAC cost, browser model memory, real-time scheduling and end-to-end latency are unmeasured. The Waveformer repository describes a 41-class extractor trained on FSDKaggle2018 and TAU Urban Acoustic Scenes; overlap between that model's training Freesound IDs and our FSD50K development positives is unverified. This is an offline research reference for one class, separate from the extension and its release holdout. [Official inference code and class list](https://github.com/vb000/Waveformer/blob/db51a4916e8001db1d6fde8cc9c19a3bed82a1b5/Waveformer.py) · [Author implementation and training corpus](https://github.com/vb000/Waveformer/tree/db51a4916e8001db1d6fde8cc9c19a3bed82a1b5)

## Reproduce locally

Use the following public inputs in `work/selective-neural/`. Their full SHA-256 digests are checked before model loading. Third-party code, checkpoints and raw audio are excluded from the extension archive.

| Relative file | Official source |
|---|---|
| `default_ckpt.pt` (46,902,639 bytes) | [UW checkpoint](https://targetsound.cs.washington.edu/files/default_ckpt.pt) |
| `default_config.json` | [UW model parameters](https://targetsound.cs.washington.edu/files/default_config.json) |
| `Waveformer.py` | [Class IDs from the pinned source](https://raw.githubusercontent.com/vb000/Waveformer/db51a4916e8001db1d6fde8cc9c19a3bed82a1b5/Waveformer.py) |
| `src/training/dcc_tf.py` | [Pinned Waveformer architecture](https://raw.githubusercontent.com/vb000/Waveformer/db51a4916e8001db1d6fde8cc9c19a3bed82a1b5/src/training/dcc_tf.py) |
| `speechbrain-transformer.py` | [SpeechBrain v0.5.13 positional encoding](https://raw.githubusercontent.com/speechbrain/speechbrain/v0.5.13/speechbrain/lobes/models/transformer/Transformer.py) |

The script imports the hash-verified upstream inference class definitions while omitting training-only imports. The SpeechBrain positional-encoding class uses the original persistent table from the checkpoint. Model state loads strictly via PyTorch's weights-only loader. The two allowlisted legacy NumPy scalar/dtype globals are needed by the embedded training metrics. The script performs no remote requests. From the repository root with the credited fixtures present:

```sh
python tools/eval/r5-supplement-mix.py
python tools/eval/selective-stems.py
python tools/eval/selective-waveformer-reference.py
```
