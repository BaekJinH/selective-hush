"""Attempt 30 s of normal YouTube playback on the user-supplied URL, retaining only aggregate measurements."""
import argparse
import asyncio
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

from playwright.async_api import async_playwright
from fast_chrome import TERMINAL
from fast_inputs import EVIDENCE, digest, json_write
from selective_playback import add_meter, Attached

VIDEO_ID='PIba2S80FoQ'
URL='<third-party-video-url-removed>'+VIDEO_ID
STATE="""()=>{const v=document.querySelector('video'),p=document.querySelector('#movie_player');
 return {id:p?.getVideoData?.()?.video_id??null,title:p?.getVideoData?.()?.title??document.title,
   paused:v?.paused??null,muted:v?.muted??null,volume:v?.volume??null,time:v?.currentTime??null,
   ready:v?.readyState??null,duration:Number.isFinite(v?.duration)?v.duration:null,error:v?.error?.message??null,
   message:document.querySelector('.ytp-error-content-wrap, .yt-playability-error-supported-renderers')?.innerText?.slice(0,300)??null};}"""
METER="""class SummaryMeter extends AudioWorkletProcessor{
 constructor(options){super();this.delay=new Float32Array(options.processorOptions.delay);this.pos=0;
 this.n=0;this.dp=0;this.wp=0;this.d2=0;this.w2=0;this.over=0;this.wetOver=0;this.maxOnOver=0;
 this.fdry=0;this.fwet=0;this.eligible=0;this.under20=0;}
 process(inputs){const d=inputs[0]?.[0],w=inputs[1]?.[0];if(!d||!w)return true;
 for(let i=0;i<d.length;i++){
   const delayed=this.delay[this.pos];this.delay[this.pos]=d[i];this.pos=(this.pos+1)%this.delay.length;
   const x=Math.abs(delayed),y=Math.abs(w[i]);this.n++;
   if(this.n<=this.delay.length)continue;
   this.dp=Math.max(this.dp,x);this.wp=Math.max(this.wp,y);this.d2+=x*x;this.w2+=y*y;
   this.fdry+=x*x;this.fwet+=y*y;
   if((this.n-this.delay.length)%Math.round(.01*sampleRate)===0){
     if(this.fdry>1e-6*Math.round(.01*sampleRate)){this.eligible++;if(this.fwet<=.04*this.fdry)this.under20++;}
     this.fdry=0;this.fwet=0;}
   if(x>.25){this.over++;this.maxOnOver=Math.max(this.maxOnOver,y);}if(y>.25001)this.wetOver++;
   if(this.n===30*sampleRate+this.delay.length){
     this.port.postMessage({n:30*sampleRate,rate:sampleRate,dryPeak:this.dp,wetPeak:this.wp,
       dryRms:Math.sqrt(this.d2/(30*sampleRate)),wetRms:Math.sqrt(this.w2/(30*sampleRate)),
       gainDb:10*Math.log10(this.w2/this.d2),aboveCeilingInputSamples:this.over,
       aboveCeilingOutputSamples:this.wetOver,maxWetAtOverCeilingInput:this.maxOnOver,
       energetic10msFrames:this.eligible,energetic10msFramesAtOrBelow20pct:this.under20});return false;}
 }return true;
}}
registerProcessor('qa-live-summary',SummaryMeter);"""


async def run(args):
    report={'url':URL,'sha256':digest(args.archive),'method':'Normal YouTube playback in a fresh installed Chrome profile. A local 30-second two-input summary-only observer pairs the captured stream with its stereo terminal after accounting for the fixed algorithmic delay. No waveform, screenshot or video is archived.'}
    assert report['sha256']==args.sha256
    dest=EVIDENCE/('youtube-dog-only.json' if args.dog_only else 'youtube.json')
    with tempfile.TemporaryDirectory(prefix='hush-live-',ignore_cleanup_errors=True) as folder:
      ext=Path(folder)/'extension'
      with ZipFile(args.archive) as archive:
        archive.extractall(ext)
        assert all(archive.read(n)==(ext/n).read_bytes() for n in archive.namelist())
      with (ext/'qa-live-summary.js').open('x',encoding='utf8') as f:f.write(METER)
      async with async_playwright() as pw:
        ctx=await pw.chromium.launch_persistent_context(str(Path(folder)/'profile'),executable_path=args.browser,
            headless=False,ignore_default_args=['--disable-extensions','--mute-audio'],
            args=['--window-position=-10000,-10000','--window-size=960,600','--disable-background-networking',
                  '--enable-unsafe-extension-debugging','--autoplay-policy=no-user-gesture-required'])
        try:
            report['chrome']=ctx.browser.version
            cdp=await ctx.browser.new_browser_cdp_session()
            loaded=await cdp.send('Extensions.loadUnpacked',{'path':str(ext)})
            sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
            page=ctx.pages[0]
            await page.goto(URL,wait_until='domcontentloaded',timeout=30000)
            await page.wait_for_selector('video',timeout=14000)
            await page.evaluate("""()=>{const v=document.querySelector('video');v.muted=false;v.volume=1;void v.play().catch(()=>{});}""")
            await asyncio.sleep(2.)
            start=await page.evaluate(STATE)
            report['pageBeforeCapture']=start
            if start['ready']<2 or start['paused'] or start['id']!=VIDEO_ID:
                raise RuntimeError('Requested video did not begin normal playback.')
            # Verify motion before seeking to zero. The playhead at the actual
            # start/end is preserved; startup time is never labeled playback.
            await asyncio.sleep(.65)
            if (await page.evaluate(STATE))['time'] <= start['time']+.2:
                raise RuntimeError('YouTube playhead failed to advance.')
            tabs=(await cdp.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
            target=next(t for t in tabs if t['url']==page.url)
            await cdp.send('Extensions.triggerAction',{'id':loaded['id'],'targetId':target['targetId']})
            await asyncio.sleep(2.5)
            infos=(await cdp.send('Target.getTargets'))['targetInfos']
            off=Attached(cdp)
            await off.attach(next(t['targetId'] for t in infos if t['url'].endswith('/offscreen.html')))
            tab_id=await sw.evaluate("async()=>(await chrome.tabCapture.getCapturedTabs()).find(t=>t.status==='active').tabId")
            async def state():
                v=await off.js(f"chrome.runtime.sendMessage({{dest:'sw',type:'read',tabId:{tab_id}}})")
                return v['value']
            before=await state()
            assert before['status']['peakReady'] and not before['status'].get('peakError'), before
            if args.dog_only:
                # Compare classification alone using the same regular settings
                # RPC used by the popup. Keep the fresh profile's Med dog level.
                await page.evaluate("document.querySelector('video').pause()")
                ordinary=before['settings']
                isolated={**ordinary,'preset':'custom','guard':False,'peakEnabled':False,
                    'rules':{k:{**v,'enabled':k=='dog_bark'} for k,v in ordinary['rules'].items()}}
                configure=dict(dest='sw',type='settings',tabId=tab_id,settings=isolated)
                result=await off.js('chrome.runtime.sendMessage('+json.dumps(configure)+')')
                if not result.get('ok'):raise RuntimeError(result)
                await asyncio.sleep(2.)
                before=await state()
                assert not before['settings']['peakEnabled'] and not before['settings']['guard']
                assert [k for k,v in before['settings']['rules'].items() if v['enabled']]==['dog_bark']
                report['settings']=before['settings']
            await add_meter(off,'dry','MediaStreamAudioSourceNode')
            await add_meter(off,'wet','GainNode',TERMINAL)
            await off.js("meters.dry.node.context.audioWorklet.addModule('qa-live-summary.js')")
            # Reset media time on the official player once, without obtaining
            # media URLs or bypassing site controls.
            await page.evaluate("()=>{const v=document.querySelector('video');v.currentTime=0;void v.play().catch(()=>{});}")
            await page.wait_for_function("()=>{const v=document.querySelector('video');return v.readyState>=3&&!v.paused&&!v.seeking;}",timeout=5000)
            report['begin']=await page.evaluate(STATE)
            await off.js("""(()=>{const ctx=meters.dry.node.context;
              const sink=new AudioWorkletNode(ctx,'qa-live-summary',{numberOfInputs:2,numberOfOutputs:0,
                channelCount:1,channelCountMode:'explicit',processorOptions:{delay:DELAY}});
              meters.dry.node.connect(sink,0,0);meters.wet.node.connect(sink,0,1);
              globalThis.summary=null;sink.port.onmessage=e=>{globalThis.summary=e.data};globalThis.qaSink=sink;
            })()""".replace('DELAY',str(before['status']['peakLatencySamples'])))
            for _ in range(33):
                await asyncio.sleep(1.)
                summary=await off.js('globalThis.summary')
                if summary:break
            if not summary:raise RuntimeError('No complete 30-second aggregate arrived.')
            report['end']=await page.evaluate(STATE)
            report['aggregate']=summary
            status=(await state())['status']
            report['counterDeltas']={k:n-before['status']['counts'].get(k,0) for k,n in status['counts'].items()}
            report['guardDelta']=status['guardCount']-before['status']['guardCount']
            report['validPlayback']=report['end']['id']==VIDEO_ID and report['end']['time']-report['begin']['time']>=29 and summary['dryRms']>1e-4
        except Exception as exc:
            report['validPlayback']=False
            report['error']=str(exc)[:600]
            try: report['finalPage']=await page.evaluate(STATE)
            except Exception: pass
        finally:
            await ctx.close()
            json_write(dest,report)
            print(json.dumps(report,ensure_ascii=True))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',required=True,type=Path)
    p.add_argument('--browser',required=True)
    p.add_argument('--sha256',required=True)
    p.add_argument('--dog-only',action='store_true',help='Disable peak/guard and enable only the Med dog rule.')
    asyncio.run(run(p.parse_args()))
