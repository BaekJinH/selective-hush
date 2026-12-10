# Selective Hush — local playback design (2026-11-18)

The current component build is 0.8.2.4. R5 starts from r4 commit `77bd3ca`. The r2–r4 holdouts are sealed. Development separates research previews from the build eligible for a single new holdout evaluation. The report identifies which artifact and dataset each result covers. [Component release gates](../eval/components-rt/report.md) · [R5 report](../eval/report.md) · [Archived r4 report](../eval/report-r4.md)

---

## 1. Goal

The product goal is to keep speech, music and other background audio playing continuously while the user **reduces, mutes or amplifies the chosen sound itself**. For a background `b`, target `s`, and requested target amplitude `g`, the ideal output is `b + g*s`. The separate selective-gunshot preview estimates one target to test this behavior. Sections describing the original eight-class r5 MVP document its whole-tab gain path and release criteria.

### Component update 0.8.2.4

**Playback, engine and extension (§4–§7).** Count distinct enabled exact registrations whose requested gain is below unity. Combine duplicates using their strongest selected reduction. For one through four such waveforms, the AudioWorklet runs the optimized synchronous matcher. For five through eight, the offscreen document starts a packaged dedicated worker and connects it to the worklet with a private MessageChannel. Frequency-profile registrations and the nine built-in gains continue through the component separator. The maximum queue depth is four input quanta. A missing input interval resets worker filter and voice history. A changed configuration retires the previous worker and its port. The dry branch retains its 512-sample delay at 48 kHz. Captured tab PCM lives in bounded memory during processing. [Worklet](../apps/extension/src/component/worklet.ts) · [Offscreen routing](../apps/extension/src/component/offscreen.ts) · [Worker](../apps/extension/src/component/exact-worker.ts)

The worklet places signed stereo estimates by original input sample index. A missing estimate contributes zero waveform subtraction at that deadline. Other enabled component controls continue at their configured gains. If new evidence arrives after a generic mask was computed but before playback, the engine reconciles the two pending overlap-add frames using their stored gains. Corrections for already emitted samples expire. The status counters distinguish unavailable coverage, observed late nonzero matches, applied nonzero corrections and dropped input quanta. Unavailable coverage includes target-free playback. [Sample clock and counters](../apps/extension/src/component/exact-stream.ts) · [Pending-frame correction](../packages/engine/src/component-separator.ts)

**Evaluation (§9–§10).** Freeze `3414dafbb3b271cb86710a69d547e62525291619` and ZIP SHA-256 `0769c1083387800b366a1485144a44a266dc850db23c1e5f86017bf2a9c893ac` before the staggered synthetic workload and five-source natural-recording comparison. The zero-gap goal failed for four registrations on the reserved workload (25 ms). In the five-source mix, two exact registrations yielded −3.44 dB projected gunfire and −9.49 dB projected metal, with speech, music and independent firework changes within 0.013 dB. Joint first-20-ms waveform error improved only 0.02 dB. General release remains on hold. The source and archive identity, per-mode stereo engine checks, native mono attribution, Windows-output continuity and remaining A1–A11 conditions are reported independently. [Release gates](../eval/components-rt/report.md) · [Source-controlled mixture](../eval/components-rt/listen/comparison.md) · [Windows continuity](../eval/components-rt/continuity.md)

### Component update 0.8.2.1

The opt-in waveform matcher shares computed input and template values across overlapping searches. It caches fractional sample interpolation, aligned stereo residuals and probe energies while preserving subtraction order and floating-point precision. The residual cache retains at most 16 combinations of active voices. Golden vectors exercise edits and overlapping references across 8–192 kHz. The existing model, decision rules, nine category controls and 512-sample delay at 48 kHz are unchanged. Compare source accuracy and render deadlines independently using the packaged extension. [Runtime verification protocol](../eval/components-rt/protocol.md) · [Golden vectors](../packages/engine/test/repeated-runtime.test.ts)

### Component update 0.8.2.0

This version preserves the 512/256 processing clock and the always-connected aligned dry path. The bundled competitive head predicts ownership among gunfire, explosion, fragments and the remaining audio. Training and development randomize preceding digital silence, audible context, soft or abrupt attacks, source amplitude, and simultaneous speech/music starts across positive and negative classes. Selection compares source attenuation and background damage on newly constructed development recordings. Check signed stereo output both from reset and following an established digital silence. [Development protocol](../eval/components-r3/model-protocol.md)

For an opted-in identical recording, the matcher uses short and long waveform signatures, two-stage pre-emphasis, and registers only signatures that contain information beyond a narrow predictable note. Two separate, energy-bearing parts of a candidate must agree on polarity and gain. A stronger alignment can displace a premature match. Continued evidence of an absent source suppresses its estimated tail. Location and per-channel gain use the existing delayed dry buffer. If the reference has no distinctive signature, the editor explains how to use the ordinary frequency profile. The device retains the waveform only for opted-in exact examples, as in the preceding version.

The new reserved source set has its own freeze and release checks. Measure the clean dialogue-and-music onset, early and overall effect reduction, independent clean sources, actual Chrome fault behavior, sustained resource consumption and practical mute. The independent source roster for 0.8.1.0 and all historic release holdouts are excluded from model fitting and parameter selection. [Chrome protocol](../eval/components-r3/protocol.md) · [Recording credits](../eval/components-r3/SOURCES.md)

### Component update 0.8.1.0

The nine category gains and default selections follow 0.8.0.1. The worklet uses the committed v2 weights, with past-only phase continuity and explicit competition from non-impact classes. At 48 kHz the analysis window remains 512 samples, with a 256-sample hop. Training follows the recorded onset before the peak, includes low-level isolated events, and evaluates target and overlapping unselected sources separately. Settings and the author exclusion list are fixed before the new Chrome recordings. [Model and development data](../eval/components-r2/model.md) · [Chrome protocol](../eval/components-r2/protocol.md)

The audio graph permanently carries the aligned dry signal; the worklet contributes the signed correction. A processor failure can therefore interrupt the correction without interrupting the tab audio while the offscreen main thread handles the event. Holding compare uses the aligned dry signal. [Runtime protocol](../eval/components-r2/runtime-protocol.md)

The standard local example registration stores spectral profiles. The additional exact-repeat checkbox accepts an isolated mono WAV up to 1.2 seconds, explicitly enables storage of a 48 kHz signed 16-bit waveform in extension-local settings, and uses the same per-example level control. Deleting the example removes its waveform from local settings. The exact matcher uses short pre-emphasized signatures at the beginning, rising energy, and strongest part of the file. For a confirmed repeat it estimates alignment and independent channel gains, verifies continuing matches, and subtracts the scaled waveform within the existing dry delay. The built-in masks act on the remaining mixture. Identical registered waveforms use the strongest selected attenuation once. Sound-alike effects and pitch- or time-edited renders need independent verification. Live captured tab audio is never saved by this feature.

The compound release gate requires the first 20 ms and whole selected signal to fall by at least 6 dB, with each concurrent speech and music track within ±1 dB in every registered scene. For mute the requested reductions are 40 dB. Measure automatic selection and registered repeats separately. The recorded YouTube track has no reference stems; use the licensed controlled scenes for source attribution. Older release holdouts remain sealed.

### Selectable sound components 0.8.0.1

- **Playback and engine (§4/§5).** The component build runs a stereo time–frequency separator on the uninterrupted tab input. At 48 kHz it uses a 512-sample sine window, a 256-sample hop and no future analysis frames. The output clock is delayed by 512 samples (10.67 ms); the learned features use earlier frames. A shared model separately analyzes each channel and distributes each frequency band across nine target groups and background. A second causal estimate apportions the combined impact group. Each selected class has an independent 0–100% gain. The renderer overlap-adds only the estimated removed signal, then subtracts it from the delay-aligned original. There is no classifier-triggered whole-tab attenuation or peak cap in this build. The unselected state produces delay-aligned original samples. Holding compare and processor faults use the dry path at the same delay.
- **Selection (§6/§8).** The built-in components are gunfire, explosion/artillery, fragments, breaking glass, barking, screaming, chewing, sirens and infant crying. New installations select gunfire, explosion and fragments at 15% each. The user can change or clear every selection. The control specifies the gain of the estimate; perceptual mute requires the model to reconstruct the entire intended sound. Sounds outside these groups can be registered with an isolated local reference WAV up to 12 seconds. Registration stores up to four normalized frequency spectra per example. Up to eight examples can be enabled independently. A shared stereo spectrum matcher adds bounded removal on remaining components without adding a second analysis window. Examples sharing timbre with other sounds can also reduce them.
- **Extension (§7).** `node tools/build.mjs --component-preview` emits a separate MV3 ZIP. The popup is Korean-first and supports English. The local example editor uses a dedicated extension tab so file selection survives popup dismissal. Settings persist locally, the service worker sends them to the offscreen document, and the worklet applies updates to the current graph. Two embedded trained networks run in the worklet. The extension CSP blocks connections. Development fixtures and original example waveforms are excluded from the packaged weights and user settings.
- **Validation (§9/§10).** Source IDs and authors for the Chrome comparison are reserved separately from model training and candidate selection. Compare the same mixture in actual Chrome with the fast baseline, zero selections, individual and simultaneous selections, reduction and mute. Score the first 10, 20 and 50 ms and each simultaneous speech/music stem. Validate any replay of masks against the actual output waveform. Count reduced loudness, waveform distortion, endpoint latency and digital output delay separately. Report a controlled overlay in a real YouTube tab separately from natural footage. [Registered protocol](../eval/component-preview/protocol.md) · [Source credits](../eval/component-preview/SOURCES.md)

### Fast whole-tab preview 0.7.0.1

Users can choose immediate peak reduction or silence for above-ceiling sounds across the captured tab. This build prioritizes the first transient of an unknown mixture. When sounds overlap, its gain also changes speech and music. The separate 0.6.0.3 experiment below estimates the gunfire component.

- **Portable engine (§5).** The stereo-linked processor delays both channels by `round(sampleRate * 0.002)` samples. A rolling maximum over that interval includes the sample about to play. Attack ramps inside the lookahead, attenuation holds for 120 ms, then releases with a 60 ms time constant. The default ceiling is 0.25 linear digital amplitude (−12.04 dBFS sample peak). An optional action mutes over-ceiling events using the same lookahead and envelope. A unity ceiling bypasses the processor while keeping the delay aligned. These levels describe digital samples at the extension output. Device volume, analogue output and intersample peaks have their own behavior.
- **Detector (§6).** Candidate C still runs in parallel on the unattenuated input with 15,600 samples at 16 kHz per window and a 1,600-sample hop. The fast build also maps Fusillade (423) and Artillery fire (424) to the gunshot rule. Explosion retains its own rule. Users can select additional labels from the model’s 521 outputs. An additional-label score of at least 0.45 can start one shared gain stage. Additional labels are off at first install. This fixed preview threshold was chosen before Chrome diagnostics and has no per-label calibration. A match ramps to the selected gain over 8 ms, holds until 240 ms after the window end and returns to unity over 120 ms. Expired worker results are ignored. An under-ceiling sound can pass before or without recognition. Peak limiting requires no classifier window.
- **Extension and controls (§4/§7/§8).** Build with `node tools/build.mjs --fast-preview`. Path in the offscreen document is captured stereo → user pre-delay (default zero) → fast peak processor → additional-label gain → existing class/fault gain → playback. Parallel mono analysis sees the original stream. The peak fallback is delay-aligned and caps the entire input by fixed gain during startup or a worklet failure. The optional mute action uses a silent fallback. Hold-to-compare bypasses normal attenuation and keeps the playback clock running. Existing fault gain retains priority. Korean and English controls expose peak settings, recent peak reduction, additional label search, multi-selection, and shared reduction or mute. Personal selections are stored locally. Model, WASM and label data ship inside the ZIP.
- **Evaluation (§9).** Measure the same isolated Chrome process tree using uncaptured and captured playback across three fresh profiles. Report that added latency separately from the 2 ms DSP delay and the recognition time for low-level events. Check the actual output waveform for first-peak containment, event mute, quiet playback and background loss. Development controls include a compound mixture, a real cannon recording, and under-ceiling samples. Packaging and fault checks apply to the exact tested archive. Earlier release holdouts stay sealed. [Measurements and scope](../eval/fast-preview/report.md)

### Selective-gunshot preview

- A separate Manifest V3 build captures the tab on a toolbar click and runs a stereo AudioWorklet. A small bundled causal network predicts a gunshot magnitude mask from recent frequency frames. Each channel keeps its own mixture phase and channel history. The renderer overlaps successive frames and mixes the estimated target back into the delay-aligned dry signal with multiplier `g − 1`. It smooths user gain changes and limits the added boost to available digital headroom.
- The Korean-first popup exposes target gain from 0–200%, hold-to-hear-original, and original gain at 100%. With this build the selection is gunfire only. The displayed percentage is the requested target amplitude. Actual acoustic attenuation depends on separation quality. A worklet fault routes audio through a dry branch aligned to the same delay. Capture ends on explicit stop.
- The trained weights and worklet are packaged locally. The standard and r5 commands continue to build their own detector and whole-tab playback path. Use `node tools/build.mjs --selective-gunshot` for the selective extension, with a separate settings namespace and installation directory.
- Validate against independent source stems. Score the actual shot level, simultaneous background level, residual distortion and controls with no shots. Exercise the same local source and gain modes in real Chromium. Label isolated development probes and the user's single recorded mix separately. [Development protocol](../eval/selective/method.md) · [Capture observations](../eval/selective/capture-diagnostics.md)
- Preview 0.6.0.1 uses the background-preserving v2 estimate, chosen on earlier development authors. The requested 15% setting produced median gunshot changes of −0.92 dB on 16 conversation mixes and −0.07 dB on the live Chromium rapid-fire example. Target-only mute, attenuation and boost remain below the intended effect. The archive contains neither the stronger v1 model nor the rejected waveform-matching prototype. [Selective release decision and audio comparisons](../eval/selective/report.md)

#### Preview 0.6.0.2 · layered gunfire

The foreground includes the firearm report, attached impact fragments and associated blast decay. Independent explosions, dialogue and music are preservation controls. This distinction is explicit in the constructed references. An actual mixed waveform supplies no label marking which tail belongs to the shot.

The stereo worklet applies a locally trained per-frequency magnitude mask from past spectra and four future hops. It retains the matching **earlier complex spectrum** for reconstruction, uses separate channel histories, and blends an upper-band estimate over 8–9 kHz (the training recordings were band-limited to 8 kHz). Both output branches use the same delay. The 8 ms gain smoothing remains, and a stereo-linked 2.5 ms lookahead limits just the requested added or subtracted component as peaks approach full scale. At 48 kHz the complete fixed DSP delay is 3,192 samples (66.5 ms). The runtime weights appear once, in the worklet. The original r5 dog classifier's optional 250 ms output delay applies to its separate whole-tab path.

Model and offset selection use only the earlier author-split development roster. The final logit offset is 2.4. Independent Chrome playback uses the real packaged renderer in a temporary profile, separately measures firearm body, debris, boom, speech and music, and retains fixed-level paired audio. Projected source gains, error in the upper bands, standalone interference and system output delay are distinct measurements. [Selection and diagnostic plan](../eval/selective-layered/decision.md) · [Measured release decision](../eval/selective-layered/report.md)

Long-term the same detection + gain logic must run inside earbuds / phone audio paths. Therefore the core is a **platform-agnostic engine with a written contract and golden test vectors**; the browser is only the first adapter.

#### Preview 0.6.0.3 · full-band context

The follow-up targets two observed errors: bright attached fragments remain after reducing a shot, and an unrelated explosion is mistakenly included in the target. The development references define the firearm report and its attached tails as foreground, and a separately placed explosion as background, including when both occur within one scene. Temporal proximity alone cannot prove a causal relationship in arbitrary recordings.

The new model learns from credited full-band originals of earlier development sources plus separately registered development recordings. It estimates 193 frequency bands: 0–8 kHz at 62.5 Hz spacing and 8.25–24 kHz at 250 Hz spacing. Low-band magnitude sets the relative-feature normalization. Bands above the native Nyquist frequency supply zeros; frequencies above the model's 24 kHz support are left unchanged. Linear interpolation maps between this physical-frequency grid and the native FFT. The high band is supervised directly instead of copying the 6–8 kHz mask. Embedding/near/far widths are 96/128/128, and the past context extends to 48 frames. Four future hops and matching delayed phase remain. These changes add no DSP delay: at 48 kHz the full renderer remains 3,192 samples / 66.5 ms. Real Chrome and Windows output delay are measured separately.

Training includes actual independent explosion recordings as negative examples, and matched generated fragment/blast distributions both with and without a gun report. Speech, music and percussion are preservation targets. Development refinements include pure explosions, explosions with speech/music, target-only reports, and physical-window/bandwidth variations approximating 16/44.1/48 kHz adapters. A training-only report-mask head teaches the shared near-context representation to distinguish firing reports from attached tails; that head is not exported or executed. The last refinement retains a 25% procedural-percussion floor and balances target-present/absent examples, after a unit regression exposed forgetting of these negatives. Calibration uses the declared development split only, reporting removal and background damage together. Prior r2–r5 holdouts remain sealed. The prior selective-layered scenes are now known regression diagnostics; a newly registered, source-disjoint scene suite is evaluated only after a source/settings freeze. Its small constructed scope cannot establish a natural-stream false-duck rate. Results and unchanged-reference comparisons belong in `eval/selective-context/`.

The component mixer, 8 ms user-control smoothing, 2.5 ms component peak protection, aligned dry fault path, Korean/English UI, and 0–200% control retain their contracts. Dense matrix accumulation uses four independent double-precision sums; independent quantized-model parity vectors verify the exported arithmetic. Native-rate frequency mapping does not establish temporal generalization: fixed frame offsets represent different time spans at 16, 44.1 and 48 kHz. Training and real Chrome quality evaluation use 48 kHz; numerical vectors at other rates verify the adapter only. The archive includes one local model in the worklet, no evaluation audio, and forbids network connections by CSP. The versioned ZIP and a clean offline rebuild must match byte for byte before delivery.

The final development-only offset is **0.65**. The source roster contains 327 recordings (313 native 44.1 kHz originals and 14 explicitly marked 16 kHz fallback backgrounds). Validation authors remain excluded from fitting. Coarse and finer bias grids, discarded candidates, and the percussion regression are retained in the [training record](../eval/selective-context/training-method.md). The research criterion allows at most 0.5 dB loss of median target strength versus v3 while requiring improved high-band fragment suppression and independent-explosion precision, median background and delayed-explosion changes within 1 dB, and separately bounded percussion damage. It does not replace the absolute quality gate: the chosen model still exceeds the independent-explosion tail-error budget on development. [Frozen development selection](../eval/selective-context/model-selection.json) · [Chrome protocol](../eval/selective-context/protocol.md) · [Measured report and release decision](../eval/selective-context/report.md)

## 2. Scope

### In the original eight-class MVP
- Chrome / Edge (Chromium, Manifest V3) extension.
- Works on any site that plays audio in a tab (YouTube, Twitch, Naver TV, news sites, generic HTML5), including cross-origin media.
- 8 selectable sound classes (§6), each with action `mute` or `reduce to N%`.
- Per-tab activation by clicking the toolbar icon (Chrome requires a user gesture for tab capture).
- All processing local. Zero network calls at runtime.

### Outside the original eight-class MVP
- Sending any audio, or any derived feature, off the device.
- Product copy is limited to its audio behavior. Allowed claim: "reduces the sounds you choose."
- Touching ad segments differently from content (no ad-specific logic at all).
- Accounts, login, payments, server backend (added after MVP is validated).
- Firefox, mobile and desktop system-wide audio are later phases (§12). The separate selective preview tests source separation for gunfire.

## 3. Platform decision (why tabCapture, not page-level Web Audio)

| Option | Result |
|---|---|
| Content script + `createMediaElementSource` on page `<video>` | Outputs silence for cross-origin media; fails on many sites. Rejected for MVP. |
| **`chrome.tabCapture` → offscreen document → process → play** | Captures the tab's full audio mix on any site; capturing a tab suppresses its direct output so only our processed signal is heard; extension-origin offscreen document can run WASM and workers. **Chosen.** |

The AudioContext is the captured tab’s playback path. A classifier or analysis fault applies the configured safe gain while the capture persists. Explicit Stop ends capture and Chromium restores ordinary tab playback.

## 4. Architecture

```
[toolbar click]
   │
service worker ── chrome.tabCapture.getMediaStreamId({targetTabId})
   │                                   │
   └── creates/talks to ──► offscreen document (reason: USER_MEDIA)
                                   │ getUserMedia({audio:{mandatory:{chromeMediaSource:'tab', chromeMediaSourceId}}})
                                   ▼
                          MediaStreamAudioSourceNode
                                   │
                         ┌─────────┴──────────┐
                         ▼                    ▼
                 DelayNode(preDelayMs)   AudioWorkletNode "tap"
                         │                 (sends native-rate PCM → engine via MessagePort)
                         ▼                    │
                  GainNode "duck" ◄──── engine.gainTarget (setTargetAtTime)
                         ▼
                  ctx.destination
```

- **Audio path** (DelayNode → GainNode → destination) never waits on the model. The model only moves the gain.
- **Analysis path** (AudioWorklet tap → engine) runs in the offscreen document; the classifier runs in a dedicated Worker inside the offscreen document.
- `preDelayMs` default **0**. User option 0–250 ms: delaying audio gives the detector a head start (less leak) at the cost of audio arriving slightly after picture. Show this tradeoff in the UI text.

## 5. Engine contract (portable core)

Package `packages/engine` — TypeScript, **no DOM / no browser API imports**, pure logic on `Float32Array` frames. This contract is what a future C/Rust port for phone or earbud firmware must reproduce, verified by the same golden vectors.

### 5.1 Inputs
- `pushFrames(samples: Float32Array, sampleRate: number, tMs: number)` — mono, any rate; engine resamples internally to 16 kHz for the classifier and keeps the original rate for transient detection.
- `pushDetection(d: Detection)` — results from the classifier adapter (async).

```ts
type ClassId = 'scream'|'gunshot'|'explosion'|'chewing'|'dog_bark'|'siren'|'baby_cry'|'glass_break';
interface Detection { tStartMs: number; tEndMs: number; scores: Partial<Record<ClassId, number>>; topFamily?: 'speech'|'music'|'other' }
interface ClassRule { enabled: boolean; action: 'mute'|'reduce'; level: number /* 0..1, ignored for mute */; threshold: number /* 0..1 */ }
interface EngineConfig {
  rules: Record<ClassId, ClassRule>;
  transientGuard: {
    enabled: boolean; riseDb: number; hfRatio: number; minDbfs: number;
    holdUntilClassifiedMs: number;       // 1100
    impact?: { minDbfs: number; riseDb: number; corroboration?: { localRiseDb: number; highRiseDb: number } };
    spectralImpulse?: { minDbfs: number; immediateShare: number; decayShare?: number; decayDb?: number;
                        loud?: {minDbfs:number; share:number} };
    contextEvidence?: {brightHighRiseDb:number; impactNovelShare:number};
    attackMs?: number;                  // 7 in r3, falls back to engine attack when omitted
  };
  confirmation?: { otherWindows: number; familyWindows: number; instantMargin: number; maxGapMs: number;
                   contextHoldMs?:number; priorSupport?: {fraction: number; required: number; contextOnly?:boolean} };
  attackMs: number;   // default 15
  holdMs: number;     // 250 ms, with causal expiry described below
  detectionEndOffsetMs: number; // 0 or 500, fixed on dev
  releaseMs: number;  // default 300
  safeLevel: number;  // default 0.2 — used on engine fault
}
```

### 5.2 Output
- `gainTarget(): { value: number; timeConstantMs: number; reason: Reason }` polled every render quantum (or on change).
- `Reason = 'pass' | 'rule:<ClassId>' | 'transient' | 'fault'`.

### 5.3 Gain state machine
```
PASS ──(rule hit meets confirmation policy)──► DUCK(level = min over hit rules; mute = 0)
PASS ──(eligible onset)──► GUARD(min level among enabled rules for that path)
GUARD ──(enabled classifier rule hit)──► DUCK
GUARD ──(1100 ms without confirmation)──► RELEASE
DUCK ──(last applicable rule expires)──► RELEASE ──► PASS
ANY ──(classifier missing >1500 ms during audible input, or worker failure)──► FAULT(safeLevel)
FAULT ──(2 fresh ordered results)──► normal rule evaluation
```

The guard defaults ON. Analyze consecutive 10 ms mono frames at the capture rate. Each path uses the minimum gain of its own enabled rules, with mute contributing zero. A path with no applicable rules stays inactive. Unconfirmed onsets expire after 1,100 ms. A classifier confirmation hands control to enabled classifier rules.

- **High-frequency onset** applies to scream, gunshot, explosion and glass break. Require all three conditions in the same frame: RMS at least −18 dBFS, rise of at least 24 dB above the preceding 1,500 ms median RMS, and at least 0.55 of the periodic-Hann spectrum energy strictly above 2 kHz. On startup, use available history and seed the first frame with its own RMS. Numerical silence is −240 dBFS.
- **Low-frequency impact** applies to gunshot and explosion. Subtract a 30 Hz one-pole low-pass from the sample and low-pass the residual at 250 Hz. Require band RMS ≥−18 dBFS and a band rise ≥15 dB. In the same 10 ms frame require either broadband RMS rise ≥27 dB or estimated energy above 2 kHz rising ≥18 dB. Each rise uses its own strongest preceding frame 30–120 ms earlier and a −60 dBFS reference floor. The estimated high-band level is broadband RMS dBFS plus 10 log10 of the Hann spectral energy fraction (fraction floor 1e−16). Wait for three history frames and disable the impact path at Nyquist ≤250 Hz. Discontinuities reset the filters and histories.
- If the latest valid classifier window's global top category belongs to Speech or Music, increase every required rise by 6 dB. Apply qualifying rising edges on the current audio clock. The two guard paths still target only their applicable enabled rules. [Portable filter equations](../packages/engine/README.md)

**Classifier confirmation.** Score every selected class against its current sensitivity threshold. In Speech/Music context, the matched class needs five consecutive above-threshold windows to start a rule reduction. A score ≥min(1, threshold + 0.20) acts immediately. In other context a single above-threshold window suffices. Once admitted, each consecutive positive maintains that class. A below-threshold or missing class score clears its evidence. A >150 ms gap between classifier window ends or a fault breaks the streak. Reconfiguration invalidates evidence for changed comparisons. Existing configurations without the optional confirmation field retain single-window behavior. Keep raw classifier hits, admitted rule starts and the audible gain endpoint distinct in evaluation.

The downward gain time constant is 7 ms on either guard and on classifier-confirmed transient rules, including when the guard is OFF. Other classifier attacks and fault entry use 15 ms. A reduction from 1.00 toward 0.15 reaches 0.20 in 19.83 ms at a 7 ms time constant. Release uses 300 ms. Without impact corroboration the configured legacy low-band detector still operates. Omitting the entire impact path or the transient attack field preserves the earlier branch set or attack, respectively.

Each newly admitted classifier hit applies on arrival. The estimated event end is its window end minus 500 ms, chosen on r2 dev after hop-only mean overrun measured 1,152.4 ms. The first nonconfirming result can release a hit whose estimated end has passed. A 250 ms stale-positive cap also bounds a stalled result stream. All changes act on future playback samples.

### 5.4 Golden vectors
`packages/engine/test/golden/*.json`: each = input frames (or a reference to a WAV) + scripted detections + config → expected gain envelope sampled every 10 ms (tolerance ±0.02). Any port must pass these.

### 5.5 R5 research configuration

Candidate B adds a spectral impulse path for gunshots, explosions and breaking glass. On the same 10 ms frames it measures the fraction of 250–6,000 Hz bins gaining at least 12 dB over their recent per-bin maximum. The reference covers frames ending 30–120 ms earlier. It normalizes power to a 62.5 Hz bandwidth, applies a per-bin power floor and requires sample rate ≥12 kHz. At ≥−24 dBFS it admits a 90% novel-bin onset immediately. A 70% onset can also qualify after a measured 6 dB decay within 30 ms. The engine acts at confirmation time. The new path shares the guard switch, applicable rules' minimum gain and 1,100 ms hold.

The preview keeps an eight-window bit history per enabled class. Five scores at or above half the selected threshold can support admission when the current window reaches the full threshold. Faults, cadence gaps and relevant setting changes clear accumulated evidence. It uses the bundled YAMNet stream once. A standard build uses the committed release calibration. The separate preview build applies its named calibration only while bundling. [Preview settings](../tools/eval/r5-candidate.mjs) · [Portable implementation](../packages/engine/src/index.ts)

Candidate C is the handoff preview. It uses a 5 ms downward time constant for transient-rule and guard gain changes. A loud broadband onset at ≥−15 dBFS can qualify at 75% novel bins. During a competing Speech/Music window the bright path also needs a 12 dB high-band rise, and the low-impact path needs at least 25% novel bins. Weak classifier evidence is checked against a 500 ms history of competing families with a context-specific support rule. The 100 ms hop and all Med thresholds are shared with r4. The loud shortcut increases the number of acoustic starts on clipped inputs. Test the signed-off configuration and its input-level dependence separately in future work. [C settings](../tools/eval/r5-candidate-c.mjs) · [Selection before auxiliary replay](../eval/r5/precision-selection.md) · [Measured operating conditions](../eval/r5/preview-engine.md)

## 6. Detector

- Model: **YAMNet** (AudioSet, 521 classes, 16 kHz, 0.975 s window) via **MediaPipe Tasks Audio for Web** (`@mediapipe/tasks-audio`, windowed `AudioClassifier.classify` in a dedicated worker). Model `.tflite` and WASM files bundled in the extension (MV3 forbids remote code).
- Hop: run on a sliding 0.975 s window every **100 ms** (1600 samples at 16 kHz).
- Adapter `packages/detector-yamnet` maps YAMNet labels → `ClassId` (score = max over mapped labels):

| ClassId | YAMNet display names (verify exact strings against the bundled label map) |
|---|---|
| scream | Screaming; Yell |
| gunshot | Gunshot, gunfire; Machine gun; Cap gun |
| explosion | Explosion; Burst, pop; Boom |
| chewing | Chewing, mastication; Biting |
| dog_bark | Bark; Dog; Bow-wow |
| siren | Siren; Police car (siren); Ambulance (siren); Civil defense siren |
| baby_cry | Baby cry, infant cry; Crying, sobbing |
| glass_break | Shatter; Glass |

- Detector is behind an interface (`Detector.classify(frames16k) → Detection`) so it can be swapped for a custom small model later without touching the engine.
- Both browser and native evaluation use the maximum over mapped scores for each class. The browser worklet emits 10 ms chunks. The offscreen page sends 1,200 samples first, then 1,600 per packet. Every 975 + 100k ms window ends at a packet boundary. At the normal 10 ms tap the last samples arrive 5 ms after that boundary. A timestamp gap, worker restart or dropped packet realigns the stream. At most five packets are pending (up to 500 ms of audio). After the first complete 15,600-sample window there is one classifier result per 1,600 input samples. A worker backlog discards complete packets and a capture-clock gap resets its window. They independently retain the globally highest of all 521 categories for the Speech/Music test, including ontology descendants. The window and hop schedules use capture timestamps.

### 6.1 Frozen Med thresholds

| Class | Med predicate on the mapped YAMNet score |
|---|---|
| scream, baby_cry | ≥ 0.05 |
| gunshot | > 0.26171875 |
| explosion | > 0.19921875 |
| chewing, dog_bark, glass_break | > 0.1484375 |
| siren | > 0.109375 |

The engine uses inclusive comparisons throughout. For a strict boundary in this table, the stored Med is the next binary64 value above the displayed model score. Preserve that strict comparison when porting to float32. The exact values live in [the calibration file](../packages/engine/src/calibration.json). For Low and High, add or subtract 0.10 and clamp to 0.05–0.90; tier cutoffs are rounded to eight decimal places. A high-sensitivity cutoff equal to Med at the clamp is valid.

## 7. Extension structure (MV3)

```
apps/extension/
  manifest.json        permissions: tabCapture, offscreen, storage, activeTab, scripting
                       content_security_policy.extension_pages: "script-src 'self' 'wasm-unsafe-eval'; object-src 'self'; connect-src 'self'"
  src/sw.ts            service worker: icon click → toggle tab; manage one offscreen doc; route messages
  src/offscreen.html/ts audio graph + engine + detector worker
  src/worklet/tap.ts   AudioWorkletProcessor transferring native-rate 10 ms mono blocks on a MessagePort
  src/overlay.ts       user-activated page feedback in an isolated world
  src/popup/           settings, comparison control, per-tab event history
  assets/models/       yamnet.tflite + mediapipe wasm
```

- One offscreen document, multiple tabs supported (one graph per tab). MVP may limit to **3 active tabs**; beyond that, show "limit reached".
- On tab close / navigation that ends the capture stream: tear down that tab's graph.
- The toolbar badge is per tab. Inactive is clear, ready is green, audible ducking is amber and fault is red. Show every duck, retain amber through recovery and for at least 400 ms after onset. Stop clears the badge; fault takes precedence. Reserve throttling for nonessential notifications.
- An offscreen graph owns its session history. Count a classified reduction once per event; repeat windows of the same continuous event share an ID. Keep guard-only onsets separate, then promote an onset to its confirmed class without double counting. Retain at most five recent events and per-class counts while a capture session exists. When the page exposes a playing video, record its time; otherwise record local event time. Closing a popup retains session data; ending capture clears it.
- Toolbar activation grants temporary activeTab access. On the first reduction, use scripting to inject an isolated, top-frame listener for the indicator and the available video time. Turning the indicator off hides its pixels while retaining timestamps. Show a noninteractive top-right overlay for 1.5 seconds on a live reduction, with the class name in the UI language and the selected output percentage, for example “총성 · 15%”. An unresolved guard shows its generic name. Confirmation replaces its text. Position and dismiss the indicator without taking focus or capturing pointer input. Feedback failure on a restricted page must leave captured audio running.
- The popup comparison control leases a bypass to the current graph while held. Continue classifying during comparison. Ramp to unity and resume the current engine target on release, pointer cancellation, focus/visibility loss or popup disconnect. Expire an abandoned hold after three seconds without a heartbeat. A pipeline fault takes priority and applies safeLevel. Comparison does not produce duplicate reduction counts.

## 8. Settings UI (popup)

- Master toggle for this tab.
- 8 class rows: checkbox, action (Mute / Reduce), level slider (0–100%) when Reduce, sensitivity (class-specific Med; Low = Med + 0.10 and High = Med − 0.10, with Low/High clamped to 0.05–0.90).
- Presets: "Startle" (scream, gunshot, explosion, glass_break; reduce 15%), "Eating sounds" (chewing; mute), "Pets & sirens" (dog_bark, siren; reduce 30%), "Custom".
- Persist sensitivity by tier. When opening v1 settings map 0.60/0.45/0.30 to Low/Med/High before applying the class thresholds. Preserve the existing action, gain level, guard selection and delay.
- Advanced (collapsed): pre-delay ms, sudden-loud guard on/off, page indicator on/off (default ON).
- The popup shows all eight class counts for the current tab, its last five reductions (video timestamp if available), and the hold-to-compare button “원본 듣기” / “Hear original”. Mouse, touch, Space and Enter are supported. Display the configured level as remaining volume; a muted rule reads 0%.
- Live line: "Last action: reduced 'scream' at 12:03:41".
- Copy language: Korean and English strings; Korean is the default UI language. Korean strings are written by Codex in plain Korean and listed in `_locales/ko/messages.json`.
- Design: simple and dense, not a design deliverable; visual polish is handled separately by the owner.

## 9. Development and sealed validation

### R5

Before evaluating any Hush predictions on the natural scene partitions, blind reviewers mark actual target intervals (including game audio) and ambiguous intervals. Spoken references to sounds are ordinary speech. WAV names in the listening interface reveal neither genre nor title. Keep review queues, provenance, independent reviewer qualifications and signed-off file digests separate. A pending file contributes no verified negative exposure. Complete natural dev first, then measure guard and classifier starts separately. On an all-rule run, the first crossing below gain 0.95 is attributed to the command starting that episode. Count starts on reviewed clean time as false and separately report starts during target or uncertain intervals. Exclude the union of target and uncertain time from the clean denominator. Report guard ON and OFF, time reduced, and per-genre exposure.

Evaluate isolated positives with only their rule enabled. Independently compare matched +9 dB mixtures prepared from reviewed clean portions of each partition. A successful mixed trial starts at gain ≥0.95 at onset, receives a new command during the label and reaches gain ≤0.20 by offset. Report conventional endpoint coverage and the count reaching the strict endpoint by 150 ms as separate measures. Require r5 to match or exceed r3 and r4 strict hit counts on identical inputs. For isolated A2 compare r5 to r4 per required class, with a floor of 0.70 each.

Commit the blind reference, source manifests and the mixture assignment before diagnosis on natural dev. Verify both independent manifests, clean source commit and passing development results before the one-shot holdout. Only the frozen invocation may classify new holdout WAVs. On that pass r3, r4, r5 and guard conditions share native classifier outputs and arrival times. [Decision protocol](../tools/eval/r5-protocol.json) · [Evaluator](../tools/eval/r5-run.mjs) · [Mix recipe](../tools/eval/r5-mix-policy.md)

Published independent human labels may support an auxiliary development comparison on licensed recordings with exhaustive class coverage. Exclude ambiguous co-labels and publish their count. For auxiliary mixtures, register placements and exclusions before scoring and give both feasible and intended denominators. An authenticated game-asset match can establish the presence of that specific effect. It certifies zero negative exposure. Neither kind of auxiliary check replaces the balanced natural-scene reference or authorizes a holdout run. [Conversation supplement](../eval/r5/supplement.md) · [Paired background experiment](../eval/r5/supplement-mix.md) · [Waveform authentication](../eval/r5/asset-match.md)

Preflight checks that the credited waveform and duration match the anonymous queue, clips do not double count any original time, mixture sources and label bounds agree, and all genres have sufficient clean exposure. An authenticated dev event conflicting with a completed blind reference must be adjudicated before inference. The preflight verifies the development summary against individual rows and binds it to the engine, classifier, browser/worker sources, actual MediaPipe runtime, scoring code and preregistered protocol. Require an unused receipt, result, completion marker and journal. After reserving the single attempt, verify all holdout WAV digests before classification. [Freeze checks](../tools/eval/r5-freeze-checks.test.mjs)

### Archived r4 method

Lock a new development corpus and independently selected r4 holdout before seeing model outputs. Use the prior splits' credits and hashes for exclusion. During tuning, read only development WAVs and development results. First replay the pinned r3 engine on the new dev, attributing each episode to its initiating gain command and measuring actual attenuation. Separate transient-guard triggers from classifier hits. Use matched guard-OFF and baseline replays, per-class A2 recall, in-event 0.20 endpoint coverage and four-class A4 to check the tradeoff.

Freeze model, parameters, production implementation, scoring code, source policy, source manifests and WAVs together before opening new holdout PCM for inference. The evaluator verifies the new dev gate, source separation and freeze, then creates a durable exclusive receipt. Classify each new window once and use those exact scores and delivery times for r4 and r3. Enable all eight rules on negatives and only the labeled rule on each positive. A negative episode begins at gain <0.95 and ends on recovery to 0.95. Report episode counts, duration under the threshold and the longest uninterrupted interval. A4 pools scream, gunshot, explosion and glass break, with missed endpoints sorted last. Native inference and the 5 ms portable clock are measured separately from the browser. Ground truth on positives is source placement; negative excerpts carry broad source labels. [Detailed protocol](../tools/eval/r4-protocol.json) · [Single-pass procedure](../tools/eval/r4-holdout.md).

## 10. Release gate

| Row | r5 criterion |
|---|---|
| A1 | All portable goldens pass. |
| A2 | Recall ≥0.70 separately for scream, gunshot, explosion and chewing on the new holdout. Retain each required class's hit count relative to pinned r4 on identical dev and holdout samples. Report actual gain endpoints separately. |
| A3 | Guard ON ≤2 false duck starts per 10 reviewed clean minutes, all eight classes. Require ≥30 clean minutes in total, ≥8 per genre and ≤10% uncertain time. Report guard OFF and true starts by cause. |
| A4 | Median leak across all four transient classes ≤150 ms with guard ON. Report each class, the denominator and the number reaching target within 150 ms. |
| A5 | Report leak for the other four classes and mean overrun. |
| A6 | Median added browser playback latency ≤100 ms across three fresh profiles with the r2-selected capture settings and pre-delay zero. |
| A7 | Report CPU per logical core and hardware during 30 minutes of verified captured YouTube playback. Desktop and laptop measurements are distinguished. |
| A8 | Verify captured audio and advancing media on YouTube, Twitch, one news player and Naver TV or Chzzk. Record the actual gunshot indication, native toolbar badge and live popup. |
| A9 | After a real classifier termination, measured gain reaches the safe-level band within 1,500 ms. |
| A10 | Zero attributable off-device requests during capture, local inference and restart. |
| A11 | Loadable unpacked extension, manifest-at-root ZIP, bundled model and WASM, zero fixture audio and an independent offline build matching the delivered SHA-256. |

A1, A2, guard-ON A3, A4, A6 and A9–A11 determine shippability. A5, laptop CPU and site compatibility entries retain their own measurements. An A2 comparison to percentages on a different corpus does not isolate an algorithm change; report same-window paired decisions as well.

## 11. Evaluation integrity

Keep r2, r3 and r4 holdouts sealed against tuning. If the r5 holdout influences a development decision, stop and record the incident. An interrupted one-shot receipt consumes the split. Report failed gates without altering parameters on the holdout. Missing independent reference labels leave A3 and the new paired-background gate unverified. Keep the local fault, external-request and package-integrity gates mandatory.

## 12. After MVP (not in this build)

1. Chrome Web Store release + simple paid tier (all classes / presets) — first revenue.
2. YouTube-only "zero-leak" mode: hidden same-origin clone `<video>` playing ahead to pre-classify (spike; needs measurement).
3. Speech-preserving mode (source separation) — research code exists (UW Semantic Hearing 2023, Aurchestra 2026); browser port via ONNX Runtime Web + WebGPU.
4. Windows system-wide app (all apps, not only browser).
5. Android (Firefox for Android extension first; native app later).
6. Earbud / phone-tethered engine: port `packages/engine` per the contract, validate with golden vectors; on-device extraction model.

## 13. Repo layout

```
selective-hush/
  packages/engine/            # portable core + golden vectors
  packages/detector-yamnet/   # Detector impl + label map
  apps/extension/             # MV3
  tools/eval/                 # harness
  fixtures/                   # eval-only audio + labels + SOURCES.md
  eval/                       # generated reports
  docs/DESIGN.md              # this file
```
Tooling: pnpm workspace, TypeScript strict, Vitest, Vite (or esbuild) for the extension bundle. No paid services.
