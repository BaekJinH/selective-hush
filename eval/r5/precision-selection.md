# Candidate C selection

The candidate module and final comparison were fixed before receiving any supplemental human-labelled results. At 15:51 KST on 2026-11-06, the SHA-256 hashes of `tools/eval/r5-candidate-c.mjs` and `eval/r5/precision-loud-range.json` in the working tree were `81d63f7c64fe588cbb7f7a08fecc641f2f066455a32b433be07f7ec23510ed38` and `6ce60e7bb127b0ba9f2a188dbc7f25beeee72033b376d348100f3697ade9e735`.

C was selected only on r4 development negatives/mixes and the source-pinned isolated r5 development positives. The earlier negative-designation counts are development screening measures. The full natural-scene review and independent release gate remain separate.

* B's 155 ms isolated A4 motivated the prespecified 5 ms time constant. With the full B guard this produced 150 ms. Extending weak-score confirmation to every miscellaneous top label moved the median to 164.5 ms or higher and cost mixed hits.
* C instead treats an `other` result within 500 ms of the last Speech/Music result as competing for classification admission. Strong scores still act immediately. The half-Med vote shortcut requires an actual current Speech/Music label. This prevents a short change in the top label from bypassing weak-score confirmation.
* During actual Speech/Music dominance, the old bright arm needs a 12 dB rise against its short high-band reference. The old bass impact needs at least 25% novel bins. These checks address uncorroborated r4 guard triggers. In addition to B's original spectral criteria, a loud frame reaching −15 dBFS can qualify immediately at 75% novel bins.
* The final comparison varied only the loud floor. −18 dBFS produced 6 old-development ON starts and 39 strict mixed endpoints. −15 dBFS produced 5 starts and 39 endpoints. −12 dBFS produced 5 starts and 38 endpoints. All three had one OFF start and the same new-isolated A4. C uses the middle setting.

In the selected run, the five ON starts comprised four acoustic guard starts and one baby-cry classifier start. The sole OFF start was baby cry. On 80 archived mixes, C reached the strict endpoint 39 times and reached it within 150 ms ten times. On the 74 new isolated transients its median was 150 ms and it reached 68 endpoints. [Screen results](precision-screen.json) · [Final three settings](precision-loud-range.json) · [Candidate definition](../../tools/eval/r5-candidate-c.mjs)
