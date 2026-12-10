# Sources used for 0.8.2.0 Chrome comparisons

Each scene is a new level-controlled mono mixture. The source, license, author, original download link and SHA-256 digest of each acquired recording are in the [source and input manifest](inputs.json). Crops, absolute scaling, edge tapers and times are fixed by that manifest and the [input generator](../../tools/qa/components_r3.py). The listening files join captured four-second Chrome segments; no original YouTube waveform is redistributed. The extension ZIP contains no fixture audio.

| Source | Author and license |
|---|---|
| [Machine Gun Shooting](https://freesound.org/s/383796/) | deleted_user_7146007 · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [M4 Assault rifle firing.wav](https://freesound.org/s/259758/) | mnslugger20 · [CC0](https://creativecommons.org/publicdomain/zero/1.0/). The author describes this as a layered effect that already contains added rattling. |
| [civl war canon fire.wav](https://freesound.org/people/adeluc4/sounds/125348/) | adeluc4 · [CC0](https://creativecommons.org/publicdomain/zero/1.0/). Actual historical cannon reenactment recording. The public high-quality MP3 preview was decoded locally. |
| [Metallic Chain Dropping Onto Wood](https://freesound.org/s/340534/) | mickyman5000 · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [metal drops.wav](https://freesound.org/s/240273/) | kgatto · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [Adult Woman Phone Conversation](https://freesound.org/s/277596/) | Coral_Island_Studios · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [group talking.wav](https://freesound.org/s/411542/) | myak12 · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| [guitar riff 1.wav](https://freesound.org/s/54253/) | kaponja · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| [Guitar Melody Arpeggio.wav](https://freesound.org/s/151178/) | afleetingspeck · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |

The burst and reference-burst WAVs use 383796, 125348, 340534, 277596 and 54253. Artillery and reference-artillery use 259758, 125348, 240273, 411542 and 151178. Casings uses 259758, 125348, 240273, 277596 and 151178. Here “casings” is the CLI name for a dropped-metal proxy. Separate exact-reference templates only contain 383796 and 125348 respectively. These recordings test nine credited works; the same source repeated in a mixture does not create independent records.

The isolated registered-cannon playback comparison uses only the same CC0 recording 125348 by adeluc4. Eight source WAVs use the pinned FSD50K mirror with source-specific terms above. Dataset metadata by Eduardo Fonseca, Xavier Favory, Jordi Pons, Frederic Font and Xavier Serra. [Official data release](https://zenodo.org/records/4060432) · [Pinned mirror](https://huggingface.co/datasets/Fhrozen/FSD50k/tree/ccf1acaff12f3f4a4c10052dddafbb6d22152c9b).

## Fresh extended background recordings

The [150-file roster](negative-sources.json) identifies the original source, performer, archive member, title, usage terms, fixed crop and original/decoded SHA-256 per recording. Its SHA-256 before scoring is `ea0b1fbd11f3c31cf7d33952d556d8890fbabf7170c2e1185e01c75a508684ab`. The three narrators, three tracks and contributing musicians are distinct from the earlier background roster. Original and decoded recording hashes and speaker IDs have zero overlap with that roster. Audio was decoded to unnormalized 48 kHz stereo locally; mono sources were duplicated at unity. These recordings are excluded from the extension ZIP.

| Source | Credits and terms | Time |
|---|---|---:|
| 147 test-clean FLAC utterances | LibriVox readers Nolan Fout (6930), number6 (1320) and Ulf Bjorklund (5639). LibriSpeech corpus by Vassil Panayotov, Guoguo Chen, Daniel Povey and Sanjeev Khudanpur. [OpenSLR](https://www.openslr.org/12/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 18:00 |
| Joyfully, full arrangement | MintoDog. [Composer's publication](https://opengameart.org/content/joyfully) · [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | 4:15 from 0:12 |
| Delayed Chiptune / A Path / Upbeat Beat, extended extra-layer mix | glitchart; original works by Centurion_of_war. [Remixer's publication](https://opengameart.org/content/delayed-chiptune-a-path-which-leads-to-somewhere-upbeat-beat-centurion-of-war-remixed) · [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | 4:15 from 0:07 |
| Slowly running | Game_assets_66. [Composer's publication](https://opengameart.org/content/slowly-running) · [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | 4:15 from 0:15 |
