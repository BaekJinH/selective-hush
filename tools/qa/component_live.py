"""Aggregate-only native YouTube comparison during simultaneous playback in one tab."""
import argparse
import asyncio
import base64
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

from playwright.async_api import async_playwright

from component_inputs import RATE, OUT, WORK
from fast_chrome import TERMINAL
from fast_live import URL, VIDEO_ID, STATE, METER
from layered_stems import digest, json_write
from selective_playback import Attached, add_meter


async def run(args, *, local=WORK/'quiet-rifle.wav',
              local_sha='e11c6ef8016ab6346f100b23cf02f84556663382197661593a4a4afd634f0354',evidence_dir=OUT,
              measure_renderer_cpu=False):
    assert digest(args.archive)==args.sha256
    assert digest(local)==local_sha
    result={'url':URL,'sha256':args.sha256,'overlay':local.name,'overlaySha256':digest(local),
        'method':'Normally playing official YouTube video plus a locally decoded, licensed, looped speech/music/gunfire/fragment/blast overlay in the same tab. Each run retains only simultaneous mono input/output sample summaries. No YouTube waveform is returned or archived. Neither player source is split by the extension.',
        'attempts':[]}
    dest=evidence_dir/'youtube.json'
    if dest.exists():raise FileExistsError('Live measurement already exists')
    with tempfile.TemporaryDirectory(prefix='hush-component-live-',ignore_cleanup_errors=True) as tmp:
        ext=Path(tmp)/'extension'
        with ZipFile(args.archive) as z:
            z.extractall(ext);assert all(z.read(k)==(ext/k).read_bytes() for k in z.namelist())
        with (ext/'qa-summary.js').open('x',encoding='utf8') as f:f.write(METER)
        async with async_playwright() as pw:
            ctx=await pw.chromium.launch_persistent_context(str(Path(tmp)/'profile'),executable_path=args.browser,
                headless=False,ignore_default_args=['--disable-extensions','--mute-audio'],args=['--window-position=-10000,-10000',
                '--window-size=960,600','--enable-unsafe-extension-debugging','--autoplay-policy=no-user-gesture-required',
                '--disable-background-networking','--disable-renderer-backgrounding'])
            try:
                result['browser']=ctx.browser.version
                cdp=await ctx.browser.new_browser_cdp_session();ex=await cdp.send('Extensions.loadUnpacked',{'path':str(ext)})
                sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
                p=ctx.pages[0]
                await p.goto(URL,wait_until='domcontentloaded',timeout=35000)
                await p.wait_for_selector('video',timeout=14000)
                await p.evaluate("""()=>{const v=document.querySelector('video');v.muted=false;v.volume=.5;return v.play()}""")
                await asyncio.sleep(2)
                s=await p.evaluate(STATE);result['before']=s
                await asyncio.sleep(.7)
                assert s['id']==VIDEO_ID and not s['paused'] and (await p.evaluate(STATE))['time']>s['time']+.15,s
                # Only our licensed local clip is delivered into this tab. No remote audio is fetched via QA APIs.
                await p.evaluate("""async b64=>{const bytes=Uint8Array.from(atob(b64),x=>x.charCodeAt(0));
                    globalThis.qaCtx=new AudioContext({sampleRate:48000});await qaCtx.resume();
                    globalThis.qaLocalBuffer=await qaCtx.decodeAudioData(bytes.buffer);}""",
                    base64.b64encode(local.read_bytes()).decode('ascii'))
                tabs=(await cdp.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
                await cdp.send('Extensions.triggerAction',{'id':ex['id'],'targetId':next(x['targetId'] for x in tabs if x['url']==p.url)})
                await asyncio.sleep(2.5)
                off=Attached(cdp)
                infos=(await cdp.send('Target.getTargets'))['targetInfos']
                await off.attach(next(t['targetId'] for t in infos if t['url'].endswith('/offscreen.html')))
                proc=None
                if measure_renderer_cpu:
                    from component_renderer_cpu import cpu_snapshot, elapsed_cpu, identify_offscreen
                    try:
                        proc=await identify_offscreen(cdp,off)
                    except Exception as exc:
                        result['cpuProbeError']=repr(exc)
                tid=await sw.evaluate("async()=>(await chrome.tabCapture.getCapturedTabs()).find(t=>t.status==='active').tabId")
                async def status():
                    s=await off.js(f"chrome.runtime.sendMessage({{dest:'sw',type:'read',tabId:{tid}}})")
                    return s['value']['status']
                await add_meter(off,'dry','MediaStreamAudioSourceNode');await add_meter(off,'wet','GainNode',TERMINAL)
                await off.js("meters.dry.node.context.audioWorklet.addModule('qa-summary.js')")
                for name,levels in [('original',{}),('effects-mute',{'gunshot':0,'explosion':0,'fragment':0}),('dog-mute',{'dog_bark':0})]:
                    await p.evaluate("""async()=>{const v=document.querySelector('video');v.pause();v.volume=.5;
                        v.currentTime=0;if(v.seeking)await new Promise(r=>v.addEventListener('seeked',r,{once:true}));}""")
                    await sw.evaluate("levels=>chrome.storage.local.set({componentLevels:levels})",levels)
                    for _ in range(60):
                        st=await status()
                        if st.get('ready') and {k:v for k,v in st['levels'].items() if v!=1}==levels:break
                        await asyncio.sleep(.1)
                    assert st.get('ready') and {k:v for k,v in st['levels'].items() if v!=1}==levels and not st.get('error'),st
                    await p.evaluate("""async()=>{const v=document.querySelector('video');await v.play();
                        const src=qaCtx.createBufferSource();src.buffer=qaLocalBuffer;src.loop=true;src.connect(qaCtx.destination);
                        src.start();globalThis.qaOverlay=src;globalThis.qaOverlayStart=qaCtx.currentTime;}""")
                    begin=await p.evaluate(STATE)
                    stamp=cpu_snapshot(proc) if proc else None
                    await off.js("""(()=>{const ctx=meters.dry.node.context;
                      const meter=new AudioWorkletNode(ctx,'qa-live-summary',{numberOfInputs:2,numberOfOutputs:0,
                        channelCount:1,channelCountMode:'explicit',processorOptions:{delay:DELAY}});
                      meters.dry.node.connect(meter,0,0);meters.wet.node.connect(meter,0,1);
                      globalThis.qaSummary=null;meter.port.onmessage=e=>{globalThis.qaSummary=e.data};
                      globalThis.qaSink=meter;})()""".replace('DELAY',str(st['latencySamples'])))
                    agg=None
                    for _ in range(36):
                        await asyncio.sleep(1.);agg=await off.js('globalThis.qaSummary')
                        if agg:break
                    assert agg and agg['n']==30*RATE
                    cpu=elapsed_cpu(proc,stamp) if proc else None
                    # Generic historical summary worklet also counts 0.25 peaks; this build has no such limit.
                    keep={'n','rate','dryPeak','wetPeak','dryRms','wetRms','gainDb','energetic10msFrames','energetic10msFramesAtOrBelow20pct'}
                    agg={k:v for k,v in agg.items() if k in keep}
                    end=await p.evaluate(STATE)
                    played=await p.evaluate("()=>{qaOverlay.stop();qaOverlay.disconnect();return qaCtx.currentTime-qaOverlayStart}")
                    assert end['id']==VIDEO_ID and not end['paused'] and end['time']-begin['time']>=28.5 and played>=30, (begin,end,played)
                    assert not end['muted'] and abs(end['volume']-.5)<.01 and agg['dryRms']>1e-3
                    await off.js("meters.dry.node.disconnect(qaSink);meters.wet.node.disconnect(qaSink);qaSink.port.close()")
                    row=dict(mode=name,levels=levels,begin=begin,end=end,localOverlaySeconds=played,aggregate=agg)
                    if cpu:row['offscreenRendererCpu']=cpu
                    result['attempts'].append(row)
                    json_write(dest,result)
                    print(name,agg['gainDb'],played,end['time']-begin['time'],flush=True)
                result['complete']=True
            except Exception as e:
                result['complete']=False;result['error']=str(e)[:800]
            finally:
                json_write(dest,result)
                await ctx.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',type=Path,required=True);p.add_argument('--sha256',required=True)
    p.add_argument('--browser',required=True)
    p.add_argument('--local',type=Path,help='Licensed local comparison mix with an independently pinned digest.')
    p.add_argument('--local-sha256')
    p.add_argument('--output',type=Path,default=OUT)
    args=p.parse_args()
    if bool(args.local) != bool(args.local_sha256):
        p.error('--local and --local-sha256 must be supplied together')
    options={'local':args.local,'local_sha':args.local_sha256} if args.local else {}
    asyncio.run(run(args,evidence_dir=args.output,**options))
