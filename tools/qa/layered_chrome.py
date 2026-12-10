"""Capture registered compound firearm scenes from an actual local Chrome extension."""
import argparse
import asyncio
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from playwright.async_api import async_playwright
from scipy.io import wavfile
from scipy.signal import correlate
from scipy.fft import irfft, next_fast_len, rfft, rfftfreq
from scipy.optimize import minimize_scalar

from layered_stems import EVIDENCE, RATE, WORK, digest, json_write
from selective_playback import Attached, PROBE, add_meter, retrieve

URL = "http://127.0.0.1/layered-development"
GAINS = {"original": 1, "reduce": .15, "mute": 0, "boost": 2}
QA_MODULE = "qa-paired-observer.js"


def reference_delay(reference, captured):
    # The tab capture can return a fractional native-sample offset. Estimate one
    # bounded delay solely on its dry tap. The wet output never enters the fit.
    n = next_fast_len(len(reference) + 64)
    weights = np.full(n//2 + 1, 2.)
    weights[0] = 1
    if n % 2 == 0:
        weights[-1] = 1
    power = rfft(reference, n)*np.conj(rfft(captured.astype(float), n))*weights
    power /= n*np.linalg.norm(reference)*np.linalg.norm(captured)
    phase = -2j*np.pi*rfftfreq(n)
    def corr(delay):
        return float(np.sum(power*np.exp(phase*delay)).real)
    optimum = minimize_scalar(lambda value: -corr(value), method="bounded", bounds=(-.65,.65))
    return float(optimum.x), corr(optimum.x), corr(0)


def shift_reference(values, samples):
    n = next_fast_len(len(values) + 64)
    return irfft(rfft(values, n) * np.exp(-2j*np.pi*rfftfreq(n)*samples), n)[:len(values)]


async def attach_probes(cdp, sw, url=URL, terminal_method=None):
    infos = (await cdp.send("Target.getTargets", {"filter": [{"type": "tab"}, {"exclude": True}]}))["targetInfos"]
    target = next(i for i in infos if i["url"] == url)
    await cdp.send("Extensions.triggerAction", {"id": sw.url.split("/")[2], "targetId": target["targetId"]})
    await asyncio.sleep(2.5)
    infos = (await cdp.send("Target.getTargets"))["targetInfos"]
    off = Attached(cdp)
    await off.attach(next(i["targetId"] for i in infos if i["url"].endswith("/offscreen.html")))
    tab_id = await sw.evaluate('async()=>(await chrome.tabCapture.getCapturedTabs()).find(t=>t.status==="active").tabId')
    await add_meter(off, "dry", "MediaStreamAudioSourceNode")
    if terminal_method:
        await add_meter(off, "wet", "GainNode", terminal_method)
    else:
        await add_meter(off, "wet", "GainNode")
    rate = await off.js("""(async()=>{
      const ctx=meters.dry.node.context; await ctx.suspend();
      await ctx.audioWorklet.addModule('qa-paired-observer.js');
      const recorder=new AudioWorkletNode(ctx,'qa-paired-observer',
        {numberOfInputs:2,numberOfOutputs:0,channelCount:1,channelCountMode:'explicit'});
      meters.dry.node.connect(recorder,0,0);
      for(const gain of meters.wet.nodes)gain.connect(recorder,0,1);
      recorder.port.onmessage=({data})=>{
        if(!meters.dry.collect)return;
        for(const key of ['dry','wet'])meters[key].frames.push({samples:data[key],tMs:data.tMs});
      }; meters.dry.recorder=recorder; await ctx.resume(); return ctx.sampleRate;
    })()""")
    assert rate == RATE, rate
    return off, tab_id


async def record_case(page, off, row, delay, out, working_dir=WORK, *, include_clock=False):
    await off.js("Object.values(meters).forEach(p=>{p.frames=[];p.collect=true})")
    await page.evaluate("""async name=>{const src=playCtx.createBufferSource();src.buffer=tracks[name];
      src.connect(playCtx.destination);await new Promise(resolve=>{src.onended=resolve;src.start(playCtx.currentTime+.25)});}""",
                        row["name"])
    await asyncio.sleep(.45)
    await off.js("Object.values(meters).forEach(p=>p.collect=false)")
    dry, dry_start, dry_rate = await retrieve(off, "dry")
    wet, wet_start, wet_rate = await retrieve(off, "wet")
    rate, encoded = wavfile.read(working_dir / (row["name"] + ".wav"))
    assert dry_rate == wet_rate == rate == RATE and dry_start == wet_start
    reference = encoded.astype(np.float64) / 32768
    i = int(np.argmax(correlate(dry, reference, mode="valid", method="fft")))
    captured = dry[i:i+len(reference)]
    output = wet[i+delay:i+delay+len(reference)]
    assert captured.size == output.size == reference.size
    frac, corr, integer_corr = reference_delay(reference, captured)
    clock = {}
    if include_clock:
        clock = {'inputStartFrame':round(dry_start*rate/1000)+i,
                 'dryPreroll':dry[max(0,i-rate//3):i]}
    np.savez(out, dry=captured, wet=output, referenceDelaySamples=frac, **clock)
    return corr, float(np.max(abs(output-captured))), frac, integer_corr


async def run(browser, archive, label, *, manifest_path=None, working_dir=WORK, gains=None, dry_registration=None,
              unity_mismatch_is_fatal=False, continue_on_alignment_failure=False, initial_records=None):
    assert label.isidentifier(), "Use a simple test run name"
    if manifest_path is None:
        manifest_path = EVIDENCE / "chrome-inputs.json"
    if gains is None:
        gains = GAINS
    rows = json.loads(manifest_path.read_bytes())["cases"]
    paths = {row["name"]: working_dir / (row["name"] + ".wav") for row in rows}
    for row in rows:
        assert digest(paths[row["name"]]) == row["inputSha256"]
    scratch = working_dir / "capture" / label
    scratch.mkdir(parents=True, exist_ok=True)
    if any(scratch.iterdir()) and initial_records is None:
        raise FileExistsError(f"{scratch} already contains a recording; choose a fresh --label.")
    archive_sha = digest(archive)
    completed={(r['mode'],r['scene']) for r in (initial_records or [])}
    assert len(completed)==len(initial_records or []), 'Duplicate resumed capture rows'
    for record in initial_records or []:
        assert record['scene'] in paths and record['mode'] in gains
        assert record['targetGain']==gains[record['mode']]
        for attempt in record['attempts']:
            assert digest(scratch/attempt['tapFile'])==attempt['tapSha256']

    async def route(request):
        requested = request.request.url
        if requested == URL:
            return await request.fulfill(body="<title>Compound gunfire development</title>", content_type="text/html")
        name = requested.rpartition("/")[-1]
        if requested.startswith(URL+"/") and name in paths:
            return await request.fulfill(path=paths[name], content_type="audio/wav")
        return await request.abort()

    with tempfile.TemporaryDirectory(prefix="hush-layered-") as folder:
      extension = Path(folder) / "extension"
      with ZipFile(archive) as z:
        z.extractall(extension)
        assert all(z.read(name) == (extension / name).read_bytes() for name in z.namelist())
      with (extension / QA_MODULE).open("x", encoding="utf8") as f:
          f.write(PROBE)
      async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(str(Path(folder) / "profile"), executable_path=browser,
            headless=True, ignore_default_args=["--disable-extensions","--mute-audio"], args=["--enable-unsafe-extension-debugging",
            "--autoplay-policy=no-user-gesture-required", "--disable-background-networking",
            "--disable-renderer-backgrounding", "--disable-background-timer-throttling"])
        try:
            await ctx.route("http://127.0.0.1/**", route)
            cdp = await ctx.browser.new_browser_cdp_session()
            await cdp.send("Extensions.loadUnpacked", {"path": str(extension.resolve())})
            sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker", timeout=15000)
            page = ctx.pages[0]
            await page.goto(URL)
            await page.evaluate("""async names=>{
              globalThis.playCtx=new AudioContext({sampleRate:48000});await playCtx.resume();globalThis.tracks={};
              for(const name of names)tracks[name]=await playCtx.decodeAudioData(
                await(await fetch(location.href+'/'+name)).arrayBuffer());
            }""", list(paths))
            await ctx.set_offline(True)
            off, tab_id = await attach_probes(cdp, sw)
            records = list(initial_records or [])
            browser_info=await cdp.send("Browser.getVersion")
            def receipt(delay):
                return {"archiveSha256": archive_sha, "caseManifestSha256": digest(manifest_path),
                        "browser":browser_info,"offlineDuringCapture":True,
                        "algorithmDelaySamples":delay,"sampleRate":RATE,"captures":records}
            for mode, gain in gains.items():
                await sw.evaluate("(g)=>chrome.storage.local.set({selectiveGunshotGain:g})", gain)
                await asyncio.sleep(1.5)
                msg = await off.js(f"chrome.runtime.sendMessage({{dest:'sw',type:'read',tabId:{int(tab_id)}}})")
                status = msg["value"]["status"]
                assert status["ready"] and abs(status["targetGain"]-gain)<1e-6 and not status.get("error"), status
                for row in rows:
                    if (mode,row['name']) in completed:continue
                    attempts = []
                    # One fresh take allowed on failed time alignment. Preserve the failing measurement.
                    for attempt in (1, 2):
                        path = scratch / f"{mode}-{row['name']}-{attempt}.npz"
                        if path.exists():raise FileExistsError(f"Refusing to overwrite capture {path}")
                        corr, difference, fractional, integer_corr = await record_case(
                            page, off, row, status["latencySamples"], path, working_dir)
                        attempts.append({"tapFile": path.name, "tapSha256": digest(path),
                                         "referenceCorrelation": corr, "referenceIntegerCorrelation": integer_corr,
                                         "referenceDelaySamples": fractional, "maxAbsWetDry": difference})
                        if dry_registration is not None:
                            alignment = dry_registration(paths[row["name"]], path)
                            attempts[-1]["dryRegistration"] = alignment
                            corr = alignment["correlation"]
                        if unity_mismatch_is_fatal and mode == "original" and difference != 0:
                            json_write(scratch / "failed.json", {"mode": mode, "scene": row["name"],
                                "error": "Unity output differs from the paired dry tap", "attempts": attempts})
                            raise RuntimeError(f"Unity output mismatch for {row['name']}: maxAbsWetDry={difference}")
                        if corr >= .98 and (mode != "original" or difference == 0):
                            break
                    else:
                        failure={"mode": mode, "scene": row["name"], "attempts": attempts}
                        json_write(scratch / f"rejected-{mode}-{row['name']}.json",failure)
                        if not continue_on_alignment_failure:
                            json_write(scratch / "failed.json",failure)
                            raise RuntimeError(f"Rejected capture {mode}/{row['name']}: {attempts}")
                    accepted=corr>=.98 and (mode!='original' or difference==0)
                    records.append({"scene": row["name"], "mode": mode, "targetGain": gain, "attempts": attempts,
                                    "registrationStatus":"PASS" if accepted else "UNVERIFIED",
                                    "registrationError":None if accepted else "Both dry-reference clock registrations failed"})
                    json_write(scratch/'receipt.partial.json',receipt(status['latencySamples']))
                    print(mode, row["name"], f"corr={corr:.5f} retries={len(attempts)-1}", flush=True)
            json_write(scratch / "receipt.json",receipt(status['latencySamples']))
        finally:
            await ctx.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--label", required=True)
    args = parser.parse_args()
    asyncio.run(run(args.browser, args.archive, args.label))
