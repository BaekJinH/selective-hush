# Context mask v4 development protocol

This pass addresses two independently observed v3 limitations: the audio bank
excluded all explosion-labelled development recordings, while the model's
highest trained frequency was 8 kHz. The earlier implementation extrapolated its
6–8 kHz mask to the entire upper band. Neither feature can establish whether an
explosion is related to a gun report.

The v4 bank is `fixtures/selective-context-dev/sources.json`. It restores native
44.1 kHz originals for the existing development roster, adds the earlier
development explosion recordings as explicitly labelled background, and includes
new full-band speech and music. Unavailable old background originals are marked
as 16 kHz fallback excerpts. Training and validation authors remain disjoint.
No r2–r5 holdout audio, P90 diagnostic, Red Eclipse regression asset, private
capture, or reserved final Chrome source is an input.

An initial 249-source bank inherited two validation works whose author also
appeared on a protected holdout roster. A metadata-only audit identified this
before fitting or selection. Feature generation was stopped after its last
progress report of 3,072 training examples and discarded. The two validation works were excluded, and the entire
run restarted from the final 247-source manifest. No holdout waveform or output
was opened to make this exclusion.

The native training rate is 48 kHz, with 1,024-sample sine windows and 512-sample
hops. The model grid has 193 frequencies: 0–8 kHz every 62.5 Hz and 8.25–24 kHz
every 250 Hz. Each frame contains absolute log magnitude and shape-normalized
log magnitude. The shape denominator is the mean over the first 129 bins.
The upper grid receives twice the loss weight because it summarizes wider
frequency intervals. This is bounded below the fourfold bandwidth ratio to
retain pressure on dialogue preservation.

The initial network has 64 embedding, 96 near-context, 80 far-context, and 193 output
units. The paired-counterfactual stage expands these to 96, 128, 128, and 193.
Near offsets are −8, −4, −2, −1, 0, 1, 2, +4 frames; far offsets are
−48, −24, −12, −6, −2, 0 near-context frames. It uses four future frames, with
the existing matching waveform delay. No global detection gate or whole-tab
gain is applied. Dense weights are signed 8-bit integers with per-output scales.

Each development scene retains separate firing, fragment, linked-boom, and
background arrays. The same distributions of real explosion recordings and
generated metallic tails occur both following gun reports and independently.
Independent tails belong to the background. Additional examples overlap an
unrelated explosion with gunfire; these are acoustically ambiguous and their
failures must remain visible. Procedural percussion, background-only scenes,
real speech, music, and other labelled sound classes supply hard negatives.

The objective excludes frames without the complete 56-frame history or four
future frames. Report placement ranges from 25 to 1,100 ms, so single attacks
and repeated reports occur inside that fully contextualized region. The first
stage trains on 9,600 scenes, with 640 separate scenes from validation authors.
The selected epoch minimizes validation loss. Quantized inference is calibrated
afterwards; the unquantized minimum is not a browser-quality claim.

The initial calibration exposed a coverage error: negative explosions always
co-occurred with speech and generated fragments, while target-only gunfire was
present. All six unaccompanied validation explosions were reduced strongly.
The numerical constraint selected bias 4.8, where median target change was only
−0.09 dB. That near-identity model was rejected before final QA. Its complete
measurements are retained in `training-calibration-initial.json`.

A second stage starts from those quantized weights and uses 5,760 newly drawn
training scenes, 640 new validation scenes, and 18 epochs. Additional negatives
are pure real explosions and real explosions with speech/music alone. Target-only
positives increase to 15% of active examples, so silence behind an event cannot
serve as a target cue. The same source-author partitions remain in force. The
second stage also varies physical window duration and available input bandwidth:
16 kHz/256 samples, 44.1 kHz/1,024 samples, and 48 kHz/1,024 samples are represented
on the 48 kHz development waveform clock. Frequencies above the represented
Nyquist frequency are zeroed; this is augmentation, not an independent native-rate
quality claim.

The second-stage scalar-bias choice preserved standalone explosions but reduced
the target by only 1.00 dB and fragments by 1.96 dB. Those results are retained in
`training-calibration-refinement.json`; that choice was also rejected as the final
quality improvement. A third development stage uses 7,680 new scenes, 640 reserved
validation scenes and 26 epochs. Six exact counterfactual pairs per 16-scene batch
keep all tail samples, their gain, timing, and background identical; only the firing
report is removed in the paired negative, making every remaining component
background. The other four examples preserve pure and mixed firearm positives
and pure and mixed real-explosion negatives. The larger network is initialized
by indexed weight copies that preserve the existing function, with new features
initially zero-connected to the final projection. No final-QA signal is used.

The wider paired model also failed the joint objective: its scalar choice reduced
the target by 0.59 dB. At bias zero it reduced target and fragments more strongly
than v3, but mixed background and the worst independent explosions exceeded the
preservation limits. Complete results remain in `training-calibration-paired.json`.

The next stage uses `fixtures/selective-context-dev/sources-expanded.json`:
40 additional firearm works and 40 explosion works are training-only additions.
They are predominantly further works by training authors, so they are not claimed
as 80 new artists. Firearm training authors increase from 23 to 29 and explosion
training authors from 24 to 34. All validation records are identical to the 247-source bank.
The expanded bank has 327 recording/excerpt entries: 63 gun, 64 explosion, 22 background and 128 distractor
training entries, plus 6 gun, 6 explosion, 6 background and 32 distractor
validation entries. Source selection uses metadata and excludes protected and
final-QA works/authors.

This stage retains the counterfactual synthesis and uses 9,600 newly drawn scenes,
640 validation scenes and 26 epochs. A training-only auxiliary mask reconstructs
the recorded firing component from embedding and near-context features, before
far-context tail information. Its target is the firing-component ideal ratio
mask against every other component, including attached tails. Its loss has weight
0.4 in addition to the combined-target loss. Only the four combined-mask layers
are exported: there is no runtime classifier gate, extra inference head, or new
lookahead. The auxiliary head is discarded after training.

The fixed calibration roster uses a new random seed and the same reserved
development authors: 32 compound scenes, 32 firearm scenes, 32 standalone-tail
scenes, 32 percussion scenes, 32 background scenes, 24 cases with an independent
explosion more than 650 ms after a gun report, plus every reserved explosion and
background recording. The first three stages used bias candidates −0.8, 0, 0.8,
1.6, 2.4, 3.2, 4.0 and 4.8. Before the auxiliary candidate is inferred, the grid
is refined to every 0.4 between −0.8 and 4.8 because the development frontier lies
between those coarse points. The frozen v3 is measured on identical signals in
every stage. The final calibration also hashes all source-stem arrays and case
identities, making input equality directly auditable.

The predeclared selection rule minimizes constraint excess first, then chooses
the strongest median target reduction. Constraints are one-dB median limits on
mixed background, standalone explosions, and delayed independent explosions; a
two-dB 95th-percentile limit on standalone explosions; and at most 5% of audible
10 ms clean frames changing by more than three dB. If no candidate is feasible,
the result remains a development failure. Six-dB target reduction with background
within one dB is reported separately, so a near-identity output cannot count as
successful separation.

Before the auxiliary candidate's calibration and before any final Chrome outputs,
a separate research-preview selection policy was registered. It must retain
median target attenuation within 0.5 dB of the paired v3 baseline, match or exceed
v3's >8 kHz fragment attenuation, keep median mixed-background and delayed
independent-explosion changes within one dB, and keep clean-frame movement within
the existing 5% budget. Its independent-explosion 95th percentile must improve
over v3. Among eligible settings, minimize that 95th percentile, then maximize
target reduction. This policy can select a useful partial improvement when the
strict absolute gate still fails; it cannot convert that failure into PASS.
The wider and auxiliary candidates may both be compared only on identical
development arrays, verified by their aggregate hash and paired v3 results.

The provisional auxiliary research choice was the expanded-source candidate at bias
0.0. On those identical development inputs, median target reduction changes from
−3.258 to −3.359 dB and >8 kHz fragment reduction from −3.746 to −5.380 dB. The
mixed-background median changes from −0.515 to −0.982 dB. Independent-explosion
95th-percentile change improves from 9.228 to 5.101 dB but still exceeds the
two-dB limit; one pure explosion is reduced by 11.276 dB. Joint six-dB target
reduction with background within one dB declines from 6 to 1 of 63 mixtures.
These failures remain explicit: this is a research improvement on the declared
median/precision tradeoff, not an absolute quality-gate PASS. Full frozen
provenance for that attempt remains in `model-selection-before-percussion-preflight.json`.
The freeze was withdrawn before any source commit or final QA after the existing
repeated-noise percussion preflight measured −5.691 dB instead of its required
greater-than −1 dB. The unit waveform was not added to training and its threshold
was not weakened.

The last paired batches had omitted dedicated percussion negatives, allowing a
previously controlled behavior to be forgotten. A final development refinement
keeps 25% broad drum/hat examples in every 24-example batch, alongside four exact
counterfactual pairs, additional real gun positives, and pure/mixed explosion
negatives. Target-present and target-absent examples remain 50/50. It uses 5,760
new training scenes, 672 validation scenes, 18 epochs, and learning rate 0.00035.
The discarded auxiliary head is not randomly reinitialized; the already trained
shared encoder and combined mask are refined directly.

An independent procedural diagnostic uses 32 newly seeded drum/hat/tonal mixtures
at both native 16 and 48 kHz, with separately known noise and tone tracks. No unit
test waveform or seed is an input. The strongest mute setting tests preservation.
Before scoring, the per-rate requirements are fixed at at most one-dB
95th-percentile pulse change, three-dB worst pulse change, and 1% of audible
10 ms frames changing by more than three dB. This qualification is added to the
research selection rule. All severity distributions, including the same-input
v3 baseline, remain in `training-percussion-preservation.json`.

The first 5,760-scene percussion refinement still failed that broader diagnostic:
its training generator lacked the colored/Gaussian families exposed by the new
development controls. Its results remain in `training-percussion-narrow.json`
and `training-percussion-narrow-preservation.json`. A separate final branch starts
again from the retained auxiliary model and trains on 7,680 new scenes plus 672
validation scenes for 18 epochs. It retains the 25% percussion floor and 50/50
target balance; half the percussion entries use independent Gaussian/uniform,
low/high/band-pass, resonant, and reused drum-machine-like families. The other
half retain the old noise-percussion family. The validation-loss minimum is
epoch 14. No exact unit or diagnostic waveform is a training input.

That broader model qualified on the percussion distribution at every original
bias candidate. On the original full development mixtures, bias 0.4 retained
target strength but changed the median background by 1.013 dB, while bias 0.8
exceeded the allowed target-strength regression. Before any final QA, a fixed
additional development grid of 0.45, 0.50, 0.55, 0.60, 0.65, 0.70, and 0.75 was
registered to resolve the feasible interval. The research criteria stay unchanged;
the least independent-explosion 95th percentile among eligible measured points
is selected. The coarse results are preserved in
`training-calibration-percussion-coarse.json`.

The final selected bias is 0.65. The unchanged selective-engine preflight passes
9/9 tests, including repeated-noise preservation and the live-control ramp. On
the same development arrays, compound target reduction improves from −3.108 to
−3.876 dB, fragments from −3.781 to −5.774 dB, and >8 kHz fragments from −3.746 to
−5.636 dB. Across all 64 positive cases, the target median weakens by 0.451 dB
(−3.258 to −2.807 dB), inside the explicitly retained 0.5 dB research allowance.
Median mixed background is −0.850 dB. Independent-explosion 95th-percentile change
is 6.262 dB versus v3's 9.228 dB; the worst pure explosion is still reduced by
10.797 dB. Joint target/background success is 1/63 versus 6/63 for v3. The absolute
quality gate remains FAIL.

The separate mute-setting percussion diagnostic has pulse-change 95th percentiles
of 0.157 dB at 16 kHz and 0.083 dB at 48 kHz, with all qualification conditions
met. Ten independent quantized-PyTorch golden cases cover four sample rates,
active upper bands, and two short cold-history sequences. Final source-manifest,
model hashes, prior rejected attempts, and the exact chosen statistics are in
`model-selection.json`. Further final Chrome results are produced after this
development selection and are not used to tune it.

All projection measurements describe these source mixtures. They are neither
human intelligibility ratings nor an event-recall/false-start release test.
The final real Chrome measurements and newer source cases are run only after
the model and bias are frozen. Native audio output also includes the existing
component peak limiter, which the calibration's linear projection does not.
