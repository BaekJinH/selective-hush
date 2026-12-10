# Continuous speech/music attenuation

The frozen 0.8.1.0 separator introduced 580 sustained reductions of 6 dB or more across 31.5 minutes of clean-content source time. The identically configured 0.8.0.1 separator introduced 24. A rhythmic piece accounts for 542 of the 580 candidate events.

| Input | Distinct minutes | 0.8.0.1 starts | 0.8.1.0 starts | 0.8.1.0 starts / 10 minutes |
|---|---:|---:|---:|---:|
| Read speech from two narrators | 16.0 | 0 | 22 | 13.75 |
| Three instrumental pieces | 15.5 | 24 | 558 | 360.00 |
| All | 31.5 | 24 | 580 | 184.13 |

Gunfire, explosion and fragments were each set to 15%. Playback used the committed portable stereo DSP at 48 kHz. Tables use source time as the denominator. Of 31.5 minutes, 26.82 minutes exceeded −45 dBFS. At each original recording boundary the separator started fresh. A start requires two consecutive active, nonoverlapping 20 ms frames where the processed-to-original RMS falls by at least 6 dB. The measuring script corrects for the fixed 512-sample output delay. The worst 0.8.1.0 event reached −16.47 dB, the median event minimum was −10.83 dB, the longest lasted 2.96 seconds and 5.65% of active frames met −6 dB. At 0.8.0.1 these were −15.19 dB, −8.23 dB, 0.20 seconds and 0.13%, respectively.

The candidate yielded 6 events in a six-minute passage of *Dreams Become Real*, 10 in six minutes of *The Long Dark*, and 542 in three and a half minutes of *Cipher*. In *Cipher*, 39.75% of active 20 ms frames lost at least 6 dB. Longer qualifying bouts occupied 38.65% of the clip and their median inter-start spacing was 240 ms. The source includes synths, electric piano, percussion and strings. It has no individual instrument tracks for attribution. The publication metadata identifies the sources as readings and music. No blinded reviewer provided exhaustive in-scene event labels. These continuous-mask interventions measure an additional release risk and do not replace the old guard's A3 labels. They are offline portable DSP results with original sample levels. The native Chrome comparisons are separate.

The [preregistration](negative-plan.json) contains the threshold, durations, source-selection rules and acquisition failures. The [input ledger](negative-sources.json) identifies all 171 speech utterances and three tracks, including the 48 kHz PCM file hashes. Immutable revisions `70be5e6c7492b172bf045535ae8f0569038c4828` and `8fec8e8fcca6eb5195ad4b22803d05121f1a0b8b` were exported using Git and processed against the same files. [All reductions with times](negative-results.json) · [Recording credits](SOURCES.md#additional-speech-and-instrumental-recordings) · [Source acquisition](../../tools/qa/components_r2_clean_sources.py) · [Reproduction harness](../../tools/qa/components_r2_clean.mjs)
