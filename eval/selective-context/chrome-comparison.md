# Actual Google Chrome paired context check

Each row compares the frozen archive outputs on identical registered inputs. Negative values are quieter. The scenes are constructed source mixtures, not a natural-video recall benchmark.

Browser: `Chrome/157.0.8103.50`. Input SHA-256: `0c61b5bbadde737f83adc7c8454897922ca1d17ebe13c79f007e219b0518f101`.

| 15% scene / version | Target dB | Debris dB | Debris >8 kHz dB | Dialogue dB | Music dB |
|---|---:|---:|---:|---:|---:|
| rifle-linked / contextv3fixed | -2.189 | -1.716 | -1.717 | -0.434 | -0.591 |
| rifle-linked / contextv4 | -2.338 | -2.513 | -2.516 | -1.123 | -1.192 |
| burst-and-independent / contextv3fixed | -0.807 | -1.062 | -1.060 | -0.101 | -0.309 |
| burst-and-independent / contextv4 | -0.404 | -0.436 | -0.434 | -0.112 | -0.212 |

| Preservation check at 15% | Earlier dB | Candidate dB |
|---|---:|---:|
| only-unrelated-explosion | -8.914 | -3.201 |
| only-speech | -0.000 | -0.022 |
| only-music | -0.164 | -0.222 |
| only-debris | UNVERIFIED | -0.014 |
| rifle-linked-without-report | -0.627 | -0.774 |
| burst-and-independent-without-report | -1.025 | -0.573 |

contextv3fixed: separate explosion during dialogue/music changed -4.530 dB.

contextv4: separate explosion during dialogue/music changed -1.162 dB.

The 25-second three-way files contain original 8 seconds, 0.5 seconds silence, earlier output 8 seconds, 0.5 seconds silence, candidate output 8 seconds. Every part has the same fixed 0.8 playback scale. The candidate folder also includes 16.5-second original/processed pairs. An original/ideal pair at 15% is provided only when source registration passed.

Component projection and total mix level are different measurements. Counterfactual aggregate changes can hide opposite changes in different sources; consult `sourceProjectionDb` in the JSON. Waveform residual, band errors and per-scene release checks are retained there.
