"""Measure the frozen fast preview's default, mute, bypass and classification paths in local Chrome."""
import argparse
import asyncio
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from playwright.async_api import async_playwright
from scipy.io import wavfile

from context_chrome import registration
from fast_inputs import WORK, EVIDENCE, INPUTS, RATE, digest, json_write
from layered_chrome import attach_probes, record_case
from layered_p90 import shifted_reference
from selective_playback import PROBE, db

URL = "http://127.0.0.1/fast-diagnostic"
TERMINAL = """function(kind){
 const nodes=this.filter(g=>g.context.state==='running' && g.channelCountMode==='explicit' && g.channelCount===2);
 if(nodes.length!==1)throw Error('Expected one production terminal gain, got '+nodes.length);
 meters[kind]={node:nodes[0],nodes,frames:[]};
}"""


def gain_db(wet,dry):
    energy=float(np.dot(dry,dry))
    if energy<=1e-24:return None
    return db(np.linalg.norm(wet)/np.sqrt(energy))


def measure(path,row):
    with np.load(path) as pair:
        dry=pair['dry'].astype(float)
        wet=pair['wet'].astype(float)
    over=np.flatnonzero(abs(dry)>.25)
    i=int(over[0]) if len(over) else None
    start,end=[round(RATE*t) for t in row['eventSec']]
    # These gains use the two simultaneous taps, independent of source clock alignment.
    framelen=RATE//100
    frame_dry=dry[:len(dry)//framelen*framelen].reshape(-1,framelen)
    frame_wet=wet[:frame_dry.size].reshape(frame_dry.shape)
    ref=np.mean(frame_dry**2,axis=1)
    ratio=np.sqrt(np.mean(frame_wet**2,axis=1)/np.maximum(ref,1e-24))
    energetic=ref>1e-6
    eligible=energetic & (np.arange(len(ratio))*framelen>=start) & (np.arange(len(ratio))*framelen<end)
    reduced=np.flatnonzero(eligible & (ratio<=.20))
    metrics={'dryPeak':float(max(abs(dry))),'wetPeak':float(max(abs(wet))),
        'maxAbsWetDry':float(max(abs(wet-dry))),'overallGainDb':gain_db(wet,dry),
        'eventGainDb':gain_db(wet[start:end],dry[start:end]),
        'firstOverCeilingMs':i/RATE*1000 if i is not None else None,
        'firstOverCeilingDry':float(abs(dry[i])) if i is not None else None,
        'firstOverCeilingWet':float(abs(wet[i])) if i is not None else None,
        'aboveCeilingInputSamples':len(over),'aboveCeilingOutputSamples':int(np.sum(abs(wet)>.25001)),
        'maxWetOnAboveCeilingInput':float(max(abs(wet[over]))) if len(over) else None,
        'first20pct10msFrameFromEventMs':(int(reduced[0])*framelen-start)*1000/RATE if len(reduced) else None,
        'energetic10msFrames':int(energetic.sum()),
        'energetic10msFramesUnderMinus3dB':int((energetic & (ratio<10**(-3/20))).sum())}
    if row['name']=='compound':
        for tag,a,b in [('lead',.1,1.25),('tail',5.,5.8)]:
            section=slice(round(a*RATE),round(b*RATE))
            metrics[tag+'GainDb']=gain_db(wet[section],dry[section])
        # For this mono fixture the linked broadband gain is identical on each stem.
        # Estimate it from simultaneous wet/dry samples. Exclude low-amplitude
        # dry samples from this division and interpolate through the zero crossings.
        nonzero=np.flatnonzero(abs(dry)>1e-5)
        gain=np.interp(np.arange(len(dry)),nonzero,wet[nonzero]/dry[nonzero])
        metrics['gainReconstructionRmsError']=float(np.sqrt(np.mean((dry*gain-wet)**2)))
        align=registration(WORK/(row['name']+'.wav'),path)
        metrics['drySourceRegistration']=align['correlation']
        if align['correlation']>=.98:
            with np.load(WORK/(row['name']+'.npz')) as stems:
                aligned={tag:shifted_reference(stems[tag],align['centers'],align['offsets']) for tag in stems}
            # Source-defined target-active 10ms windows; the exact same mask
            # measures the simultaneous voice and musical bed.
            source=aligned['target']
            chunks=source[:frame_dry.size].reshape(frame_dry.shape)
            mask=np.repeat(np.mean(chunks**2,axis=1)>1e-5,framelen)
            metrics['targetActiveSec']=float(mask.sum()/RATE)
            metrics['overlapStemGainDb']={tag:gain_db((values*gain)[:len(mask)][mask],values[:len(mask)][mask]) for tag,values in aligned.items()}
    return metrics,dry,wet


async def run(args):
    archive=args.archive.resolve()
    sha=digest(archive)
    if sha!=args.sha256:raise ValueError('ZIP differs from frozen hash')
    if digest(INPUTS)!='965bcd8ea90e76eec67f6c3cf12463670e14a07d768d8aaadf0943d7ec3e98e7':
        raise ValueError('Development manifest changed')
    cases=json.loads(INPUTS.read_bytes())['cases']
    if args.supplementary:
        compound=next(row for row in cases if row['name']=='compound')
        cases=[{**compound,'modes':['peak-only','rules-only']}]
    for row in cases:assert digest(WORK/(row['name']+'.wav'))==row['inputSha256']
    output=EVIDENCE/args.label
    output.mkdir(parents=True,exist_ok=False)
    raw=WORK/args.label
    raw.mkdir(parents=True,exist_ok=False)
    lookup={r['name']:WORK/(r['name']+'.wav') for r in cases}
    async def serve(route):
        url=route.request.url
        if url==URL: return await route.fulfill(content_type='text/html',body='<title>Local fast preview measurement</title>')
        if url.startswith(URL+'/') and url.split('/')[-1] in lookup:
            return await route.fulfill(content_type='audio/wav',path=lookup[url.split('/')[-1]])
        return await route.abort()
    with tempfile.TemporaryDirectory(prefix='hush-fast-',ignore_cleanup_errors=True) as tmp:
      ext=Path(tmp)/'extension'
      with ZipFile(archive) as package:
        package.extractall(ext)
        assert all(package.read(n)==(ext/n).read_bytes() for n in package.namelist())
      with (ext/'qa-paired-observer.js').open('x',encoding='utf8') as f:f.write(PROBE)
      async with async_playwright() as pw:
        ctx=await pw.chromium.launch_persistent_context(str(Path(tmp)/'profile'),executable_path=args.browser,headless=True,
            ignore_default_args=['--disable-extensions','--mute-audio'],args=['--enable-unsafe-extension-debugging',
            '--autoplay-policy=no-user-gesture-required','--disable-background-networking',
            '--disable-renderer-backgrounding','--disable-background-timer-throttling'])
        try:
            await ctx.route('http://127.0.0.1/**',serve)
            cdp=await ctx.browser.new_browser_cdp_session()
            await cdp.send('Extensions.loadUnpacked',{'path':str(ext)})
            sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
            page=ctx.pages[0]
            await page.goto(URL)
            await page.evaluate("""async names=>{
              globalThis.playCtx=new AudioContext({sampleRate:48000});await playCtx.resume();globalThis.tracks={};
              for(const name of names)tracks[name]=await playCtx.decodeAudioData(await(await fetch(location.href+'/'+name)).arrayBuffer());
            }""",list(lookup))
            await ctx.set_offline(True)
            off,tab_id=await attach_probes(cdp,sw,URL,TERMINAL)
            async def rpc(dest,kind,**payload):
                request=dict(dest=dest,type=kind,tabId=tab_id,**payload)
                # A runtime message sent by the SW itself is not delivered to the SW.
                result=await off.js('chrome.runtime.sendMessage('+json.dumps(request)+')') if dest=='sw' else await sw.evaluate('(m)=>chrome.runtime.sendMessage(m)',request)
                if not result.get('ok'): raise RuntimeError(result)
                return result.get('value')
            initial=await rpc('sw','read')
            settings=initial['settings']
            assert settings['peakEnabled'] and settings['peakCeiling']==.25 and settings['preDelayMs']==0
            def build_mode(mode):
                if mode in ('default','bypass'):return settings
                if mode=='rules-only':return {**settings,'peakEnabled':False}
                keep_on=(mode=='classifier')
                return {**settings,'guard':False,'peakEnabled':mode in ('peak-only','mute'),'peakMute':mode=='mute',
                    'rules':{k:{**rule,'enabled':keep_on,'level':.15,'action':'reduce'} for k,rule in settings['rules'].items()}}
            records=[]
            report={'archive':archive.name,'archiveSha256':sha,'inputManifestSha256':digest(INPUTS),'initialSettings':settings,
                'browser':await cdp.send('Browser.getVersion'),'offlineDuringCapture':True,'records':records}
            modes=('peak-only','rules-only') if args.supplementary else ('default','bypass','mute','classifier','no-rules','speech')
            for mode in modes:
                await rpc('sw','settings',settings=build_mode(mode))
                await sw.evaluate("(idx)=>chrome.storage.local.set({fastExtraSounds:{indices:idx,level:.15}})",[0] if mode=='speech' else [])
                await asyncio.sleep(.6)
                for row in (r for r in cases if mode in r['modes']):
                    before=(await rpc('sw','read'))['status']
                    assert before['active'] and before['peakReady'] and not before.get('error') and not before.get('peakError'), before
                    async def hold():
                        while True:
                            await rpc('audio','compare',held=True)
                            await asyncio.sleep(.7)
                    pulse=None
                    if mode=='bypass':
                        await rpc('audio','compare',held=True)
                        pulse=asyncio.create_task(hold())
                        await asyncio.sleep(.25)
                    path=raw/(mode+'-'+row['name']+'.npz')
                    try:
                        corr,_,_,_=await record_case(page,off,row,before['peakLatencySamples'],path,WORK)
                    finally:
                        if pulse:
                            pulse.cancel()
                            try:await pulse
                            except asyncio.CancelledError:pass
                            await rpc('audio','compare',held=False)
                    after=(await rpc('sw','read'))['status']
                    assert not after.get('error') and not after.get('peakError'),after
                    metrics,dry,wet=measure(path,row)
                    counts={label: c-before['counts'].get(label,0) for label,c in after['counts'].items()
                            if c!=before['counts'].get(label,0)}
                    record=dict(mode=mode,scene=row['name'],captureSha256=digest(path),
                        assumedInternalDelaySamples=before['peakLatencySamples'],sampleRate=before['sampleRate'],
                        globalDrySourceCorr=corr,events=counts,guardEvents=after['guardCount']-before['guardCount'],metrics=metrics)
                    records.append(record)
                    if row['name'] in ('compound','cannon') and mode in ('default','mute','peak-only'):
                        # Common unity scale. These two taps are from the same Chrome playback.
                        for suffix,x in [('original',dry),('output',wet)]:
                            wavfile.write(output/(row['name']+'-'+mode+'-'+suffix+'.wav'),RATE,np.rint(np.clip(x,-1,1)*32767).astype('<i2'))
                    json_write(output/'results.json',report)
                    print(mode,row['name'],'peak',round(metrics['wetPeak'],4),'dB',round(metrics['overallGainDb'],3),'events',counts,flush=True)
        finally:
            await ctx.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--browser',required=True)
    p.add_argument('--archive',required=True,type=Path)
    p.add_argument('--sha256',required=True)
    p.add_argument('--label',default='chrome')
    p.add_argument('--supplementary',action='store_true',help='Measure independent peak/rule contributions on the same registered compound scene.')
    asyncio.run(run(p.parse_args()))
