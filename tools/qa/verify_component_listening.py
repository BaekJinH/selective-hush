"""Smoke-test the downloadable offline listening page in a private headless Chrome."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path

from playwright.async_api import async_playwright


async def verify(path):
    path=path.resolve()
    async with async_playwright() as context:
        browser=await context.chromium.launch(channel="chrome",headless=True,
                                              args=["--mute-audio","--autoplay-policy=no-user-gesture-required"])
        page=await browser.new_page(viewport={"width":390,"height":780})
        errors,remote,rows=[],[],[]
        page.on("pageerror",lambda error:errors.append(str(error)))
        page.on("request",lambda request:remote.append(request.url) if request.url.startswith(("https:","http:")) else None)
        await page.goto(path.as_uri())
        for i,label in enumerate(("연발 총성","원거리 포격","탄피·파편")):
            await page.get_by_role("button",name=label,exact=True).click()
            await page.get_by_role("button",name="반복 재생",exact=True).click()
            await page.wait_for_function("players.size>0",timeout=12000)
            await page.get_by_role("button",name="첫 소리 직전으로").click()
            await page.wait_for_function("players.size>0")
            await page.get_by_role("button",name="세 효과음 음소거",exact=True).click()
            await page.wait_for_timeout(100)
            data=await page.evaluate("""() => ({
              scene,track,position:lastTime(),sampleRate:ctx.sampleRate,clock:ctx.state,
              durations:[...players.values()].map(p=>p.src.buffer.duration),
              tracks:[...players.keys()],width:innerWidth,bodyWidth:document.documentElement.scrollWidth
            })""")
            assert data["scene"]==i and data["track"]=="세 효과음 음소거" and data["clock"]=="running"
            assert .45<=data["position"]<2 and all(abs(t-4)<.001 for t in data["durations"])
            assert data["width"]>=data["bodyWidth"] and len(data["tracks"])==(7 if i<2 else 6)
            await page.get_by_role("button",name="대사·음악만",exact=True).click()
            assert await page.evaluate("track==='대사·음악만' && players.size>0")
            await page.get_by_role("button",name="일시 정지",exact=True).click()
            assert await page.evaluate("players.size===0 && !pending")
            rows.append(data)
        result=dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(),browser=browser.version,
                    localFile=path.name,mobileWidth=390,rows=rows,pageErrors=errors,remoteRequests=remote)
        await browser.close()
    assert not errors and not remote,result
    (path.parent/"listening-player-test.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("file",type=Path)
    asyncio.run(verify(parser.parse_args().file))
