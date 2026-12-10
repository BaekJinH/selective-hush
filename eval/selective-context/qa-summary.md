# Native Chrome quality checks — 0.6.0.3

**HOLD.** Several unwanted-explosion and fragment measurements improved, but the frozen candidate did not meet the source separation and background preservation gates. All results below use installed Google Chrome **157.0.8103.50**, temporary profiles and ZIP-extracted production files. The candidate archive stayed `f9149d2f5fad2926a0713dad5a413189a2898f07fe082000419bb47db6d1b262`, production source `f5f1c3de78d6d94d6325baba6d45e4a290e8eeaa`. No model or parameter changed after these captures.

## Fresh constructed validation

Nine eight-second sources give **72 seconds of unique input**. Both archives received 36 scene/gain conditions (100%, 15%, 0%, 200%). Baseline `contextv3fixed` has 34 registered conditions and two UNVERIFIED; candidate `contextv4` has 35 registered conditions and one UNVERIFIED. Technical re-takes produce 42 and 37 recorded takes respectively, or 632 seconds of playback. These are not independent natural negative minutes and cannot establish a false-event rate per ten minutes.

The interrupted baseline's already captured original-mode inputs were reused by hash. Baseline original/reduce `only-debris` remain UNVERIFIED; candidate boost `only-debris` remains UNVERIFIED. Both prescribed technical takes were retained for each failure. The [clock amendment](clock-amendment.md) and complete [baseline receipt](contextv3fixed/capture-receipt.json) / [candidate receipt](contextv4/capture-receipt.json) preserve all diagnostics. Any original-mode dry/wet mismatch would have stopped the test. All 18 paired original-mode outputs were sample-exact after compensating 3,192 DSP samples at 48 kHz (66.5 ms), including source-unregistered takes. The candidate had zero saturated samples and a maximum wet peak of 0.473251.

| 15% measurement | Earlier 0.6.0.2 | Candidate 0.6.0.3 |
|---|---:|---:|
| Rifle scene: combined target | −2.189 dB | −2.338 dB |
| Rifle scene: recorded casing debris above 8 kHz | −1.717 dB | −2.516 dB |
| Rifle scene: dialogue / music | −0.434 / −0.591 dB | −1.123 / −1.192 dB |
| Burst scene: combined target | −0.807 dB | −0.404 dB |
| Burst scene: recorded casing debris above 8 kHz | −1.060 dB | −0.434 dB |
| Burst scene: dialogue / music | −0.101 / −0.309 dB | −0.112 / −0.212 dB |
| Separate explosion during dialogue/music | −4.530 dB | −1.162 dB |
| Standalone unrelated explosion | −8.914 dB | −3.201 dB |
| Standalone dialogue / music | −0.00026 / −0.164 dB | −0.02191 / −0.222 dB |
| Casing without any gun report | UNVERIFIED | −0.014 dB |

Neither fresh compound scene reaches six dB combined-target reduction or six dB high-frequency casing reduction. Rifle dialogue and music exceed the ±1 dB limit. The separately timed and standalone explosion both still exceed ±1 dB, so reduced false attenuation is not complete preservation. At 200%, target increases are +2.169 and +0.379 dB; neither meets +3 dB. Only three of the six no-gun preservation checks pass on every energetic source: isolated casing, dialogue and music. Aggregate mix level can hide damage to individual sources in the two report-removed counterfactuals; their attached blast waveforms still change by −2.313 and −1.200 dB respectively.

See [full paired table](chrome-comparison.md), [all numerical gates and media hashes](chrome-pair.json), and [listening page](listen.html). The three 25-second files use original 0–8 s, earlier output 8.5–16.5 s and candidate output 17–25 s, at one fixed playback scale:

- [Rifle and recorded casings](compare-rifle-linked-original-old-new.wav)
- [Burst and separate explosion](compare-burst-and-independent-original-old-new.wav)
- [Standalone unrelated explosion](compare-only-unrelated-explosion-original-old-new.wav)

## Historical seven-scene regression

Both archives completed all 28 conditions on their first take using the original registered evaluator. This is known regression evidence, not a new holdout. [Earlier data](regression/contextv3/chrome.json) · [Candidate data](regression/contextv4/chrome.json)

| 15% measurement | Earlier | Candidate |
|---|---:|---:|
| SMG combined target / fragments | −3.08 / −1.35 dB | −2.02 / −2.32 dB |
| SMG dialogue / music | −1.68 / −0.97 dB | −1.35 / −0.72 dB |
| Pistol combined target / fragments | −2.95 / −1.40 dB | −3.66 / −4.81 dB |
| Pistol dialogue / music | −0.88 / −0.61 dB | −2.03 / −1.39 dB |
| Independent mine explosion | −10.782 dB | −3.483 dB |
| SMG tail high/low imbalance above ideal | +7.342 dB | +5.564 dB |
| Pistol tail high/low imbalance above ideal | +7.134 dB | +4.685 dB |

The high-frequency imbalance decreases in both old scenes. One total firearm result becomes weaker and the stronger pistol result damages more dialogue and music. Neither scene simultaneously meets the target and both-background limits. Historical body-only attenuation also becomes weaker (−7.809 → −3.025 dB), so fragment gains must not be presented as universal firearm improvement.

## Requested YouTube non-target check

The supplied [barking video](<third-party-video-url-removed>) played successfully in one bounded visit, HTTP 200. The first 30 seconds were measured at 100% and 15% using simultaneous pre/post taps. The original mode was sample-exact. At 15%, total audible level changed **−0.956018 dB**; **119 of 2,172 audible 10 ms frames** moved by more than three dB and **74** fell by more than six dB. Thus the gunshot-only candidate does alter portions of this non-target example. This is an aggregate preservation check, not a dog classifier/separation or labelled recall result. No video/audio source was downloaded as a fixture or exported from the probe. [Full result](bark-control-v4.json)

The three technical source-registration failures, unknown mechanism of their residual waveform mismatch, constructed-mixture scope, and 16 kHz origin of the two speech references remain explicit limitations. The held-out r2–r5 corpora stayed closed. No failed test result was used to change the model, offset, gain, source waveform or acceptance threshold.
