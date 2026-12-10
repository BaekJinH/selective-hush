"""Measure alterations to the supplied barking video with only the gunshot mixer installed."""
import argparse
import asyncio
import hashlib
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from playwright.async_api import async_playwright

from dog_youtube import MEDIA_STATE, URL, VIDEO_ID
from layered_chrome import QA_MODULE, attach_probes
from selective_playback import PROBE, retrieve


async def wait_media(page, condition, timeout):
    for _ in range(timeout * 4):
        state = await page.evaluate(MEDIA_STATE)
        if condition(state):
            return state
        await asyncio.sleep(.25)
    raise RuntimeError(f"Video playback condition timed out: {state}")


def compare(dry, wet, rate):
    hop = rate // 100
    n = min(len(dry), len(wet)) // hop * hop
    a = dry[:n].astype(float).reshape(-1, hop)
    b = wet[:n].astype(float).reshape(-1, hop)
    power = (a*a).mean(axis=1)
    audible = power > 10**(-50/10)
    assert audible.sum() > 100, "Too little audible video to measure"
    db = 10*np.log10(np.maximum((b*b).mean(axis=1)[audible], 1e-12)/power[audible])
    return dict(audibleFrames=int(audible.sum()), totalFrames=int(len(a)), frameMs=10,
                levelChangeDb=float(10*np.log10((b[audible]**2).sum()/(a[audible]**2).sum())),
                framesMovedOver3Db=int((np.abs(db)>3).sum()),
                framesLoweredOver6Db=int((db < -6).sum()), maxSampleDifference=float(np.max(abs(b-a))))


async def measure(page, off, worker, tab_id, gain):
    await page.evaluate("""async()=>{const v=document.querySelector('video');v.pause();v.currentTime=0;
      if(v.seeking)await new Promise(resolve=>v.addEventListener('seeked',resolve,{once:true}));}""")
    await worker.evaluate("g=>chrome.storage.local.set({selectiveGunshotGain:g})", gain)
    await asyncio.sleep(1.5)
    status = await worker.evaluate("id=>chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id}).then(r=>r.value)",tab_id)
    assert status["ready"] and status["targetGain"] == gain and not status.get("error")
    delay = status["latencySamples"]
    await off.js("Object.values(meters).forEach(p=>{p.frames=[];p.collect=true})")
    await page.evaluate("()=>document.querySelector('video').play()")
    await wait_media(page, lambda state: (state["mediaSeconds"] or 0) >= 30, 60)
    await page.evaluate("()=>document.querySelector('video').pause()")
    media = await page.evaluate(MEDIA_STATE)
    assert media["playerId"] == VIDEO_ID
    await asyncio.sleep(.35)
    await off.js("Object.values(meters).forEach(p=>p.collect=false)")
    dry, start, rate = await retrieve(off, "dry")
    wet, wet_start, wet_rate = await retrieve(off, "wet")
    assert start == wet_start and rate == wet_rate and len(dry) == len(wet)
    result = compare(dry[:-delay], wet[delay:], rate)
    if gain == 1:
        assert result["maxSampleDifference"] < 1e-5, result
    return dict(targetGain=gain, endMediaSeconds=media["mediaSeconds"], sampleRate=rate,
                algorithmDelaySamples=delay, **result)


async def main(browser, archive, output):
    with tempfile.TemporaryDirectory(prefix="hush-bark-control-") as tmp:
        extension = Path(tmp) / "extension"
        with ZipFile(archive) as z:
            z.extractall(extension)
            assert all((extension/name).read_bytes() == z.read(name) for name in z.namelist())
        (extension / QA_MODULE).write_text(PROBE,encoding="utf8")
        async with async_playwright() as p:
            ctx = await p.chromium.launch_persistent_context(str(Path(tmp)/"profile"),executable_path=browser,
                headless=True, ignore_default_args=["--disable-extensions","--mute-audio"],
                args=["--enable-unsafe-extension-debugging","--autoplay-policy=no-user-gesture-required",
                      "--disable-background-networking","--disable-background-timer-throttling"])
            try:
                cdp = await ctx.browser.new_browser_cdp_session()
                await cdp.send("Extensions.loadUnpacked",{"path":str(extension.resolve())})
                worker = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
                page = ctx.pages[0]
                response = await page.goto(URL,wait_until="domcontentloaded")
                await wait_media(page, lambda state: (state["ready"] or 0) >= 2, 45)
                await page.evaluate("()=>{const v=document.querySelector('video');v.muted=false;v.volume=1;return v.play();}")
                await wait_media(page, lambda state: state["playerId"] == VIDEO_ID and
                                 (state["mediaSeconds"] or 0) > .2, 45)
                await page.evaluate("()=>document.querySelector('video').pause()")
                off, tab_id = await attach_probes(cdp,worker,url=page.url)
                rows = [await measure(page,off,worker,tab_id,gain) for gain in (1,.15)]
                result = dict(url=URL,http=response.status if response else None,chrome=ctx.browser.version,
                    archiveSha256=hashlib.sha256(archive.read_bytes()).hexdigest(),rows=rows,
                    method="Gunshot-only model, same first 30 s twice. Synchronous live pre/post taps; numerically remove the known fixed delay. Audible 10 ms frames above -50 dBFS. No source labels or reference stems. Only aggregate numbers retained.")
                output.write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
                print(json.dumps(result))
            finally:
                await ctx.close()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser",required=True)
    parser.add_argument("--archive",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    asyncio.run(main(args.browser,args.archive,args.output))
