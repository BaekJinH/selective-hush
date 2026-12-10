"""Native Chrome fault, network, popup and multi-tab verification of a frozen fast-preview ZIP."""
import argparse
import asyncio
import base64
import io
import json
import statistics
import tempfile
import traceback
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from playwright.async_api import async_playwright
from selective_controls import wait_for
from sites import Attached

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'eval/fast-preview'
URL = 'http://127.0.0.1/fast-health'
PROBE = (Path(__file__).with_name('probe.js')).read_text('utf-8')


class Monitor(Attached):
    def __init__(self, root, requests, errors):
        super().__init__(root)
        self.requests = requests
        self.errors = errors
        self.tasks = []

    def received(self, event):
        super().received(event)
        if event['sessionId'] != getattr(self, 'sid', None):
            return
        message = json.loads(event['message'])
        if message.get('method') == 'Target.receivedMessageFromTarget':
            self.record(json.loads(message['params']['message']))
        else:
            self.record(message)
        if message.get('method') == 'Target.attachedToTarget':
            self.tasks.append(asyncio.create_task(self.enable_worker(message['params']['sessionId'])))

    def record(self, message):
        if message.get('method') == 'Network.requestWillBeSent':
            self.requests.append(message['params']['request']['url'])
        if message.get('method') == 'Runtime.exceptionThrown':
            self.errors.append(message['params']['exceptionDetails'].get('exception', {}).get('description'))

    async def enable_worker(self, session):
        for i, method in enumerate(['Network.enable', 'Runtime.enable', 'Runtime.runIfWaitingForDebugger'], 1):
            await self.send('Target.sendMessageToTarget', {
                'sessionId': session, 'message': json.dumps({'id': i, 'method': method, 'params': {}})})


async def screenshot(panel):
    width, height, viewport = await panel.js('[document.body.offsetWidth,document.documentElement.scrollHeight,innerHeight]')
    out = Image.new('RGB', (width, height))
    for y in range(0, height, viewport):
        pos = await panel.js(f'scrollTo(0,{y});scrollY')
        await asyncio.sleep(.12)
        data = await panel.send('Page.captureScreenshot', {'format': 'png'})
        frame = Image.open(io.BytesIO(base64.b64decode(data['data'])))
        out.paste(frame.crop((0, 0, width, min(viewport, height-pos))), (0, pos))
    out.save(OUT/'popup-ko.png')
    await panel.js('scrollTo(0,0)')


async def exercise(ctx, ext, report, requests, errors):
    root = await ctx.browser.new_browser_cdp_session()
    ext_id = (await root.send('Extensions.loadUnpacked', {'path': str(ext)}))['id']
    report['id'] = ext_id
    sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
    async def target(suffix):
        targets = (await root.send('Target.getTargets'))['targetInfos']
        return next((t['targetId'] for t in targets if t['url'].endswith(suffix)), None)
    async def watch(suffix):
        monitor = Monitor(root, requests, errors)
        await monitor.attach(await wait_for(lambda: target(suffix), bool, suffix))
        await monitor.send('Network.enable', {})
        await monitor.send('Runtime.enable', {})
        return monitor
    await watch('/sw.js')
    await sw.evaluate("() => chrome.offscreen.createDocument({url:'offscreen.html',reasons:['USER_MEDIA'],justification:'QA final gain observation'})")
    off = await watch('/offscreen.html')
    await off.send('Target.setAutoAttach', {'autoAttach': True, 'waitForDebuggerOnStart': True, 'flatten': False})
    await off.js(PROBE)
    # Graph.gain connects directly to destination. Other gain nodes feed that graph.
    await off.js("""(() => {
      const make=AudioContext.prototype.createGain, connect=AudioNode.prototype.connect;
      AudioNode.prototype.connect=function(dest,...args){
        const result=connect.call(this,dest,...args);
        if(this instanceof GainNode && dest===this.context.destination)qa.terminal=this;
        return result;
      };
      AudioContext.prototype.createGain=function(){
        const node=make.call(this);
        if(qa.terminal)qa.gain=qa.terminal;
        return node;
      };
    })()""")
    await ctx.route(URL+'*', lambda route:route.fulfill(content_type='text/html', body='<title>Local fast health test</title>'))
    async def toolbar(page):
        await page.bring_to_front()
        tabs = (await root.send('Target.getTargets', {'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
        tab = next(t for t in tabs if t['url']==page.url)
        await root.send('Extensions.triggerAction', {'id':ext_id, 'targetId':tab['targetId']})
    page=ctx.pages[0]
    await page.goto(URL)
    await page.evaluate("""async() => {
      const c=window.c=new AudioContext(); await c.resume();
      const o=c.createOscillator(),g=c.createGain();o.frequency.value=527;g.gain.value=.12;
      o.connect(g).connect(c.destination);o.start();
    }""")
    await toolbar(page)
    captured = lambda:sw.evaluate("async()=>(await chrome.tabCapture.getCapturedTabs()).filter(t=>t.status==='active').map(t=>t.tabId)")
    ids = await wait_for(captured,lambda x:len(x)==1,'active capture')
    first_id = ids[0]
    status=lambda:sw.evaluate("async id=>(await chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})).value",first_id)
    await wait_for(lambda:off.js('qa.detections.length'),lambda x:x>3,'local inference')
    assert await off.js("qa.gain===qa.terminal && qa.terminal.channelCount===2")
    await asyncio.sleep(.5)
    baseline = await off.js('qa.blocks.slice(-12).map(b=>b.rms)')
    normal=statistics.median(baseline)
    assert .07<normal<.10, baseline
    killed=await off.js('(()=>{const t=performance.now();qa.worker.terminate();return t})()')
    await asyncio.sleep(1.65)
    trace=await off.js(f"""({{commands:qa.commands.filter(c=>c.ms>={killed}),slices:qa.blocks.filter(b=>b.received>={killed}).map(b=>[b.received-{killed},b.rms])}})""")
    safe=next((t for t,rms in trace['slices'] if abs(rms/normal-.20)<=.02),None)
    report['A9']={'status':'PASS' if safe is not None and safe<=1500 else 'FAIL',
      'signal':'527 Hz synthetic sine, peak 0.12','baselineRms':normal,'safeGain':.20,'tolerance':.02,
      'firstMeasuredBandMs':safe,'commands':[{**r,'elapsedMs':r['ms']-killed} for r in trace['commands']],
      'rmsSeriesAfterTermination':trace['slices'],'afterFailure':await status()}
    recovered=await wait_for(status,lambda x:x['active'] and x['reason']!='fault' and not x.get('error'),'classifier restarted',12)
    report['A9']['recovered']=recovered['active']
    report['A9']['continuedDetections']=await off.js('qa.detections.length')

    async def panel():
        p=await watch('/popup.html')
        await wait_for(lambda:p.js("document.querySelector('#extra-sound-result')?.options.length"),lambda x:x>=520,'extra labels')
        return p
    if not await target('/popup.html'):
        await toolbar(page)
    p=await panel()
    report['controls']={'koDefault':await p.js('document.documentElement.lang'),'beforeCount':await p.js("document.querySelector('#extra-sound-result').options.length")}
    await p.js("document.querySelector('details').open=true")
    await p.js("""(()=>{const s=document.querySelector('#extra-sound-search');s.value='포격';s.dispatchEvent(new Event('input'));document.querySelector('#extra-sound-add').click()})()""")
    async def selection():
        return await sw.evaluate("async()=>(await chrome.storage.local.get('fastExtraSounds')).fastExtraSounds")
    report['controls']['added']=await wait_for(selection,lambda s:s['indices']==[424],'add artillery')
    await p.js("""(()=>{const s=document.querySelector('#extra-sound-level');s.value='0';s.dispatchEvent(new Event('change'))})()""")
    await wait_for(selection,lambda s:s['level']==0,'saved mute')
    await screenshot(p)
    await root.send('Target.closeTarget',{'targetId':await target('/popup.html')})
    await toolbar(page)
    p=await panel()
    await wait_for(lambda:p.js("document.querySelector('#extra-sound-selected button')?.dataset.index"),lambda i:i=='424','popup reopen')
    report['controls']['reopenedLevel']=await p.js("document.querySelector('#extra-sound-level').value")
    assert report['controls']['reopenedLevel']=='0'
    await p.js("document.querySelector('#extra-sound-selected button').click()")
    report['controls']['removed']=await wait_for(selection,lambda s:not s['indices'],'remove artillery')
    for name,held in [('keyDown',True),('keyUp',False)]:
        await p.js("document.querySelector('#compare').focus()")
        await p.send('Input.dispatchKeyEvent',{'type':name,'key':' ','code':'Space','windowsVirtualKeyCode':32})
        await wait_for(status,lambda s:s['bypassed']==held,'hold-to-compare '+name)
    report['controls']['compareHeldReleased']=True
    await p.js("document.querySelector('#toggle').click()")
    await wait_for(captured,lambda x:not x,'stop releases capture')
    report['controls']['stoppedAndTeardown']=await wait_for(lambda:sw.evaluate("async()=>(await chrome.runtime.getContexts({contextTypes:['OFFSCREEN_DOCUMENT']})).length"),lambda n:n==0,'offscreen shutdown')
    previous=await target('/popup.html')
    if previous: await root.send('Target.closeTarget',{'targetId':previous})
    await toolbar(page)
    await wait_for(captured,lambda x:len(x)==1,'restart tab')
    other=await ctx.new_page()
    await other.goto(URL+'-second')
    await toolbar(other)
    report['controls']['twoTabs']=await wait_for(captured,lambda x:len(x)==2,'second tab')
    await other.close()
    report['controls']['afterClosingSecond']=await wait_for(captured,lambda x:x==[first_id],'close one tab')
    report['controls']['passed']=True


async def main(args):
    archive=Path(args.archive).resolve()
    digest=sha256(archive.read_bytes()).hexdigest()
    if digest!=args.sha256: raise ValueError('ZIP does not match frozen hash')
    report={'archive':archive.name,'archiveSha256':digest,'method':'Isolated Chrome, generated tone, toolbar activation and unchanged unpacked ZIP assets.'}
    requests,errors=[],[]
    with tempfile.TemporaryDirectory(prefix='hush-health-',ignore_cleanup_errors=True) as temp:
        tmp=Path(temp)
        ext=tmp/'ext'
        with ZipFile(archive) as z:
            z.extractall(ext)
            assert all((ext/n).read_bytes()==z.read(n) for n in z.namelist())
        log=tmp/'net.json'
        async with async_playwright() as pw:
            ctx=await pw.chromium.launch_persistent_context(str(tmp/'profile'),executable_path=args.browser,headless=True,
                ignore_default_args=['--disable-extensions','--mute-audio'],args=['--enable-unsafe-extension-debugging',
                    '--disable-background-networking','--disable-component-update','--disable-background-timer-throttling',
                    '--disable-renderer-backgrounding','--autoplay-policy=no-user-gesture-required','--log-net-log='+str(log)])
            report['chromeVersion']=ctx.browser.version
            try:
                await exercise(ctx,ext,report,requests,errors)
            except Exception:
                report['error']=traceback.format_exc()
            finally:
                await ctx.close()
        net=json.loads(log.read_bytes())
        kind=net['constants']['logEventTypes']['URL_REQUEST_START_JOB']
        jobs=[e['params'] for e in net['events'] if e['type']==kind and e.get('params',{}).get('url')]
        owned=[p['url'] for p in jobs if report.get('id','__unloaded__') in json.dumps(p)]
        external=lambda urls:[u for u in urls if u.startswith(('http:','https:','ws:','wss:'))]
        external_hits = external(owned+requests)
        network_state = 'FAIL' if external_hits else 'UNVERIFIED'
        if report.get('A9',{}).get('recovered') and requests and owned and not external_hits:
            network_state = 'PASS'
        report['A10']={'status':network_state,
            'cdpSessions':'extension service worker, offscreen document, child workers, popup',
            'cdpBundledCount':len(requests),'cdpExternal':external(requests),'netlogAttributableCount':len(owned),
            'netlogExternal':external(owned),'netlogAllJobs':len(jobs),'cdpObservedURLs':sorted(set(requests))}
        report['uncaughtRuntimeErrors']=errors
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/'health.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(ascii({k:v for k,v in report.items() if k not in ('A9','A10')}),flush=True)
    print(report.get('A9',{}).get('firstMeasuredBandMs'),report['A10']['status'])
    if report['A10']['status']=='UNVERIFIED':
        print('Run fast_network_control.py against the same archive and Chrome binary to calibrate request attribution.')
    return int(bool(report.get('error')) or report.get('A9',{}).get('status')!='PASS' or report['A10']['status']=='FAIL')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',required=True)
    parser.add_argument('--archive',required=True)
    parser.add_argument('--sha256',required=True)
    raise SystemExit(asyncio.run(main(parser.parse_args())))
