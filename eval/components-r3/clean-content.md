# Extended speech and music controls

**The 0.8.2.0 built-in selectors failed both clean-content controls.** On 30.75 previously unscored minutes by new performers, the model reduced active audio by 6 dB or more for at least 40 ms on 1,716 occasions, or 558.05 per 10 minutes. The requested ceiling is two per 10 minutes. This is a portable-engine continuous-gain proxy. The recordings are publisher-identified reads and music; independent listeners did not exhaustively label every frame for all possible target sounds.

The fixed selections were gunfire, explosion and fragments at 15%, with optional references disabled. The same sample-aligned stereo method and −45 dBFS original-activity threshold were used for the earlier 31.5-minute comparison. The two result sets below have distinct uses: model adaptation did not use either set, and the earlier set's previous-build results were already known at the time of the successor validation. [Fresh protocol](negative-plan.json) · [Original proxy protocol](../components-r2/negative-plan.json)

| Source/test | Time | 0.8.0.1 starts | 0.8.1.0 starts | 0.8.2.0 starts | 0.8.2.0 starts per 10 minutes |
|---|---:|---:|---:|---:|---:|
| Repeated speech, two narrators | 16:00 | 0 | 22 | 28 | 17.50 |
| Repeated music, three tracks | 15:30 | 24 | 558 | 256 | 165.16 |
| **Repeated total** | **31:30** | **24** | **580** | **284** | **90.16** |
| New speech, three narrators | 18:00 | — | — | 825 | 458.33 |
| New music, three tracks | 12:45 | — | — | 891 | 698.82 |
| **New total** | **30:45** | **—** | **—** | **1,716** | **558.05** |

On the repeated control the number of starts dropped by 51% against 0.8.1, yet the fraction of active frames attenuated by at least 6 dB rose from 5.65% to 8.63%. Longer merged interventions can reduce a start count while increasing time spent cutting the program. The longest qualifying event lasted 3.16 s, the worst reached −16.48 dB, and the median event minimum was −12.19 dB. In *Cipher*, 231 starts were accompanied by 61.66% of active frames at or below −6 dB. [Repeated frozen-run result](historical-negative-results.json) · [Original comparison](../components-r2/clean-content.md)

On the new control 27.24 minutes exceeded the original activity floor. Across those frames 11.09% were at least 6 dB down. The worst qualifying event reached −16.83 dB, its median across events was −11.62 dB, and the longest duration was 1.00 s. New speech results varied by narrator: number6 accounted for 594 starts in 8.01 minutes, Nolan Fout for 215 in 7.99 minutes, and Ulf Bjorklund for 16 in 1.99 minutes. The music yielded 674 starts in *Joyfully*, 60 in the extended chiptune remix and 157 in *Slowly running*, each measured for 4:15. This variation across recordings prevents extrapolating the quiet developer examples into general-purpose release behavior. It does not identify the precise voice or instrument feature that drove each error. [Every event timestamp and duration](negative-results.json) · [150 source files](negative-sources.json) · [Credits and licenses](SOURCES.md#fresh-extended-background-recordings)

The original digital recordings were decoded locally without loudness normalization. Read utterances have independent file boundaries and state resets, while each instrumental track plays continuously across its registered crop. Chrome users may experience different session boundaries, volumes and codecs. Both checks ran the exact portable separator from immutable commit `c372925b60921a0203410dda1650f6ca2f771114`. The fresh source plan was already in that commit. No test audio is packaged in the ZIP.

## What preceded the new 1,716 reductions

The stored onset timestamps were joined to the original dry frames after scoring. A genuinely quiet history means **all ten previous 20 ms frames below −55 dBFS**. Ongoing content means **at least eight of ten previous frames at or above −45 dBFS**. The boundary column covers starts within the first 200 ms where a full observed history is unavailable. The mixed column includes intervening levels or short pauses. The four columns are mutually exclusive. [Results for every source](negative-context.json) · [Dry-only analysis](../../tools/qa/components_r3_negative_context.py)

| Preceding 200 ms | File boundary | Quiet | Ongoing | Mixed | Total |
|---|---:|---:|---:|---:|---:|
| Speech dip starts | 25 | 3 | 568 | 229 | 825 |
| Music dip starts | 0 | 0 | 891 | 0 | 891 |
| All dip starts | 25 | 3 | **1,459** | 229 | 1,716 |
| All eligible active 20 ms start positions | 579 | 29 | **71,651** | 7,225 | 79,484 |

**85.02%** of reductions began during ongoing content, including every music reduction. Even using a 500 ms lookback, only **7/1,716** had a complete 200 ms quiet stretch anywhere in it. Only **67/1,716** began within the first half second of a file. A startup-only repair cannot account for the majority of failures in this sample. Ongoing content also comprised 90.15% of eligible positions; the absolute error count does not imply a higher per-position risk there. The rates were 1,459/71,651 eligible ongoing positions (2.04%) and 3/29 eligible genuinely quiet positions (10.34%). Each eligible position starts two active frames, so these overlapping positions are exposure measures, not independent trials. File-boundary resets and sustained misassignment inside speech/music are separate failure conditions.

```powershell
python tools/qa/components_r2_clean_sources.py --corpus r3
node tools/qa/components_r2_clean.mjs r3 c372925b60921a0203410dda1650f6ca2f771114
node tools/qa/components_r2_clean.mjs r2 c372925b60921a0203410dda1650f6ca2f771114
```
