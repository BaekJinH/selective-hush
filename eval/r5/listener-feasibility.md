# Blind audio reference for R5

**Human interval review is pending.** Three independent local listeners identified 0, 9 and 11 of the 24 concealed target intervals. All three missed every chewing and siren control. None met the predeclared minimum of two hits in each class. None provided natural-scene labels.

## What was measured

The independent Qwen2.5-Omni-7B model received anonymous five-second PCM inputs and the same eight-class rubric on every request. The quantized language weights and audio projector were downloaded to the QA machine, SHA-256 verified and loaded by llama.cpp. Only loopback requests carried audio. Each target had three source recordings from previous development data, with randomized insertion times. The eight constructed absent controls covered silence, colored noise, chords and synthesized ordinary speech. The answer set was saved before grading. This pilot used no natural R5 audio and no target detector predictions. [Responses, interval keys and detailed results](listener-pilot.json) · [Method and qualification rules](../../tools/eval/r5-listener-method.md)

| Blind control | Qwen2.5-Omni | EfficientSED | BEATs strong |
|---|---:|---:|---:|
| Scream | 0 / 3 | 1 / 3 | 1 / 3 |
| Gunshot | 0 / 3 | 1 / 3 | 1 / 3 |
| Explosion | 0 / 3 | 2 / 3 | 2 / 3 |
| Chewing | 0 / 3 | 0 / 3 | 0 / 3 |
| Dog bark | 0 / 3 | 3 / 3 | 3 / 3 |
| Siren | 0 / 3 | 0 / 3 | 0 / 3 |
| Baby cry | 0 / 3 | 0 / 3 | 1 / 3 |
| Glass break | 0 / 3 | 2 / 3 | 3 / 3 |
| Correct all-clear on an absent control | 6 / 8 | 8 / 8 | 8 / 8 |

Of Qwen's 32 responses, 29 contained one valid empty interval list. Three repeated multiple JSON objects and failed parsing. Its pinned runtime warns that its audio input path is experimental.

EfficientSED used its fixed 0.50 threshold. BEATs used the middle of its upstream example's three thresholds, 0.20, with a nine-frame median. Both strong-label detectors ran offline with their distinct weights, the same family mapping and 40 ms resolution. Each set of predictions was saved before grading. Since all three listeners failed the screen, the independent qualification stage of ten fresh positives per class and more than 20 human-annotated natural negatives remained unopened. [EfficientSED measurement](sed-listener-pilot.json) · [BEATs measurement and operating point](beats-listener-pilot.json) · [Pinned BEATs example](https://github.com/fschmid56/PretrainedSED/blob/1aa47e482f7e89904cba2338999345025d8b4e36/inference.py)

## Human-labeled alternatives checked

* Google's AudioSet Strong evaluation labels include all eight relevant event categories. The official label table contains 735 distinct ten-second conversations and 77 ten-second game-sound recordings, totaling 12.83 minutes of indexed game material before license and availability checks. It has no vlog class. Annotators did not mark finer sound events within music segments. Original YouTube audio rights must be determined per work. [Official procedure and downloadable labels](https://research.google.com/audioset/download_strong.html)
* FSD50K's raw evaluation collection received exhaustive human review over the refinement vocabulary. This makes independently selected recordings with excluded target families potentially useful as clean controls. The public Freesound source metadata provides licenses. Across the 10,231 evaluation records, title and tag lookups returned zero occurrences of “vlog”, “video blog” or “gameplay”, and nine for “videogame”. Those nine could comprise individual effects. These counts do not establish balanced natural game and vlog sessions. [FSD50K method, sections III-G and IV](https://arxiv.org/pdf/2010.00475)

## Listening queue

Human reviewers must label each clip without consulting work names, credits or model outputs, include real targets in games or vlogs and mark unresolved intervals unknown. The public-source provenance and per-file waveform digests remain separate from the anonymous queue. Until the recorded review covers the required clean time, the release-gate truth table remains pending.

Both queues contain 48 raw minutes each, spread equally across the three genres. Each has 12 works and 36 excerpts. The audit found no repeated work ID, source URL or waveform hash across the two partitions or in the previous fixture ledgers. Two credited publishers, BredaNu and Preservapedia, contributed different works to both partitions. Thus the balance describes distinct works and cannot establish independence of presenter, production style or repeated intros. [Dev acquisition audit](../../fixtures/r5-dev/scenes/acquisition-audit.json) · [Holdout acquisition audit](../../fixtures/r5-holdout/scenes/acquisition-audit.json)
