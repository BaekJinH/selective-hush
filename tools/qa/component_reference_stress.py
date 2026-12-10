"""Check the actual Chrome output for silent chunks under simultaneous registered-sample load."""
import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile

import numpy as np
from playwright.async_api import async_playwright
from scipy.io import wavfile
from scipy.signal import correlate

from layered_latency import start_loopback
from selective_playback import add_meter
from sites import Attached


def measure_wav(recording):
    rate,pcm=wavfile.read(recording); samples=pcm.astype(np.float64)
    if np.issubdtype(pcm.dtype,np.integer):samples/=max(abs(np.iinfo(pcm.dtype).min),np.iinfo(pcm.dtype).max)
    if samples.ndim==1:samples=samples[:,None]
    # Ignore recorder opening and stopping, measure whole blocks at its center.
    size=round(rate*.005); body=samples[rate//2:-rate//2]; body=body[:len(body)//size*size]
    rms=np.sqrt(np.mean(body.reshape(-1,size,samples.shape[1])**2,axis=(1,2)))
    quiet=rms<.0001; edges=np.flatnonzero(np.diff(np.r_[False,quiet,False])).reshape(-1,2)
    return {'sampleRate':rate,'blockMs':5,'blocks':int(len(rms)),'minRms':float(np.min(rms)),
        'medianRms':float(np.median(rms)),'quietBlocks':int(np.sum(quiet)),
        'longestQuietMs':int(max((b-a for a,b in edges),default=0))*5}


async def audition(page,sw,fixtures,refs,pid,temp,folder,mode):
    """Output is synthetic input only. Preserve every frame from the first common media origin."""
    folder.mkdir(parents=True,exist_ok=True)
    await page.evaluate("()=>{playing.stop();globalThis.playing=null;}")
    active=mode=='four-registered'
    await sw.evaluate('s=>chrome.storage.local.set(s)',{'componentReferences':refs[:4] if active else [],
        'componentLevels':{'gunshot':.15,'explosion':.15,'fragment':.15} if active else {}})
    await asyncio.sleep(.8)
    proc,path,err=await start_loopback(temp,pid,'audition-'+mode)
    if not proc:raise RuntimeError(err)
    try:
        await asyncio.sleep(.4)
        await page.evaluate('()=>{play(4);playing.loop=false;}')
        await asyncio.sleep(5)
    finally:
        _,err=await asyncio.wait_for(proc.communicate(b'\n'),8)
        if proc.returncode:raise RuntimeError(err.decode(errors='replace')[-300:])
    rate,pcm=wavfile.read(path)
    assert rate==48000 and pcm.ndim==2
    full=folder/(mode+'-full.wav');full.write_bytes(path.read_bytes())
    samples=pcm.astype(float)
    if np.issubdtype(pcm.dtype,np.integer):samples/=max(abs(np.iinfo(pcm.dtype).min),np.iinfo(pcm.dtype).max)
    mono=samples.mean(axis=1)
    # The first quarter second contains the same bed, before any registered signature.
    # Match the start including the preceding silence; periodic bed cycles cannot shift this boundary.
    original=np.fromfile(fixtures/'mixture-4.f32','<f4').reshape(-1,2).mean(axis=1)
    lead=rate//12;template=np.r_[np.zeros(lead),original[:rate//5]]
    body=mono[:rate*2];numerator=correlate(body,template,mode='valid',method='fft')
    energy=np.r_[0.,np.cumsum(body**2)]
    norm=np.sqrt(np.maximum(1e-20,energy[len(template):]-energy[:-len(template)])*np.dot(template,template))
    j=int(np.argmax(numerator/norm));start=j+lead
    score=float(numerator[j]/norm[j]);assert score>.75,(score,start)
    assert start+len(original)<=len(pcm)
    cropped=folder/(mode+'.wav');wavfile.write(cropped,rate,pcm[start:start+len(original)])
    return {'mode':mode,'dryBedCorrelation':score,'firstSampleInFullCapture':start,'sampleRate':rate,
        'frames':len(original),'sha256':hashlib.sha256(cropped.read_bytes()).hexdigest(),
        'fullSha256':hashlib.sha256(full.read_bytes()).hexdigest(),'alignment':'Matched shared initial bed with preceding silence. Fixed four-second crop, no warp, leveling or silence removal.'}


async def main(a):
    assert hashlib.sha256(a.archive.read_bytes()).hexdigest()==a.sha256
    refs=json.loads((a.fixtures/'reference-controls.json').read_text(encoding='utf8')); assert len(refs)==8
    cases=[(0,4),(4,4),(8,8)] if not a.independent else [(0,4),(8,0),(1,1),(4,4),(8,8)]
    if a.routing:cases=[(0,4),*( (n,n) for n in (4,5,6,7,8))]
    if a.transition_probe:cases=[]
    playback_counts=sorted({0,1,4,8,*(mixed for _,mixed in cases)})
    result={'zip':a.archive.name,'sha256':a.sha256,'method':'Generated stereo test bed plus superimposed registered signals. '
        'Default built-in selections remain enabled. Observe process-only WASAPI output, no microphone, other-app or user audio. '
        'Numerical silence check at 5 ms; separate from audible quality, source suppression and long default-only CPU.',
        'fixtures':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(a.fixtures.glob('*')) if p.is_file()},'cases':[]}
    url='http://127.0.0.1/hush-exact-stress'
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        temp=Path(d);ext=temp/'ext'
        with ZipFile(a.archive) as z:z.extractall(ext)
        if a.independent or a.dev_projection or a.transition_probe:
            from component_reference_projection import PROBE
            with (ext/'qa-reference-pair.js').open('x',encoding='utf8') as f:f.write(PROBE)
        async with async_playwright() as pw:
            ctx=await pw.chromium.launch_persistent_context(str(temp/'profile'),executable_path=a.browser,headless=False,
                ignore_default_args=['--disable-extensions','--mute-audio'],args=['--window-position=-10000,-10000',
                '--enable-unsafe-extension-debugging','--disable-background-networking','--autoplay-policy=no-user-gesture-required'])
            try:
                cd=await ctx.browser.new_browser_cdp_session();eid=(await cd.send('Extensions.loadUnpacked',{'path':str(ext)}))['id']
                match=lambda w:w.url.startswith('chrome-extension://'+eid+'/')
                sw=next((w for w in ctx.service_workers if match(w)),None) or await ctx.wait_for_event('serviceworker',predicate=match)
                async def route(r):
                    suffix=r.request.url.removeprefix(url)
                    if not suffix: await r.fulfill(content_type='text/html',body='<title>Local registered-source workload</title>')
                    elif suffix in {f'/{n}' for n in playback_counts}:await r.fulfill(content_type='application/octet-stream',body=(a.fixtures/('mixture-'+suffix[1:]+'.f32')).read_bytes())
                    else:await r.abort()
                await ctx.route(url+'**',route);page=ctx.pages[0];await page.goto(url)
                await page.evaluate("""async ([root,indices])=>{
                  globalThis.ac=new AudioContext({sampleRate:48000});await ac.resume();globalThis.buffers={};
                  for(const n of indices){
                    const pcm=new Float32Array(await(await fetch(root+'/'+n)).arrayBuffer());
                    const b=ac.createBuffer(2,pcm.length/2,48000);
                    for(let c=0;c<2;c++){const x=b.getChannelData(c);for(let i=0;i<x.length;i++)x[i]=pcm[i*2+c];}
                    buffers[n]=b;
                  }
                  globalThis.play=n=>{if(globalThis.playing)playing.stop();const x=ac.createBufferSource();x.buffer=buffers[n];
                    x.loop=true;x.connect(ac.destination);x.start();globalThis.playing=x;};play(4);
                }""",[url,playback_counts])
                await page.bring_to_front()
                tabs=(await cd.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
                await cd.send('Extensions.triggerAction',{'id':eid,'targetId':next(t['targetId'] for t in tabs if t['url']==url)})
                await asyncio.sleep(1.3)
                active=await sw.evaluate("chrome.tabCapture.getCapturedTabs()");assert len(active)==1 and active[0]['status']=='active'
                tid=active[0]['tabId'];off=Attached(cd);targets=(await cd.send('Target.getTargets'))['targetInfos']
                await off.attach(next(t['targetId'] for t in targets if t['url'].endswith('/offscreen.html')))
                await add_meter(off,'dry','MediaStreamAudioSourceNode')
                pid=next(p['id'] for p in (await cd.send('SystemInfo.getProcessInfo'))['processInfo'] if p['type']=='browser')
                async def status():
                    return (await sw.evaluate("id=>chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})",tid))['value']
                for n,mixed in cases:
                    await sw.evaluate('refs=>chrome.storage.local.set({componentReferences:refs})',refs[:n])
                    await page.evaluate('n=>play(n)',mixed);await asyncio.sleep(.5)
                    proc,recording,err=await start_loopback(temp,pid,f'registered-{n}-mixed-{mixed}')
                    if not proc:raise RuntimeError(err)
                    def clock():
                        return off.js("""(()=>{const c=meters.dry.node.context,p=c.playbackStats??c.playoutStats;
                          return {currentTime:c.currentTime,state:c.state,stats:p?.toJSON?.()??null};})()""")
                    try:before=await clock();await asyncio.sleep(5);after=await clock()
                    finally:
                        _,err=await asyncio.wait_for(proc.communicate(b'\n'),8)
                        if proc.returncode:raise RuntimeError(err.decode(errors='replace')[-300:])
                    st=await status()
                    assert st['ready'] and not st.get('error')
                    result['cases'].append({'exactRegistrations':n,'simultaneouslyMixedSamples':mixed,
                        'before':before,'after':after,'output':measure_wav(recording),'ready':st['ready']})
                    a.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
                    row=result['cases'][-1]
                    print(f"{n}/{mixed} references/effects: {row['output']['quietBlocks']}/{row['output']['blocks']} quiet 5 ms blocks, "
                          f"{row['output']['longestQuietMs']} ms longest, "
                          f"{after['stats']['underrunEvents']-before['stats']['underrunEvents']} new underruns.",flush=True)
                if a.independent or a.dev_projection or a.transition_probe:
                    from component_reference_projection import record
                    projected=[(8,0),(1,1),(4,4),(8,8)] if a.independent else [(n,n) for n,mixed in cases if n==mixed]
                    if a.transition_probe:projected=[(4,4),(8,8),(4,4)]
                    captures=await record(off,sw,page,refs,a.pair_dir,status,projected,a.transition_probe)
                if a.audition_dir:
                    result['audition']=[]
                    for mode in ['original','four-registered']:
                        result['audition'].append(await audition(page,sw,a.fixtures,refs,pid,temp,a.audition_dir,mode))
                result['browser']=ctx.browser.version
            finally:await ctx.close()
    if a.independent or a.dev_projection or a.transition_probe:
        from component_reference_projection import analyze
        result['projection']=[{**analyze(a.fixtures,n,mixed,p,a.independent),**state} for n,mixed,p,state in captures]
    a.output.write_text(json.dumps(result,indent=2)+'\n',encoding='utf8');print([(c['exactRegistrations'],c['output']) for c in result['cases']])

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--browser',required=True);p.add_argument('--archive',type=Path,required=True)
    p.add_argument('--sha256',required=True);p.add_argument('--fixtures',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--independent',action='store_true');p.add_argument('--pair-dir',type=Path)
    p.add_argument('--dev-projection',action='store_true',help='Probe true individual component gains on the original timing workload.')
    p.add_argument('--routing',action='store_true',help='Exercise original development workload with five, six and seven registrations as well.')
    p.add_argument('--transition-probe',action='store_true',help='Schedule playback on a 512-frame source boundary and record 0→4, 4→8 and 8→4.')
    p.add_argument('--audition-dir',type=Path)
    args=p.parse_args()
    if (args.independent or args.dev_projection or args.transition_probe) and not args.pair_dir:p.error('Projection requires --pair-dir for generated paired captures')
    asyncio.run(main(args))
