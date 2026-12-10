# Compound-scene audio credits

Four supplemental A/B WAVs use the complete official public preview of *FN P90 (Full Auto)* by areniporgen (CC0), *Shelby talk.wav* by bsumusictech (CC0), and the project's original synthesized instrumental. For each version, `p90-v2-reduce-ab.wav`, `p90-v2-boost-ab.wav`, `p90-v3-reduce-ab.wav` and `p90-v3-boost-ab.wav` contain its original five and a half seconds followed by the same scene processed at the named gain. Every source, link, edit and digest is registered in the [P90 recording ledger](p90-method.md) and [input manifest](p90-input.json).

The QA runner creates two original arrangements mixing the licensed sources listed here. The standalone controls use the same first arrangement's components and a separately sourced explosion. Input hashes and source URLs are recorded per file in [the input manifest](chrome-inputs.json). None of this audio belongs in the installable ZIP.

| Local source | Creator and terms | Edits |
|---|---|---|
| `weapons/smg/primary.ogg` | Red Eclipse Team, 2009–2015. [Recording](https://raw.githubusercontent.com/redeclipse/sounds/3b1f0288623111172b86ea7bf58a77d969b7c920/weapons/smg/primary.ogg) · [CC BY-SA 3.0+](https://creativecommons.org/licenses/by-sa/3.0/) | Resample to 48 kHz mono, crop attack/tail, taper, repeat at registered variable times and levels. |
| `weapons/pistol/primary.ogg` | Red Eclipse Team, 2009–2015. [Recording](https://raw.githubusercontent.com/redeclipse/sounds/3b1f0288623111172b86ea7bf58a77d969b7c920/weapons/pistol/primary.ogg) · [CC BY-SA 3.0+](https://creativecommons.org/licenses/by-sa/3.0/) | Second arrangement's repeated gun body. Same crop and edits. |
| `weapons/rifle/explode.ogg` | Red Eclipse Team, 2009–2015. [Recording](https://raw.githubusercontent.com/redeclipse/sounds/3b1f0288623111172b86ea7bf58a77d969b7c920/weapons/rifle/explode.ogg) · [CC BY-SA 3.0+](https://creativecommons.org/licenses/by-sa/3.0/) | Crop and low-pass at 1.6 kHz, add two linked low-frequency effects to scene A. |
| `weapons/explode2.ogg` | Red Eclipse Team, 2009–2015. [Recording](https://raw.githubusercontent.com/redeclipse/sounds/3b1f0288623111172b86ea7bf58a77d969b7c920/weapons/explode2.ogg) · [CC BY-SA 3.0+](https://creativecommons.org/licenses/by-sa/3.0/) | Same edits for scene B. |
| `weapons/mine/explode2.ogg` | Red Eclipse Team, 2009–2015. [Recording](https://raw.githubusercontent.com/redeclipse/sounds/3b1f0288623111172b86ea7bf58a77d969b7c920/weapons/mine/explode2.ogg) · [CC BY-SA 3.0+](https://creativecommons.org/licenses/by-sa/3.0/) | Single trimmed/tapered mine effect played alone in a 2 s control. |
| `audio/conversation-62333.wav` | “Shelby talk.wav”, bsumusictech. [Recording](https://freesound.org/s/62333/) · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) | Six seconds starting at 1 s of the existing 16 kHz development copy; resample and mix. |
| `audio/conversation-233514.wav` | “Tanger_park_chatting.wav”, ggc9. [Recording](https://freesound.org/s/233514/) · [CC0](https://creativecommons.org/publicdomain/zero/1.0/) | Same edits for second scene. |
| `music`, `debris` tracks in both scenes | Original project-generated synthesizer audio, no outside recordings. Released with the example mixes under CC BY-SA 3.0. | Two harmonic/rhythmic instrumentals, and independently seeded 3–14 kHz ringing/noise fragment bursts. |

All redistributed original/processed development comparison audio from these scenes is offered under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/). Derivatives preserve the credits above. Each A/B has the same arrangement twice at a single playback gain, with the second part passed through the stated version/gain of the live extension. The ideal references instead apply the requested gain to the three original target stems. [Red Eclipse source license](https://raw.githubusercontent.com/redeclipse/sounds/3b1f0288623111172b86ea7bf58a77d969b7c920/readme.txt) · [Rendered PCM and source hashes](chrome-inputs.json) · [Generation script](../../tools/qa/layered_stems.py)

### Credits for each listening file

Every named file below contains the original 0.00–4.50 s interval, 0.50 s of silence, then that identical scene interval at the stated setting. Playback is scaled by the same factor of 0.8 across the pair, settings and versions. Scene A credits are Red Eclipse Team for `weapons/smg/primary.ogg` and `weapons/rifle/explode.ogg`, bsumusictech for “Shelby talk.wav”, and the project for generated music and debris. Scene B credits are Red Eclipse Team for `weapons/pistol/primary.ogg` and `weapons/explode2.ogg`, ggc9 for “Tanger_park_chatting.wav”, and the project for generated music and debris. The mine control is measured separately and excluded from these mixes.

| Relative audio file | Arrangement and applied edit | Distribution terms |
|---|---|---|
| `ideal-smg-reduce.wav` | A, dry → known target at 15% | CC BY-SA 3.0 |
| `ideal-pistol-reduce.wav` | B, dry → known target at 15% | CC BY-SA 3.0 |
| `v2/compare-smg-reduce.wav` | A, dry → v2 Chrome 15% | CC BY-SA 3.0 |
| `v2/compare-pistol-reduce.wav` | B, dry → v2 Chrome 15% | CC BY-SA 3.0 |
| `v3/compare-smg-reduce.wav` | A, dry → v3 Chrome 15% | CC BY-SA 3.0 |
| `v3/compare-pistol-reduce.wav` | B, dry → v3 Chrome 15% | CC BY-SA 3.0 |
| `v3/compare-smg-mute.wav` | A, dry → v3 Chrome 0% | CC BY-SA 3.0 |
| `v3/compare-pistol-mute.wav` | B, dry → v3 Chrome 0% | CC BY-SA 3.0 |
| `v3/compare-smg-boost.wav` | A, dry → v3 Chrome 200% | CC BY-SA 3.0 |
| `v3/compare-pistol-boost.wav` | B, dry → v3 Chrome 200% | CC BY-SA 3.0 |
