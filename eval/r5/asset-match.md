# A game explosion in the R5 development scenes

The development scenes include a rendered mine explosion. A 192 ms segment of the official Red Eclipse sound effect matched the waveform in one anonymous recording at normal speed. The source map, opened after the anonymous scan was saved, identifies the work as *Red Eclipse 1,5 Gameplay 2*. This answers whether all of the new material consists of speech. The assay identified no gunshots, and it cannot establish their absence. [Four-second game excerpt, match at 1.500 s](matched-game-explosion.wav) · [Match record](asset-match-results.json) · [Anonymous scan](asset-scan-anonymous.json)

| Measurement | Value |
|---|---|
| Anonymous WAV | [d94d44f8ae3e0b207ddffed7.wav](../../fixtures/r5-dev/scenes/audio/d94d44f8ae3e0b207ddffed7.wav) |
| Matching waveform in that WAV | 67.023625–67.215625 s |
| Matching span in the credited source | 2:42.024–2:42.216 (decoded recording time) |
| Reference | `weapons/mine/explode.ogg`, from 0.06575 s into the asset |
| Pearson correlation, full segment | **0.682** (required 0.65) |
| Correlation, first and second half, at the same lag | **0.767 / 0.577** (each required 0.45) |
| Reverse-wave and random-phase control matches over all 48 min | **0 / 0** (largest correlations 0.430 / 0.405) |
| Templates that reproduced a known placement through the same acceptance logic | 24 / 27 |
| Accepted natural matches | 1 mine explosion, 0 gunshots |
| Certified clean exposure | **0 min** |

The four-second excerpt retains the original development WAV's PCM bytes and gain. It is a crop of sample interval [1,048,378, 1,112,378), or 65.523625–69.523625 s in the fixture and 2:40.523625–2:44.523625 in the recorded work. The matching portion spans 1.500000–1.692000 s in the excerpt. Its other sounds have no independent interval labels. Recording by Premitre, CC BY 3.0, 16 kHz mono, cropped without a level adjustment. Source WAV SHA-256 `e53c79c9ebd61fa7bcdc76505cdc48f59dca9e191e62c31b3b474134f3b0315f`, excerpt WAV SHA-256 `379d355e7be4c423bfd5524d96d3efb2bc2e3e4a832d03ffe4b9d1fe64a07908`. [Recording and original credit](https://commons.wikimedia.org/wiki/File:Red_Eclipse_1,5_Gameplay_2.webm) · [Recording license](https://creativecommons.org/licenses/by/3.0/)

We fixed the rules before scanning the 36 anonymous 80-second WAVs. Three templates (`pistol/primary`, `pistol/primary3`, `smg/secondary`) failed their own equal-RMS noise placement controls and were excluded. For each remaining template we searched five playback speeds and ran two native-speed negative controls. Only one alignment passed both correlation checks and the ambiguity rule. The chosen statistic is a waveform correlation, not a probability. Short consonants, compression, simultaneous sound, unrepresented pitch shifts and other games' assets can all affect matches. These 192 ms identify part of a game effect; they do not establish the event's full onset or offset. The project’s release labels remain pending and no holdout audio was used. [Predeclared method](../../tools/eval/r5-asset-match-policy.md) · [Source queue audit](../../fixtures/r5-dev/scenes/acquisition-audit.json)

The reference comes from the Red Eclipse Team's v1.5.3 sounds module under CC BY-SA 3.0 or later. The game registers this asset for mine destruction. The scene recording has its own credit and license. All 27 original effects have individual source URLs, Git blob IDs and SHA-256 values in the library manifest. [Reference library](asset-library.json) · [Game configuration](https://github.com/redeclipse/base/blob/4baf830914020fa2e72b8a52cded29d81b9f2de0/config/sounds/weapons.cfg) · [Reference license](https://github.com/redeclipse/sounds/blob/3b1f0288623111172b86ea7bf58a77d969b7c920/readme.txt) · [Recorded work](https://commons.wikimedia.org/wiki/File:Red_Eclipse_1,5_Gameplay_2.webm) · [Fixture credits](../../fixtures/r5-dev/scenes/SOURCES.md)
