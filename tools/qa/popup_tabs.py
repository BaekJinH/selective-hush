"""Exercise the shipped action, actual toolbar popup and three-tab capture limit on local test pages."""
import argparse
import asyncio
import base64
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import time

from playwright.async_api import async_playwright
from PIL import Image

from sites import Attached

OUT = Path("eval/evidence/v4")
HTML = b"""<!DOCTYPE html><title>Hush local QA</title><button>Start local sound</button>
<script>document.querySelector('button').onclick=async()=>{window.ctx=new AudioContext();
const osc=ctx.createOscillator(),amp=ctx.createGain();amp.gain.value=.001;
osc.connect(amp).connect(ctx.destination);osc.start();await ctx.resume()};</script>"""

class LocalPage(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=UTF-8")
        self.end_headers()
        self.wfile.write(HTML)
    def log_message(self,*_args):
        pass

async def eventually(fn, name, seconds=8):
    finish=time.monotonic()+seconds
    while time.monotonic()<finish:
        value=await fn()
        if value: return value
        await asyncio.sleep(.12)
    raise RuntimeError("Timed out: "+name)

async def feedback_checks(page, pop, root, sw, tab_id):
    # The page's own oscillator provides an independent onset. No release fixture is loaded.
    await pop.js("(()=>{const g=document.querySelector('#guard');if(!g.checked)g.click();return true;})()")
    assert await pop.js("document.querySelector('#overlay').checked")
    targets=(await root.send("Target.getTargets"))["targetInfos"]
    off=Attached(root)
    await off.attach(next(t["targetId"] for t in targets if t["url"].endswith("/offscreen.html")))
    proto=await off.send("Runtime.evaluate",{"expression":"GainNode.prototype"})
    nodes=await off.send("Runtime.queryObjects",{"prototypeObjectId":proto["result"]["objectId"]})
    await off.send("Runtime.callFunctionOn",{
        "objectId":nodes["objects"]["objectId"],
        "functionDeclaration":"function(){globalThis.observedGain=this.find(n=>n.context.state==='running');}"})
    async def state():
        return await sw.evaluate("async id=>(await chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})).value",tab_id)
    async def until_state(key, value):
        async def matches():
            s=await state()
            return s if s.get(key)==value else None
        return await eventually(matches,f"{key}={value}")
    async def signal():
        await page.evaluate("""() => {const o=ctx.createOscillator(),g=ctx.createGain();
          o.frequency.value=4400;g.gain.value=.7;o.connect(g).connect(ctx.destination);
          o.start();o.stop(ctx.currentTime+.08);}""")
    selector="[data-selective-hush-feedback]:popover-open"
    await asyncio.sleep(2)
    await signal()
    try:
        await page.locator(selector).wait_for(timeout=4500)
    except Exception as failure:
        raise RuntimeError(f"Onset indicator missing: {await state()}; "
                           f"badge={await sw.evaluate('id=>chrome.action.getBadgeText({tabId:id})',tab_id)}; "
                           f"page clock={await page.evaluate('ctx.currentTime')}") from failure
    attrs=await page.locator(selector).evaluate("""e=>({inert:e.inert,pointer:getComputedStyle(e).pointerEvents})""")
    assert attrs=={"inert":True,"pointer":"none"}
    first=await state()
    badge=await sw.evaluate("async tabId=>({text:await chrome.action.getBadgeText({tabId}),color:await chrome.action.getBadgeBackgroundColor({tabId})})",tab_id)
    # Press the real button through the popup's keyboard path while the guard is active.
    async def key(kind):
        await pop.js(f"(()=>{{const b=document.querySelector('#compare');b.focus();b.dispatchEvent(new KeyboardEvent('{kind}',{{key:' ',bubbles:true,cancelable:true}}));return true;}})()")
    await key("keydown")
    await until_state("bypassed",True)
    await asyncio.sleep(.08)
    gain_held=await off.js("observedGain.gain.value")
    await key("keyup")
    await until_state("bypassed",False)
    await asyncio.sleep(.08)
    gain_after=await off.js("observedGain.gain.value")
    assert gain_held>.96 and gain_after<.3,(gain_held,gain_after)
    await page.locator(selector).wait_for(state="detached",timeout=3500)
    recent=await state()
    assert len(recent["events"]) and len(recent["events"])<=5
    assert await pop.js("document.querySelectorAll('#session-counts [data-class]').length>=8")
    # An inactive page indicator must leave the graph and local counters running.
    await pop.js("document.querySelector('#overlay').click()")
    await asyncio.sleep(.55)
    await signal()
    await asyncio.sleep(.25)
    assert not await page.locator(selector).count()
    off_state=await state()
    assert off_state["events"][0]["id"]>recent["events"][0]["id"]
    await pop.js("document.querySelector('#overlay').click()")
    return dict(first=first,badgeDuring=badge,overlayAttributes=attrs,heldGain=gain_held,
                restoredGain=gain_after,afterRelease=recent,withOverlayOff=off_state)

async def check(ctx, result, port):
    root=await ctx.browser.new_browser_cdp_session()
    sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker",timeout=18000)
    extension_id=sw.url.split("/")[2]
    popup_url=f"chrome-extension://{extension_id}/popup.html"
    async def targets():
        return (await root.send("Target.getTargets"))["targetInfos"]
    async def find_popup():
        return next((x for x in await targets() if x["url"]==popup_url),None)
    async def live_popup(page):
        try:
            target=await eventually(find_popup,"toolbar popup",3)
        except RuntimeError:
            # If automatic opening loses focus, click the action again once its
            # per-tab popup is installed. This opens settings on an active tab.
            tab_id=await sw.evaluate("async()=>(await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0].id")
            active_popup=await sw.evaluate("id=>chrome.action.getPopup({tabId:id})",tab_id)
            if not active_popup:
                raise
            result["additionalToolbarClicks"]=result.get("additionalToolbarClicks",0)+1
            await toolbar(page)
            target=await eventually(find_popup,"second toolbar click")
        current=Attached(root)
        await current.attach(target["targetId"])
        async def populated():
            return await current.js("document.querySelectorAll('.rule').length===8 && !document.querySelector('#toggle').disabled")
        await eventually(populated,"8 populated rules")
        return current
    async def toolbar(page):
        await page.bring_to_front()
        groups=(await root.send("Target.getTargets",{"filter":[{"type":"tab"},{"exclude":True}]}))["targetInfos"]
        target=next((t for t in groups if t["url"]==page.url),None)
        if not target:
            # TargetInfo for a tab can omit its URL; correlate its child page instead.
            c=await ctx.new_cdp_session(page)
            page_id=(await c.send('Target.getTargetInfo'))['targetInfo']['targetId']
            for candidate in groups:
                owner=Attached(root)
                await owner.attach(candidate["targetId"])
                children=await owner.send('Target.getTargets',{})
                if any(t['targetId']==page_id for t in children['targetInfos']):
                    target=candidate
                    break
            if not target:
                raise RuntimeError("No CDP tab for test page")
        await root.send("Extensions.triggerAction",{"id":extension_id,"targetId":target["targetId"]})
    async def captured():
        return await sw.evaluate("async()=> (await chrome.tabCapture.getCapturedTabs()).map(x=>({tabId:x.tabId,status:x.status}))")
    async def stored():
        return await sw.evaluate("async()=> await chrome.storage.local.get(['lang','settings'])")
    async def wait_setting(js,name):
        async def get():
            return await sw.evaluate("async()=>{const {settings,lang}=await chrome.storage.local.get(['settings','lang']);return "+js+"}")
        await eventually(get,name)
    async def counts(n):
        async def correct():
            return sum(x["status"]=="active" for x in await captured())==n
        await eventually(correct,f"{n} active captures")
    async def screenshot(popup,name):
        # Native toolbar targets can only be captured inside their own viewport.
        # Join overlapping viewport images at the observed scroll offsets.
        width,total,h=await popup.js("[document.body.offsetWidth,document.documentElement.scrollHeight,innerHeight]")
        canvas=Image.new("RGB",(width,total))
        for y in range(0,total,h):
            actual_y=await popup.js(f"scrollTo(0,{y});scrollY")
            await asyncio.sleep(.12)
            shot=await popup.send("Page.captureScreenshot",{"format":"png"})
            frame=Image.open(io.BytesIO(base64.b64decode(shot["data"])))
            canvas.paste(frame.crop((0,0,width,min(h,total-actual_y))),(0,actual_y))
        canvas.save(OUT/name)
        await popup.js("scrollTo(0,0)")
    async def select(popup,selector,value):
        await popup.js(f"(()=>{{const el=document.querySelector({json.dumps(selector)});el.value={json.dumps(value)};el.dispatchEvent(new Event('change',{{bubbles:true}}));}})()")
    pages=[]
    async def newpage(index):
        p=ctx.pages[0] if not pages else await ctx.new_page()
        await p.goto(f"http://127.0.0.1:{port}/tab-{index}")
        await p.locator('button').click()
        pages.append(p)
        await toolbar(p)
        return p
    first=await newpage(1)
    await counts(1)
    pop=await live_popup(first)
    result["firstCapture"]=await captured()
    result["ko"]=await pop.js("({lang:document.documentElement.lang,rows:document.querySelectorAll('.rule').length,preset:document.querySelector('#preset').value,advancedInitiallyCollapsed:!document.querySelector('details').open,toggle:document.querySelector('#toggle').getAttribute('aria-checked')})")
    assert result["ko"]==dict(lang="ko",rows=8,preset="startle",advancedInitiallyCollapsed=True,toggle="true")
    result["feedback"]=await feedback_checks(first,pop,root,sw,result["firstCapture"][0]["tabId"])
    await screenshot(pop,"popup-ko.png")
    await select(pop,"#preset","chewingOnly")
    await wait_setting("settings?.preset==='chewingOnly' && settings.rules.chewing.action==='mute' && Object.values(settings.rules).filter(r=>r.enabled).length===1","Chewing-only mute preset")
    result["chewingPreset"]="one enabled class, mute"
    await select(pop,"#preset","pets")
    await wait_setting("settings?.preset==='pets' && settings.rules.siren.enabled && settings.rules.dog_bark.level===.3 && !settings.rules.gunshot.enabled","Pets preset")
    await select(pop,"#lang","en")
    await wait_setting("lang==='en'","English persisted")
    await pop.js("document.querySelector('details summary').click()")
    await select(pop,"#delay","120")
    await wait_setting("settings.preDelayMs===120","Delay saved")
    await pop.js("(()=>{const guard=document.querySelector('#guard');if(guard.checked)guard.click();})()")
    await wait_setting("settings.guard===false","Guard saved")
    await select(pop,'.rule:nth-child(5) select:nth-of-type(2)','low')
    await wait_setting("settings.preset==='custom' && settings.rules.dog_bark.sensitivity==='low'","Custom sensitivity saved")
    await select(pop,'.rule:nth-child(5) select:nth-of-type(1)','mute')
    await wait_setting("settings.rules.dog_bark.action==='mute'","Manual mute action")
    await select(pop,'.rule:nth-child(5) select:nth-of-type(1)','reduce')
    await wait_setting("settings.rules.dog_bark.action==='reduce'","Manual reduce action")
    await select(pop,'.rule:nth-child(5) input[type=range]','35')
    await wait_setting("settings.rules.dog_bark.level===.35","Manual 35% gain")
    await screenshot(pop,"popup-en.png")
    result["englishSettings"]=await stored()
    assert await pop.js("document.documentElement.lang==='en' && document.querySelector('details').open")
    await pop.js("document.querySelector('#toggle').click()")
    await counts(0)
    a=await first.evaluate("ctx.currentTime")
    await asyncio.sleep(.45)
    b=await first.evaluate("ctx.currentTime")
    result["masterStop"]={"capturedTabs":await captured(),"sourceContextAdvancedMs":round((b-a)*1000,1)}
    assert b>a
    # Reopen through the toolbar on this still-active tab.
    old=await find_popup()
    if old: await root.send('Target.closeTarget',{'targetId':old['targetId']})
    await toolbar(first)
    await counts(1)
    pop=await live_popup(first)
    result["reopened"]=await pop.js("({lang:document.documentElement.lang,delay:document.querySelector('#delay').value,guard:document.querySelector('#guard').checked,dogSensitivity:document.querySelector('.rule:nth-child(5) select:nth-of-type(2)').value,preset:document.querySelector('#preset').value})")
    assert result["reopened"]==dict(lang="en",delay="120",guard=False,dogSensitivity="low",preset="custom")
    for i in [2,3]:
        await newpage(i)
        await counts(i)
    result["threeActive"]=await captured()
    fourth=await newpage(4)
    pop=await live_popup(fourth)
    async def limit():
        return await pop.js("document.querySelector('#error').hidden ? null : document.querySelector('#error').textContent")
    result["fourthTabMessage"]=await eventually(limit,"4th tab limit message")
    await counts(3)
    assert 'limit' in result["fourthTabMessage"].lower() or 'three' in result["fourthTabMessage"].lower()
    await pages[1].close()
    await counts(2)
    result["afterClose"]=await captured()
    result["passed"]=True

async def main(executable):
    OUT.mkdir(parents=True,exist_ok=True)
    server=ThreadingHTTPServer(("127.0.0.1",0),LocalPage)
    Thread(target=server.serve_forever,daemon=True).start()
    result={"method":"Local HTML tone page, isolated profile, CDP toolbar action, actual popup target and chrome.tabCapture.getCapturedTabs()"}
    try:
      with TemporaryDirectory(prefix="hush-popup-") as profile:
        async with async_playwright() as pw:
            folder=Path("dist/extension").resolve()
            ctx=await pw.chromium.launch_persistent_context(profile,executable_path=executable,headless=True,
                ignore_default_args=['--mute-audio'],
                args=["--enable-unsafe-extension-debugging","--autoplay-policy=no-user-gesture-required",
                      "--disable-background-networking",f"--load-extension={folder}",f"--disable-extensions-except={folder}"])
            result["chromium"]=ctx.browser.version
            try: await check(ctx,result,server.server_port)
            finally: await ctx.close()
    except Exception as error:
        result["error"]=str(error)
        raise
    finally:
        server.shutdown();server.server_close()
        (OUT/"popup-tabs.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print(ascii(result),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--chromium",required=True)
    asyncio.run(main(parser.parse_args().chromium))
