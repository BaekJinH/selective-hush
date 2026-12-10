# Local sound examples

The nine built-in sliders select the output groups of the bundled separation model. An additional example can be registered from an isolated mono/stereo WAV in the extension editor. Up to eight examples can be active together. Registration analyzes up to 12 seconds at 48 kHz, keeps up to four normalized spectral profiles per example and discards the PCM. An arbitrary name is allowed. The name labels a profile and is not a text prompt for a universal separator.

During playback the worklet shares the built-in separator's STFT. It estimates each example's contribution from its spectral shape and amplitude over multiple bins, then attenuates the matching components. The example path adds no second window to the delay. Similar pitch/timbre in another source can be attenuated. A clipped, strongly compressed, reverberant or different performance of the registered sound can remain.

## Recorded development examples

We mixed a quiet extract of a licensed recording (peak 0.105) with speech and music. The example file contained that isolated extract. We repeated the measurement using a different author's recording as the target, keeping the example, output gain, background and event times fixed. The built-in selectors remained at 100%. The mask was estimated from the mixture and reapplied unchanged to each source to measure actual source changes. Adding the processed stems reproduced the rendered mixture within 0.000001 sample amplitude. [Full results, input credits and hashes](reference-development.json)

| User example set to mute | Target across the 450 ms excerpt | Concurrent background across the excerpt | Target in first 20 ms |
|---|---:|---:|---:|
| Same recording as the example | −1.64 dB | −0.62 dB | +9.85 dB |
| Different author's recording | −0.49 dB | −0.27 dB | −0.75 dB |

Here the early interval starts when the source first exceeds 1% of its peak. The first early interval in the same-recording case was particularly quiet (−55.10 dBFS RMS, 0.0047% of the excerpt energy). Applying the time-varying spectral mask redistributed energy into this interval. A local early increase can occur even when overall source energy decreases. A competing background-weighted novelty match produced only 0.01 dB additional whole-event attenuation in the same-recording mute case, with slightly more background loss. The shipped profile matcher uses the simpler single pass.

The native Chrome check for the registration, persistence, gain and removal controls uses two synthetic tones. That experiment checks whether the full path acts on the nominated frequency and preserves a second one. It has a different purpose from this recorded-effect development diagnostic. [Preparation](../../tools/qa/component_reference_inputs.py) · [Mask replay](../../tools/qa/component_reference_score.mjs)
