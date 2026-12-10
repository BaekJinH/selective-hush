"""Exercise the actual isolated Chromium popup and aligned dry playback on a worklet fault."""
import argparse
import asyncio
import base64
import hashlib
import json
import math
import statistics
import tempfile
from pathlib import Path
from zipfile import ZipFile
from playwright.async_api import async_playwright
from sites import Attached

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / 'dist/selective-gunshot'
EVIDENCE = ROOT / 'eval/selective-context'
URL = 'http://127.0.0.1/selective-controls'


async def wait_for(fn, condition, label, seconds=10):
    for _ in range(round(seconds*10)):
        try:
            value = await fn()
        except Exception:
            value = None
        if value is not None and condition(value):
            return value
        await asyncio.sleep(.1)
    raise RuntimeError('Timed out: '+label)


async def run(browser, base, fault):
    ext = base/'extension'
    with ZipFile(DIST/'selective-hush.zip') as archive:
        archive.extractall(ext)
        assert all((ext/name).read_bytes()==archive.read(name) for name in archive.namelist())
    if fault:
        # Inject an exception inside process() in a separate QA copy. The
        # delivered worklet bytes are exercised unchanged in the controls run.
        f = ext/'selective-gunshot.js'
        f.write_text("""{const register=globalThis.registerProcessor;
globalThis.registerProcessor=(name,base)=>register.call(globalThis,name,class extends base{
process(...args){if(currentTime>3)throw Error('QA selective worklet fault');return super.process(...args);}
});}
"""+f.read_text('utf8'),encoding='utf8')
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context(str(base/'profile'),executable_path=browser,headless=True,
            ignore_default_args=['--mute-audio','--disable-extensions'],args=['--enable-unsafe-extension-debugging',
                '--autoplay-policy=no-user-gesture-required','--disable-background-timer-throttling'])
        external_requests=[]
        ctx.on('request',lambda request: external_requests.append(request.url)
            if request.url.startswith(('http://','https://')) and not request.url.startswith('http://127.0.0.1/') else None)
        try:
            root = await ctx.browser.new_browser_cdp_session()
            await root.send('Extensions.loadUnpacked', {'path': str(ext.resolve())})
            sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
            page = ctx.pages[0]
            await page.route(URL,lambda route:route.fulfill(content_type='text/html',body='<title>Local control test</title><button>Play</button>'))
            await page.goto(URL)
            await page.evaluate("""() => {const c=new AudioContext();const osc=c.createOscillator(),g=c.createGain();
              g.gain.value=.05;osc.frequency.value=305;osc.connect(g).connect(c.destination);osc.start();return c.resume();}""")
            await ctx.set_offline(True)
            tabs = (await root.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
            tid = next(t['targetId'] for t in tabs if t['url']==URL)
            await root.send('Extensions.triggerAction',{'id':sw.url.split('/')[2],'targetId':tid})
            tab = await sw.evaluate("async()=> (await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0].id")
            async def status():
                return await sw.evaluate("async id=>(await chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})).value",tab)
            s = await wait_for(status,lambda s:s.get('ready') is True,'capture ready')
            assert s['targetGain']==.15 and s['armed'] and s['latencySamples']>0
            info = {'chromium':ctx.browser.version,'sampleRate':s['sampleRate'],'latencySamples':s['latencySamples'],
                    'defaultGain':s['targetGain'],'offlineDuringCapture':True,
                    'productionFilesMatchArchiveBeforeInjection':True,
                    'browserContextExternalRequests':external_requests}
            async def target(suffix):
                targets = (await root.send('Target.getTargets'))['targetInfos']
                return next((t['targetId'] for t in targets if t['url'].endswith(suffix)),None)
            if fault:
                off = Attached(root)
                await off.attach(await target('/offscreen.html'))
                p = await off.send('Runtime.evaluate',{'expression':'GainNode.prototype'})
                nodes = await off.send('Runtime.queryObjects',{'prototypeObjectId':p['result']['objectId']})
                await off.send('Runtime.callFunctionOn',{'objectId':nodes['objects']['objectId'],'functionDeclaration':"""function(){
                  const ctx=this[0].context,a=ctx.createAnalyser();a.fftSize=1024;const keep=ctx.createGain();keep.gain.value=0;
                  this.forEach(g=>g.connect(a));a.connect(keep).connect(ctx.destination);globalThis.testAnalyser=a;}"""})
                failure = await wait_for(status,lambda s:s.get('error')=='selectiveProcessorError','real processorerror')
                assert failure['active'] and not failure['armed'] and failure['reason']=='fault'
                await asyncio.sleep(.25)
                samples=[]
                for _ in range(10):
                    samples.append(await off.js("""(()=>{const v=new Float32Array(1024);testAnalyser.getFloatTimeDomainData(v);
                      return {rms:Math.sqrt(v.reduce((s,n)=>s+n*n,0)/v.length),peak:Math.max(...v.map(Math.abs))}})()"""))
                    await asyncio.sleep(.02)
                rms=statistics.median(s['rms'] for s in samples)
                expected=.05/math.sqrt(2)
                change=20*math.log10(rms/expected)
                assert abs(change)<=.25 and all(abs(s['peak']-.05)<.001 for s in samples),samples
                assert not external_requests,external_requests
                return {**info,'fault':failure['error'],'dryPlaybackRmsAfterFault':rms,'generatorPeak':.05,
                        'expectedDryRms':expected,'recoveredLevelChangeDb':change,
                        'maxAllowedLevelChangeDb':.25,'recoveryWindows':samples}
            panel = Attached(root)
            pid = await wait_for(lambda:target('/popup.html'),bool,'native popup opened')
            await panel.attach(pid)
            await wait_for(lambda:panel.js("document.getElementById('toggle')?.getAttribute('aria-checked')"),lambda v:v=='true','popup initialized')
            info['defaultLanguage'] = await panel.js('document.documentElement.lang')
            assert info['defaultLanguage']=='ko'
            png = await panel.send('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})
            (EVIDENCE/'popup-ko.png').write_bytes(base64.b64decode(png['data']))
            info['popupScreenshot']='popup-ko.png'
            async def click(level):
                await panel.js(f'document.querySelector("button[data-gain=\'{level}\']").click()')
                return await wait_for(status,lambda s:s['targetGain']==level/100,'gain '+str(level))
            info['presetPercent'] = []
            for level in (0,15,100,150):
                await click(level)
                info['presetPercent'].append(level)
            await panel.js("""(()=>{const s=document.querySelector('#component-gain');s.value='200';s.dispatchEvent(new Event('input'));s.dispatchEvent(new Event('change'));})()""")
            await wait_for(status,lambda s:s['targetGain']==2,'200 percent slider')
            await panel.js("document.querySelector('#compare').focus()")
            for phase,held in [('keyDown',True),('keyUp',False)]:
                await panel.send('Input.dispatchKeyEvent',{'type':phase,'key':' ','code':'Space','windowsVirtualKeyCode':32})
                await wait_for(status,lambda s:s['bypassed']==held,'compare '+phase)
            info['maxPercent']=200
            info['comparePressedAndReleased']=True
            await panel.js("(()=>{const l=document.querySelector('#lang');l.value='en';l.dispatchEvent(new Event('change'));})()")
            assert await panel.js("document.querySelector('label[for=component-gain]').textContent")=='Estimated gunshot gain'
            info['englishSwitch']=True
            await panel.js("document.querySelector('#toggle').click()")
            async def offscreen_gone():
                return len(await sw.evaluate("()=>chrome.runtime.getContexts({contextTypes:['OFFSCREEN_DOCUMENT']})"))==0
            await wait_for(offscreen_gone,bool,'stop removes last offscreen graph')
            info['stopReleasesCapture']=True
            assert not external_requests,external_requests
            return info
        finally:
            await ctx.close()


async def main(browser):
    result = {'archiveSha256':hashlib.sha256((DIST/'selective-hush.zip').read_bytes()).hexdigest(),
              'input':'Locally generated continuous 305 Hz sine, peak 0.05. Two isolated profiles.'}
    for name in ('controls','forcedWorkletException'):
        with tempfile.TemporaryDirectory(prefix='selective-gunshot-qa-') as tmp:
            result[name] = await run(browser,Path(tmp),name!='controls')
    dest = EVIDENCE/'browser-controls.json'
    dest.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',required=True)
    parser.add_argument('--output-dir',type=Path,default=EVIDENCE)
    args=parser.parse_args()
    EVIDENCE=args.output_dir.resolve()
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    asyncio.run(main(args.browser))
