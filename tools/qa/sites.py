"""Live-site verification. Launches only a fresh test profile. Records the chosen page and its post-gain signal."""
import argparse, asyncio, base64, hashlib, io, json, subprocess, tempfile, time
from datetime import datetime, timezone
from pathlib import Path
from PIL import Image
from playwright.async_api import async_playwright
from film import browser_window, compose, overlay_text, pin_in_test_profile

SITES = {
    "youtube": "<third-party-video-url-removed>",
    "naver": "<third-party-video-url-removed>",
    "chzzk": "<third-party-video-url-removed>",
    "twitch": "<third-party-video-url-removed>",
    "news": "https://learningenglish.voanews.com/a/2510754.html",
}
EVIDENCE = Path("eval/evidence/v4")
SELECT_VIDEO = """() => {
 const videos = [...document.querySelectorAll('video')];
 const viewportArea = v => {
    const r = v.getBoundingClientRect();
    return Math.max(0, Math.min(innerWidth, r.right) - Math.max(0, r.left)) *
           Math.max(0, Math.min(innerHeight, r.bottom) - Math.max(0, r.top));
 };
 const rank = v => [
    Number(!v.paused && !v.ended && v.readyState >= 2),
    Number(viewportArea(v) > 0), Number(v.readyState >= 2), viewportArea(v)
 ];
 videos.sort((a,b) => {
    const aa = rank(a), bb = rank(b);
    for (let i=0; i<aa.length; i++) if (aa[i] !== bb[i]) return bb[i]-aa[i];
    return 0;
 });
 return videos[0] || null;
}"""
VIDEO = """v => v ? {
 time:v.currentTime,paused:v.paused,ready:v.readyState,muted:v.muted,
 duration:Number.isFinite(v.duration)?v.duration:null,error:v.error?.message,
 index:[...document.querySelectorAll('video')].indexOf(v),videoElements:document.querySelectorAll('video').length
} : null"""

class Attached:
    def __init__(self, root):
        self.root=root
        self.waiters={}
        self.sequence=0
        root.on('Target.receivedMessageFromTarget', self.received)
    async def attach(self, target):
        self.sid=(await self.root.send('Target.attachToTarget',{'targetId':target,'flatten':False}))['sessionId']
    def received(self,event):
        if event['sessionId']!=getattr(self,'sid',None): return
        message=json.loads(event['message'])
        fut=self.waiters.pop(message.get('id'),None)
        if fut and not fut.done(): fut.set_result(message)
    async def send(self,method,params):
        self.sequence+=1
        i=self.sequence
        f=asyncio.get_running_loop().create_future()
        self.waiters[i]=f
        await self.root.send('Target.sendMessageToTarget',{'sessionId':self.sid,'message':json.dumps(dict(id=i,method=method,params=params))})
        msg=await asyncio.wait_for(f,10)
        if 'error' in msg: raise RuntimeError(msg['error'])
        return msg['result']
    async def js(self,source):
        r=await self.send('Runtime.evaluate',dict(expression=source,includeCommandLineAPI=True,returnByValue=True,awaitPromise=True))
        if 'exceptionDetails' in r: raise RuntimeError(r['exceptionDetails'].get('exception',{}).get('description',r['exceptionDetails']['text']))
        return r['result'].get('value')

async def run(name,exe,override_url=None,dist=Path('dist')):
    with tempfile.TemporaryDirectory(prefix='hush-site-') as profile, tempfile.TemporaryDirectory(prefix='hush-film-') as td:
      async with async_playwright() as pw:
        ext=(dist/'extension').resolve()
        rec=name=='youtube'
        pinned=pin_in_test_profile(profile,ext) if rec else None
        ctx=await pw.chromium.launch_persistent_context(profile,executable_path=exe,headless=not rec,
            ignore_default_args=['--mute-audio'],viewport={'width':1000,'height':620},args=['--enable-unsafe-extension-debugging','--autoplay-policy=no-user-gesture-required',
              '--disable-background-timer-throttling','--disable-renderer-backgrounding','--force-device-scale-factor=1',
              *(['--disable-gpu','--disable-direct-composition'] if rec else []),
              f'--load-extension={ext}',f'--disable-extensions-except={ext}'])
        root=await ctx.browser.new_browser_cdp_session()
        sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker',timeout=15000)
        ext_id=sw.url.split('/')[2]
        page=ctx.pages[0]
        requested=override_url or SITES[name]
        info={'site':name,'requestedUrl':requested,'url':requested,'chromium':ctx.browser.version,
              'utcStarted':datetime.now(timezone.utc).isoformat(),
              'zipSha256':hashlib.sha256((dist/'selective-hush.zip').read_bytes()).hexdigest(),
              'method':'isolated Chromium, CDP toolbar action, actual tabCapture and post-gain analyser'}
        video=None
        try:
            response=await page.goto(info['url'],wait_until='domcontentloaded',timeout=45000)
            if name == 'chzzk' and not override_url:
                link=page.locator('a[href*="/live/"]').first
                await link.wait_for(state='attached')
                url=await link.evaluate('a=>a.href')
                response=await page.goto(url,wait_until='domcontentloaded',timeout=45000)
                info['url']=url
            info['httpStatus']=response.status if response else None
            await page.wait_for_timeout(2500)
            await page.locator('video').first.wait_for(state='attached',timeout=22000)
            video=await page.evaluate_handle(SELECT_VIDEO)
            await video.evaluate("""async v => {v.muted=false;v.volume=0.7;
              if(v.ended)v.currentTime=0; await Promise.race([v.play(),new Promise(resolve=>setTimeout(resolve,5000))]);}""")
            await page.wait_for_timeout(1800)
            try: await page.wait_for_function("v => v.readyState >= 2",arg=video,timeout=15000)
            except Exception: pass
            info['playbackUrl']=page.url
            info['pageTitle']=await page.title()
            info['before']=await video.evaluate(VIDEO)
            media=info['before']
            if not media or media['ready']<2:
                raise RuntimeError('No playable video: '+str(media))
            await sw.evaluate("""() => chrome.storage.local.set({settings:{preset:'startle',preDelayMs:0,guard:true,overlay:true}})""")
            info['guardOn']=True
            c=await ctx.new_cdp_session(page)
            tabs=(await root.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
            target=next((t['targetId'] for t in tabs if t['url']==page.url),tabs[0]['targetId'])
            await root.send('Extensions.triggerAction',{'id':ext_id,'targetId':target})
            tabid=await sw.evaluate("async (url)=>(await chrome.tabs.query({})).find(t=>t.url===url)?.id",page.url)
            if tabid is None: tabid=await sw.evaluate("async()=>(await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0].id")
            async def status():
                return await sw.evaluate("async id=>(await chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})).value",tabid)
            for _ in range(50):
                try:
                    s=await status()
                    if s and s['active']: break
                except Exception: pass
                await asyncio.sleep(.2)
            else:
                err=await sw.evaluate("id=>chrome.storage.session.get('error'+id)",tabid)
                raise RuntimeError('No active tab graph: '+str(err))
            targets=(await root.send('Target.getTargets'))['targetInfos']
            off=next(t for t in targets if t['url'].endswith('/offscreen.html'))
            client=Attached(root);await client.attach(off['targetId'])
            proto=await client.send('Runtime.evaluate',{'expression':'GainNode.prototype'})
            objects=await client.send('Runtime.queryObjects',{'prototypeObjectId':proto['result']['objectId']})
            attached=await client.send('Runtime.callFunctionOn',{'objectId':objects['objects']['objectId'],
              'functionDeclaration':"""function(){const gain=this.find(n=>n.context.state==='running');
               if(!gain)throw Error('No running gain node');const ana=gain.context.createAnalyser();ana.fftSize=2048;
               gain.connect(ana);globalThis.hushQA={gain,ana};return true;}"""})
            if 'exceptionDetails' in attached: raise RuntimeError(str(attached['exceptionDetails']))
            if rec:
                info['intendedPinnedIdMatches']=pinned==ext_id
                info['nativeToolbarPinned']=await sw.evaluate('async()=> (await chrome.action.getUserSettings()).isOnToolbar')
                info['toolbarCaptureMethod']='Win32 test window only; software Chromium compositing for native toolbar pixels'
                popup_url=f'chrome-extension://{ext_id}/popup.html'
                for attempt in range(30):
                    target_list=(await root.send('Target.getTargets'))['targetInfos']
                    p=next((obj for obj in target_list if obj['url']==popup_url),None)
                    if p:
                        break
                    if attempt==10:
                        await sw.evaluate("async()=>await chrome.action.openPopup()")
                    await asyncio.sleep(.1)
                else:
                    raise RuntimeError('Native toolbar popup target unavailable')
                panel=Attached(root)
                await panel.attach(p['targetId'])
                for _ in range(30):
                    if await panel.js("Boolean(document.querySelector('#session-counts'))"):
                        break
                    await asyncio.sleep(.1)
                await panel.js("document.querySelector('#session-counts').scrollIntoView({block:'center'})")
                hwnd=browser_window(profile)
                info['nativeTestWindowFound']=bool(hwnd)
                info['counterBefore']=await panel.js("document.querySelector('#session-counts').innerText")
                info['initialGunshotCount']=(await status())['counts'].get('gunshot',0)
                await client.js("""(()=>{const q=hushQA; q.out=q.gain.context.createMediaStreamDestination();q.gain.connect(q.out);
                   q.rec=new MediaRecorder(q.out.stream,{mimeType:'audio/webm;codecs=opus'});q.chunks=[];q.rec.ondataavailable=e=>q.chunks.push(e.data);
                   q.finished=new Promise(res=>q.rec.onstop=async()=>{const a=new Uint8Array(await new Blob(q.chunks).arrayBuffer());
                      let s='';for(let i=0;i<a.length;i+=8192)s+=String.fromCharCode(...a.subarray(i,i+8192));res(btoa(s));});
                   q.rec.start();return true;})()""")
            start=time.monotonic();frames=[];rows=[];found=False;best=-1
            while time.monotonic()-start<(30.5 if rec else 6):
                tick=time.monotonic()-start
                state=await status()
                amp=await client.js("""(()=>{const a=new Float32Array(hushQA.ana.fftSize);hushQA.ana.getFloatTimeDomainData(a);
                   return {rms:Math.sqrt(a.reduce((s,x)=>s+x*x,0)/a.length),gain:hushQA.gain.gain.value};})()""")
                row=dict(at=round(tick,3),reason=state['reason'],**amp)
                rows.append(row)
                if rec:
                    badge,shot,counter,overlay=await asyncio.gather(
                        sw.evaluate("""async id=>({text:await chrome.action.getBadgeText({tabId:id}),
                            color:await chrome.action.getBadgeBackgroundColor({tabId:id})})""",tabid),
                        page.screenshot(type='jpeg',quality=80,timeout=8000),
                        panel.js("document.querySelector('#session-counts').innerText"),
                        overlay_text(c))
                    row.update(badge=badge, popupCounter=counter, overlayVisible=bool(overlay),overlayText=overlay,
                               gunshotCount=state['counts'].get('gunshot',0),event=state['currentEvent'])
                    frame,native,hits=await compose(Image.open(io.BytesIO(shot)),panel,hwnd,badge,tick,state['reason'],amp)
                    row.update(nativeToolbar=native, toolbarMatchingPixels=hits)
                    file=Path(td)/f'frame-{len(frames):05d}.jpg';frame.save(file,quality=85)
                    frames.append((tick,file))
                    if state['reason']=='rule:gunshot' and amp['gain']<0.2:
                        # Keep the strongest actual simultaneous observation for the still.
                        quality=4*int('총성' in overlay or 'gunshot' in overlay.lower())+2*int(native and hits>4)+int(counter!=info['counterBefore'])
                        if quality>best:
                            frame.save(EVIDENCE/'youtube-duck.png')
                            best=quality
                            info['stillAtSec']=row['at']
                        found=True
                await asyncio.sleep(.08 if rec else .2)
            info['after']=await video.evaluate(VIDEO)
            info['rows']=rows
            info['peakOutputRms']=max(r['rms'] for r in rows)
            info['ruleObservations']=sum(r['reason'].startswith('rule:') for r in rows)
            info['passedPlayback']=(info['after']['index']>=0 and info['after']['ready']>=2 and
                info['after']['time']>media['time']+.5 and info['peakOutputRms']>0)
            if rec:
                info['counterAfter']=await panel.js("document.querySelector('#session-counts').innerText")
                info['finalGunshotCount']=rows[-1]['gunshotCount']
                info['confirmedGunshotDuck']=found
                info['nativeAmberObservations']=sum(r['nativeToolbar'] and r['badge']['color'][:3]==[154,92,0]
                    and r['toolbarMatchingPixels']>4 for r in rows)
                encoded=await client.js('hushQA.rec.stop();hushQA.finished')
                audio=Path(td)/'audio.webm';audio.write_bytes(base64.b64decode(encoded))
                if found:
                    concat=Path(td)/'frames.ffconcat';lines=['ffconcat version 1.0']
                    for i,(at,file) in enumerate(frames):
                        duration=(frames[i+1][0] if i+1<len(frames) else 30.5)-at
                        lines+=["file '"+file.name+"'",f'duration {max(.01,duration):.6f}']
                    lines+=["file '"+frames[-1][1].name+"'"];concat.write_text('\n'.join(lines),encoding='ascii')
                    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(concat),'-i',str(audio),
                      '-t','30','-r','20','-c:v','libx264','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2',
                      '-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(EVIDENCE/'youtube-duck-30s.mp4')],check=True)
            else: await page.screenshot(path=str(EVIDENCE/(name+'-playback.png')))
        except Exception as e:
            info['error']=str(e)
            try:
                info['video']=await (await page.evaluate_handle(SELECT_VIDEO)).evaluate(VIDEO)
                info['visibleMessage']=(await page.locator('body').inner_text(timeout=4000))[:450]
                await page.screenshot(path=str(EVIDENCE/(name+'-attempt.png')),timeout=6000)
            except Exception: pass
        finally:
            info['finalUrl']=page.url
            (EVIDENCE/(name+'-playback.json')).write_text(json.dumps(info,indent=2,ensure_ascii=False),encoding='utf8')
            print(ascii({k:v for k,v in info.items() if k!='rows'}),flush=True)
            await ctx.close()
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('site',choices=SITES);parser.add_argument('--chromium',required=True)
    parser.add_argument('--url')
    parser.add_argument('--r5-preview-c',action='store_true')
    args=parser.parse_args()
    if args.r5_preview_c:
        EVIDENCE=Path('eval/evidence/v5-preview-c')
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    asyncio.run(run(args.site,args.chromium,args.url,Path('dist/r5-preview-c' if args.r5_preview_c else 'dist')))
