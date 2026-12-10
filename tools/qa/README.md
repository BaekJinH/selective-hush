# Chromium audio verification

Run after the normal build. Pass a Chromium executable that can load unpacked extensions. The harness creates a fresh profile under the ignored `work/` directory and opens a loopback-only test page. It resolves the loaded extension ID and allowlists it for tab capture in this isolated QA browser. It exercises the same service-worker toggle and offscreen audio graph used by the popup.

```powershell
$env:HUSH_QA_RECORD = '1'
node tools/qa/local.mjs dist/extension $chromium $licensedDevWav
```

The harness kills the actual classifier Worker with `terminate()`. A parallel test-only tap samples the output of the production gain node. Diagnostic CDP instrumentation collects context and dedicated-worker requests, plus a Chromium process-wide NetLog. The distilled evidence lists bundled requests separately from off-device requests. Raw profiles and net logs stay in `work/`. Screenshots and the 30-second local player screencast cover only this synthetic test page. Its gain-state overlay is driven by live extension RPC and its audio is captured after gain. The bark audio is “Single Bark.wav” by Puniho, CC BY 3.0. The filename, source link, license, and fixture transformation are in `fixtures/SOURCES.md`.

For the final shipped-build fault regressions start a fresh shell, set `$env:HUSH_QA_FINAL='1'`, and run `node tools/qa/local.mjs dist/extension $chromium`. This mode hashes the packaged service assets, skips the latency trials, holds two genuine classifier results for replay after a forced tap error, and injects a real local worklet module load failure. It saves post-fault gain measurements, track end and capture status, offscreen teardown, network attribution, and both bundle hashes in `eval/evidence/v4/local-final.json`.

## Added latency

On Windows, install the optional test-only recorder in the workspace. Python also needs NumPy and SciPy.

```powershell
python -m pip install --target work/qa-loopback --only-binary=:all: --no-deps process-audio-capture==1.0.0
$env:HUSH_QA_LATENCY = 'default'
node tools/qa/local.mjs dist/extension $chromium
```

`default` uses the shipped extension. `constraints` tries a supported track latency request and disables automatic capture processing. `min-context` requests a 1 ms AudioContext latency hint. These two experiments run exclusively inside the harness. A value such as `default-repeat-2` repeats the default with a fresh profile and separate report. None of the latency trials use headless mode or audio buffer overrides.

Seven pairs of short tones share a nominal playback schedule per phase. The 800 Hz tone comes from the source tab and the 2.2 kHz control comes from a separate, uncaptured context in the same browser. First the tab plays directly, then it plays through tab capture and the packaged extension at pre-delay zero. For the browser metric, the direct phase aligns the two contexts' output timestamps. The capture phase measures the first audible sample at the production gain output against the control, using the output device timestamps reported by Chromium. Added latency is the difference of those median offsets. Multiple fresh-profile trials expose variation in capture buffering and clock alignment.

For r3, run `default-1`, `default-2` and `default-3` sequentially in fresh profiles. The capture-track settings were retained in r2. Use the median of the three default browser-clock differences for A6 at zero pre-delay, guard ON. Each trial records classifier window cadence as well as output timestamps.

The optional Windows recorder uses WASAPI **include-process-tree** for the isolated Chromium PID in each phase. It never selects a device-wide or exclude-process recording mode. Source/control onsets are also measured directly in this waveform if it contains both tones. A null device value indicates insufficient pairs. Check both onset arrays before interpreting that measurement. Acoustic speaker output is outside the browser measurement.

## Popup, live players and renderer CPU

The Python probes use Playwright, Pillow and psutil. Install these in the QA environment. The YouTube recording also requires FFmpeg on PATH. Supply a Chromium executable supporting the DevTools Extensions domain. Each run opens its own temporary profile. These dependencies and probes are outside the release.

```powershell
python tools/qa/popup_tabs.py --help
python tools/qa/sites.py youtube --chromium $chromium
python tools/qa/sites.py news --chromium $chromium
python tools/qa/sites.py naver --chromium $chromium
python tools/qa/sites.py twitch --chromium $chromium --url $liveTwitchChannel
python tools/qa/cpu_youtube.py --browser $chromium --source '<third-party-video-url-removed>' --loop
```

For a site run, a moving media clock and nonzero post-gain RMS establish playback through the captured tab. The YouTube recorder adds a strip with sampled engine state, gain and output RMS. Screen samples come from the tested page. Audio comes from the extension gain output through a measurement-only recording branch.

The Windows CPU probe identifies the offscreen/worker renderer PID via Chromium tracing. It measures user plus kernel CPU seconds divided by elapsed wall seconds and reports both one-core and machine-normalized percentages. A loop counts only when its media-time progression agrees with wall time. The probe records decoded audio bytes and input RMS, closes the settings popup and uses a silent AudioContext output sink during the long run. The scored duration is 1,800 seconds of verified YouTube playback.

To exercise an installed browser binary on a local test page, use `python tools/qa/brands.py <executable> chrome` or replace the final argument with `edge`. The Chrome probe uses developer mode in its disposable profile. The resulting JSON reports the tab capture state and last gain action.

## r2 feedback

The production page listener is installed under the user's toolbar grant. The popup probe checks a generated 4.4 kHz onset, the actual page indicator, amber badge, popup counters, and the post-gain response to holding and releasing the comparison button. It turns off the indicator and checks that session tracking continues. The live-site film uses a public gunshot-sound video, Startle/Med, guard ON and the default 15% gain. The playback page owns its media requests. The extension runs locally.

## r3 dev timing probe

`python tools/qa/dev_latency.py --browser <chromium> --extension <unpacked directory> --revision r3` plays the first two dev-manifest gunshots and explosions through a real captured tab. The file list is fixed in the probe. Run the same command on the r2 ZIP with `--revision r2` for the comparison. The production input and output each feed a separate copy of the bundled 10 ms tap; a quiet marker anchors the annotated onset to the input clock. A missing in-event output endpoint stays missing.

`python tools/qa/rebuild.py --commit <full freeze SHA>` exports committed production/build files and performs an independent offline ZIP rebuild. It uses the repo's populated pnpm store and compares both archives byte for byte.

`python tools/qa/r3_summary.py` validates the versioned ZIP, freeze, single-pass result receipt and saved browser evidence, then prints the gate JSON. Use `--write` to refresh the archived `eval/report-r3.json`. This command can inspect a consumed holdout without opening any WAV or running inference.

For r4 use `python tools/qa/r4_summary.py`. The default prints the verified gate JSON and `--write` updates `eval/report.json`. Pass `--corpus r4-dev` to the development timing probe to use the new source list.
