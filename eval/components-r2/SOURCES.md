# Native comparison recording credits

The comparison WAVs are local test extracts from the following freely licensed recordings. The [per-work manifest](inputs.json) records links, original file hashes, source author spellings, exact bitrate-independent crop positions after decoding to 48 kHz and mixing placements. Each listening comparison preserves the relative levels of its four 4-second segments, with 0.65 seconds of digital silence between them. No YouTube audio or evaluation fixtures ship in the extension.

| Recording in the mixtures | Credit and terms |
|---|---|
| Maxim Russian machinegun | poissonmort · [source](https://freesound.org/s/160773/) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| Shotgun 001 - Single shot | pgi · [source](https://freesound.org/s/257963/) · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| Artillery (distance) | 2887679652 · [source](https://freesound.org/s/171475/) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| bullet shells - single - consolidated.wav | Anthousai · [source](https://freesound.org/s/337233/) · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| Bullet shell dropping.wav | pschneib · [source](https://freesound.org/s/428165/) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| China - Mandarin language - Workers speaking | Lenguaverde · [source](https://freesound.org/s/401907/) · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| calebtalking1.wav | soundsofawesome · [source](https://freesound.org/s/349331/) · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| 65bpm piano melody 0589.wav | QLC · [source](https://freesound.org/s/70214/) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) |
| camerons piano melody.mp3 | cameron991 · [source](https://freesound.org/s/361924/) · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |

The `burst-comparison.wav` mix uses 160773, 171475, 337233, 401907 and 70214. The `artillery-comparison.wav` mix uses 257963, 171475, 428165, 349331 and 361924. The `casings-comparison.wav` mix uses 257963, 171475, 428165, 401907 and 361924. The last two therefore share their three effects recordings. Separated clean tracks are the original contributions to these synthetic mixtures. Source labels are those of the creator and dataset. Three scenes cover nine works and do not estimate prevalence or recall on arbitrary videos.

FSD50K metadata by Eduardo Fonseca, Xavier Favory, Jordi Pons, Frederic Font and Xavier Serra. [Dataset publication](https://zenodo.org/records/4060432) · [Pinned mirror](https://huggingface.co/datasets/Fhrozen/FSD50k/tree/ccf1acaff12f3f4a4c10052dddafbb6d22152c9b).

For the separate same-recording registration check, `reference-burst-comparison.wav` and `reference-artillery-comparison.wav` use the same five source works as their corresponding main comparison. Each joins the actual dry and exact-reference-mode wet for four seconds each with 0.65 seconds between them. The registered excerpts use only 160773 and 171475 respectively. No reference WAV is in the extension ZIP.

### Additional speech and instrumental recordings

The [174-file ledger](negative-sources.json) records each original SHA-256, credited author, canonical source, license, crop and decoded stereo PCM hash for the 31.5-minute over-reduction audit. Files remain local. Changed excerpts are fixed crops decoded at 48 kHz; all figures are derived locally.

| Material | Recording credit and rights | Distinct time scored |
|---|---|---:|
| LibriSpeech dev-clean, 171 original FLAC utterances | LibriVox readers Sharon Bautista (ID 2035) and zinniz (ID 2277). Corpus by Vassil Panayotov, Guoguo Chen, Daniel Povey and Sanjeev Khudanpur. Individual speaker, chapter, utterance and official archive member path are in the ledger. [OpenSLR source](https://www.openslr.org/12/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 16:00 |
| Dreams Become Real | Kevin MacLeod (incompetech.com), ISRC USUAN1500027. [Composer's track page](https://incompetech.com/music/royalty-free/index.html?isrc=USUAN1500027) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 6:00 from 0:15 |
| The Long Dark | Scott Buckley (scottbuckley.com.au). [Composer's track page](https://www.scottbuckley.com.au/library/the-long-dark/) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 6:00 from 0:30 |
| Cipher | Kevin MacLeod (incompetech.com), ISRC USUAN1100844. [Composer's track page](https://incompetech.com/music/royalty-free/index.html?isrc=USUAN1100844) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 3:30 from 0:10 |
