"""Check transport continuity while activating capture on an already playing tab."""
import argparse
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from playwright.async_api import async_playwright
from scipy.io import wavfile

from layered_latency import start_loopback


def read_transition(path):
    rate,pcm=wavfile.read(path);samples=pcm.astype(np.float64)
    if pcm.ndim==2:samples=samples.mean(axis=1)
    window=round(.010*rate);hop=round(.001*rate)
    blocks=sliding_window_view(samples,window)[::hop]
    tones=[]
    for hz in (800,2200):
        phase=2*np.pi*hz*np.arange(window)/rate
        amp=np.hypot(np.einsum('ij,j->i',blocks,np.cos(phase)),np.einsum('ij,j->i',blocks,np.sin(phase)))
        tones.append(amp*2/window)
    signal,control=tones
    before=np.median(signal[200:600]);after=np.median(signal[-500:-100])
    ref=np.median(control[200:600])
    if before<=0 or after<=0 or ref<=0:raise ValueError('Missing sustained tone')
    def longest(mask):
        runs=np.flatnonzero(np.diff(np.r_[False,mask,False])).reshape((-1,2))
        return int(max((b-a for a,b in runs),default=0))
    body=slice(600,-300)
    ref_active=control[body]>.8*ref
    return {'sampleRate':rate,'totalFrames':len(samples),'hopMs':hop*1000/rate,
            'controlCoverage':float(np.mean(ref_active)),
            'longestTestBelowMinus30dBMs':longest((signal[body]<.031623*before)&ref_active)*hop*1000/rate,
            'longestTestBelowMinus6dBMs':longest((signal[body]<.501187*before)&ref_active)*hop*1000/rate,
            'settledChangeDb':float(20*np.log10(after/before)),
            'method':'10 ms integral-cycle projections at 1 ms hops; require simultaneous uncaptured 2200 Hz control.'}


async def run(args):
    archive=args.archive.resolve();result={'archive':archive.name,'sha256':sha256(archive.read_bytes()).hexdigest()}
    if result['sha256']!=args.sha256:raise ValueError('Wrong ZIP')
    with tempfile.TemporaryDirectory(prefix='hush-startup-',ignore_cleanup_errors=True) as tmp:
        folder=Path(tmp);ext=folder/'ext'
        with ZipFile(archive) as z:z.extractall(ext)
        async with async_playwright() as pw:
            ctx=await pw.chromium.launch_persistent_context(str(folder/'profile'),executable_path=args.browser,headless=False,
                ignore_default_args=['--disable-extensions','--mute-audio'],args=['--window-position=-10000,-10000',
                '--enable-unsafe-extension-debugging','--disable-background-networking','--autoplay-policy=no-user-gesture-required'])
            try:
                root=await ctx.browser.new_browser_cdp_session()
                eid=(await root.send('Extensions.loadUnpacked',{'path':str(ext)}))['id']
                match=lambda sw:sw.url.startswith('chrome-extension://'+eid+'/')
                sw=next((w for w in ctx.service_workers if match(w)),None) or await ctx.wait_for_event('serviceworker',predicate=match)
                await sw.evaluate("chrome.storage.local.set({componentLevels:{}})")
                url='http://127.0.0.1/hush-continuity'
                await ctx.route(url+'*',lambda r:r.fulfill(content_type='text/html',body='<title>Local continuous synthetic tone</title>'))
                control,player=ctx.pages[0],await ctx.new_page()
                for page,hz in [(control,2200),(player,800)]:
                    await page.goto(url+str(hz))
                    await page.evaluate("""async hz=>{
                      const ctx=new AudioContext(),o=ctx.createOscillator(),g=ctx.createGain();
                      o.frequency.value=hz;g.gain.value=.04;o.connect(g).connect(ctx.destination);
                      await ctx.resume();o.start();
                    }""",hz)
                await player.bring_to_front();await asyncio.sleep(.4)
                tabs=(await root.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
                target=next(t['targetId'] for t in tabs if t['url']==player.url)
                pid=next(p['id'] for p in (await root.send('SystemInfo.getProcessInfo'))['processInfo'] if p['type']=='browser')
                proc,recording,error=await start_loopback(folder,pid,'startup')
                if not proc:raise RuntimeError(error)
                try:
                    await asyncio.sleep(.85)
                    await root.send('Extensions.triggerAction',{'id':eid,'targetId':target})
                    await asyncio.sleep(2.2)
                    tabs=await sw.evaluate("chrome.tabCapture.getCapturedTabs()")
                    assert len(tabs)==1 and tabs[0]['status']=='active'
                    graph=(await sw.evaluate("id=>chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})",tabs[0]['tabId']))['value']
                    assert graph['ready'] and not graph.get('error') and all(v==1 for v in graph['levels'].values())
                finally:
                    _,err=await asyncio.wait_for(proc.communicate(b'\n'),8)
                    if proc.returncode:raise RuntimeError(err.decode(errors='replace')[-500:])
                result.update(browser=ctx.browser.version,active=True,ready=graph['ready'],metrics=read_transition(recording))
            finally:await ctx.close()
    args.output.parent.mkdir(exist_ok=True,parents=True)
    args.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(result['metrics'])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--browser',required=True)
    p.add_argument('--archive',type=Path,required=True);p.add_argument('--sha256',required=True)
    p.add_argument('--output',type=Path,required=True);asyncio.run(run(p.parse_args()))
