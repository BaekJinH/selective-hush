"""Estimate added tab playback delay with real Chrome output clocks and isolated process loopback."""
import argparse
import asyncio
import hashlib
import json
import statistics
import sys
import tempfile
from pathlib import Path
import shutil
from zipfile import ZipFile

from playwright.async_api import async_playwright

from sites import Attached

HERE = Path(__file__).resolve().parent
SITE = 'http://127.0.0.1/hush-marker'
REFERENCE = SITE+'-reference'
COUNT = 7
SPACING = .45
WORKLET = """class OnsetMonitor extends AudioWorkletProcessor {
    last=-sampleRate;
    process(inputs) {
      const x=inputs[0]?.[0];
      if(x) for(let i=0;i<x.length;i++) {
        if(Math.abs(x[i])>.004){
          const frame=currentFrame+i;
          if(frame-this.last>sampleRate*.18) this.port.postMessage(frame/sampleRate);
          this.last=frame;
        }
      }
      return true;
    }
  }
  registerProcessor('onset-monitor',OnsetMonitor);
"""
INIT = """async () => {
    globalThis.ac=new AudioContext({latencyHint:'interactive'});
    const zero=ac.createConstantSource(); zero.offset.value=0; zero.connect(ac.destination); zero.start();
    await ac.resume();
}"""
SCHEDULE = """([count,spacing])=>{
  const first=ac.currentTime+.65;
  for(let j=0;j<count;j++) {
    const start=first+spacing*j;
    for(const [hz,destination] of [[800,bridge],[2200,ac.destination]]) {
      const osc=ac.createOscillator(),g=ac.createGain();
      g.gain.value=.08; osc.frequency.value=hz;osc.connect(g).connect(destination);
      osc.start(start);osc.stop(start+.055);
    }
  }
  return Array.from({length:count},(_,j)=>first+j*spacing);
}"""
CLOCK = """(()=>{const t=ac.getOutputTimestamp();
   return {contextTime:t.contextTime,wallMs:performance.timeOrigin+t.performanceTime,
     baseLatencyMs:ac.baseLatency*1000,outputLatencyMs:ac.outputLatency*1000,
     sampleRate:ac.sampleRate,state:ac.state};
})()"""


async def observe_output(cdp, fast=False):
    infos=(await cdp.send('Target.getTargets'))['targetInfos']
    off = Attached(cdp)
    await off.attach(next(t['targetId'] for t in infos if t['url'].endswith('/offscreen.html')))
    proto=await off.send('Runtime.evaluate',{'expression':'GainNode.prototype'})
    found=await off.send('Runtime.queryObjects',{'prototypeObjectId':proto['result']['objectId']})
    result=await off.send('Runtime.callFunctionOn',{'objectId':found['objects']['objectId'],'awaitPromise':True,
        'arguments':[{'value':fast}],
        'functionDeclaration':"""async function(fast){
          const paths=this.filter(n=>n.context.state==='running' &&
             (!fast || (n.channelCountMode==='explicit' && n.channelCount===2)));
          if(paths.length!==(fast?1:2) || paths.some(n=>n.context!==paths[0].context))
             throw Error('Unexpected terminal playback gains: '+paths.length);
          globalThis.ac=paths[0].context; globalThis.onsets=[];
          await ac.audioWorklet.addModule('qa-onset-monitor.js');
          globalThis.observer=new AudioWorkletNode(ac,'onset-monitor',{numberOfInputs:1,numberOfOutputs:0});
          for(const g of paths) g.connect(observer);
          observer.port.onmessage=({data})=>onsets.push(data);return true;
        }"""})
    if 'exceptionDetails' in result: raise RuntimeError(result['exceptionDetails'])
    return off


async def start_loopback(folder, pid, phase):
    recording=folder/(phase+'.wav')
    process=await asyncio.create_subprocess_exec(
        sys.executable,'-u',str(HERE/'loopback.py'),'capture',str(recording),str(pid),
        stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    try:
        if (await asyncio.wait_for(process.stdout.readline(),8)).strip()!=b'READY':
            raise RuntimeError('WASAPI recorder failed to initialize')
    except Exception:
        if process.returncode is None:
            process.kill()
        _,error=await process.communicate()
        return None,recording,error.decode(errors='replace')[-500:] or 'WASAPI process start failed or timed out'
    return process,recording,None


async def finish_loopback(p, recording, sustained):
    try:
        _,error=await asyncio.wait_for(p.communicate(b'\n'),8)
    except TimeoutError:
        p.kill()
        await p.wait()
        return {'error':'WASAPI stop timed out'}
    if p.returncode!=0:
        return {'error':error.decode(errors='replace')[-500:]}
    analysis=await asyncio.create_subprocess_exec(sys.executable,str(HERE/'loopback.py'),
               'analyse-sustained' if sustained else 'analyse',str(recording),
               stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    raw, err = await analysis.communicate()
    if analysis.returncode!=0:
        return {'error':err.decode(errors='replace')[-500:]}
    return json.loads(raw)


def wall_onsets(sample_times, clock):
    assert clock['contextTime']>0 and clock['state']=='running', clock
    return [clock['wallMs']+(t-clock['contextTime'])*1000 for t in sample_times]


async def phase(player, control, off, profile, pid, sustained):
    capture=off is not None
    name='captured' if capture else 'direct'
    recorder, path, error = await start_loopback(profile,pid,name)
    output=off.js if capture else player.evaluate
    await output('onsets.length=0')
    try:
        start_output,start_ref=await asyncio.gather(output(CLOCK),control.evaluate(CLOCK))
        reference=await control.evaluate(SCHEDULE,[COUNT,SPACING])
        await asyncio.sleep(.7+(COUNT-1)*SPACING+.5)
        end_output,end_ref=await asyncio.gather(output(CLOCK),control.evaluate(CLOCK))
        test = await output('onsets')
        if len(test)!=COUNT:
            raise RuntimeError(f'{name}: expected {COUNT} observed markers, got {test}')
        for a,b in ((start_output,end_output),(start_ref,end_ref)):
            if b['contextTime']-a['contextTime']<3.0 or b['wallMs']-a['wallMs']<3000:
                raise RuntimeError(f'{name}: output clock stopped: {a} {b}')
        delta=[t-r for t,r in zip(wall_onsets(test,end_output),wall_onsets(reference,end_ref))]
    finally:
        loopback=await finish_loopback(recorder,path,sustained) if recorder else {'error':error}
    return {'sourceMarkerAudioSec':test,'referenceMarkerAudioSec':reference,'outputClockStart':start_output,
            'outputClockEnd':end_output,'referenceClockStart':start_ref,'referenceClockEnd':end_ref,
            'markerMinusReferenceMs':[round(n,4) for n in delta], 'medianMs':statistics.median(delta),
            'wasapi':loopback}


async def trial(pw, exe, archive, folder, fast=False, component=False, sustained=False):
    ext=folder/'ext'
    with ZipFile(archive) as z:
        z.extractall(ext)
        assert all(z.read(n)==(ext/n).read_bytes() for n in z.namelist())
    with (ext/'qa-onset-monitor.js').open('x',encoding='utf8') as f: f.write(WORKLET)
    ctx=await pw.chromium.launch_persistent_context(str(folder/'profile'),executable_path=exe,headless=False,
        ignore_default_args=['--mute-audio','--disable-extensions'],args=['--window-position=-10000,-10000','--window-size=960,600',
            '--disable-background-networking','--enable-unsafe-extension-debugging',
            '--autoplay-policy=no-user-gesture-required'])
    try:
        cdp=await ctx.browser.new_browser_cdp_session()
        loaded=await cdp.send('Extensions.loadUnpacked',{'path':str(ext)})
        proc=(await cdp.send('SystemInfo.getProcessInfo'))['processInfo']
        pid=next(p['id'] for p in proc if p['type']=='browser')
        sw=next((s for s in ctx.service_workers if loaded['id'] in s.url),None)
        if sw is None:
            sw=await ctx.wait_for_event('serviceworker',predicate=lambda w:loaded['id'] in w.url)
        async def route(r):
            if r.request.url in (SITE,REFERENCE):
                await r.fulfill(content_type='text/html', body='<title>Generated local timing signal</title>')
            else:
                await r.abort()
        await ctx.route('**/*',route)
        control=ctx.pages[0]
        await control.goto(REFERENCE)
        await control.evaluate(INIT)
        await control.evaluate("""()=>{globalThis.bridge=ac.createMediaStreamDestination();
          const zero=ac.createConstantSource(); zero.offset.value=0;zero.connect(bridge);zero.start();}""")
        async with ctx.expect_page() as new_tab:
            await control.evaluate("url=>{window.open(url,'_blank');}",SITE)
        player=await new_tab.value
        await player.wait_for_url(SITE)
        await player.bring_to_front()
        await player.evaluate(INIT)
        await player.evaluate("""async code=>{
          const stream=window.opener.bridge.stream;
          globalThis.bridgeInput=ac.createMediaStreamSource(stream);
          bridgeInput.connect(ac.destination);
          const moduleUrl=URL.createObjectURL(new Blob([code],{type:'text/javascript'}));
          await ac.audioWorklet.addModule(moduleUrl);URL.revokeObjectURL(moduleUrl);
          globalThis.onsets=[];globalThis.observer=new AudioWorkletNode(ac,'onset-monitor',{numberOfOutputs:0});
          bridgeInput.connect(observer);observer.port.onmessage=({data})=>onsets.push(data);
        }""",WORKLET)
        await asyncio.sleep(1.0)
        direct=await phase(player,control,None,folder,pid,sustained)
        tabs=(await cdp.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
        target=next(t['targetId'] for t in tabs if t['url']==SITE)
        await cdp.send('Extensions.triggerAction',{'id':sw.url.split('/')[2],'targetId':target})
        await asyncio.sleep(2.5)
        active=await sw.evaluate("chrome.tabCapture.getCapturedTabs()")
        assert len(active)==1 and active[0]['status']=='active',active
        off=await observe_output(cdp,fast or component)
        status=await off.js(f"chrome.runtime.sendMessage({{dest:'sw',type:'read',tabId:{int(active[0]['tabId'])}}})")
        settings=status['value'].get('settings',{})
        status=status['value']['status']
        if component:
            assert status.get('active') and status.get('ready') and status.get('armed'), status
            selected={k:v for k,v in status['levels'].items() if v!=1}
            assert selected=={'gunshot':.15,'fragment':.15,'explosion':.15},selected
        elif fast:
            assert status.get('active') and status.get('peakReady') and not status.get('peakError'),status
            assert settings['peakEnabled'] and settings['peakCeiling']==.25 and settings['preDelayMs']==0,settings
        else:
            assert status.get('ready') and status.get('armed') and status.get('targetGain')==.15,status
        assert not status.get('error'),status
        captured=await phase(player,control,off,folder,pid,sustained)
        pair_closed=all(len(x['wasapi'].get('testMinusControlMs',[]))==COUNT for x in (direct,captured))
        return {'chromium':ctx.browser.version,'settings':settings,'targetGain':status.get('targetGain'),
            'dspDelaySamples':status['peakLatencySamples' if fast else 'latencySamples'],
            'direct':direct, 'captured':captured,'addedBrowserMs':captured['medianMs']-direct['medianMs'],
            'addedWasapiMs':captured['wasapi']['medianMs']-direct['wasapi']['medianMs'] if pair_closed else None}
    finally:
        await ctx.close()


async def run(args):
    report={'archive':args.archive.name,'sha256':hashlib.sha256(args.archive.read_bytes()).hexdigest(),
            'method':'Three independent headed Chrome profiles, one acquisition at a time. Each 800 Hz and 2200 Hz pair starts on the same sample of one uncaptured AudioContext. The 2200 Hz reference plays directly. The 800 Hz test signal enters a same-origin second tab through the same MediaStream bridge in both phases. Seven 450 ms-spaced pairs per phase. The test tab first plays directly; then real tabCapture runs the packaged 15% processor. A zero-output monitor counts first audible samples at the respective output. Compare phase medians by Chrome output timestamps, and independently by the same isolated Chrome process-tree WASAPI waveform. Subtract the direct phase to remove the common test bridge. No device-wide capture, microphone, physical speaker measurement or user audio.',
            'profiles':[]}
    if args.fast:
        report['method']=report['method'].replace('packaged 15% processor','packaged default fast processor, peak ceiling 0.25 and no user pre-delay')
    if args.component:
        report['method']=report['method'].replace('packaged 15% processor','packaged default component processor, with gunshot, fragment and explosion at 15%')
    if args.sustained:
        report['method']+=' WASAPI onset uses a 10 ms per-tone projection with a 1 ms hop and requires 18 ms sustained above 20% of the corresponding peak. This suppresses leakage from the other frequency at a tone boundary.'
    args.output.parent.mkdir(parents=True,exist_ok=True)
    async with async_playwright() as pw:
        for i in range(3):
            with tempfile.TemporaryDirectory(prefix='hush-layered-timing-',ignore_cleanup_errors=True) as folder:
                record=await trial(pw,args.browser,args.archive,Path(folder),args.fast,args.component,args.sustained)
                if args.keep_markers:
                    args.keep_markers.mkdir(parents=True,exist_ok=True)
                    record['generatedLoopbacks']={}
                    for phase_name in ('direct','captured'):
                        name=f'profile-{i+1}-{phase_name}.wav'
                        destination=args.keep_markers/name
                        if destination.exists():raise FileExistsError(destination)
                        shutil.copyfile(Path(folder)/(phase_name+'.wav'),destination)
                        record['generatedLoopbacks'][name]=hashlib.sha256(destination.read_bytes()).hexdigest()
            report['profiles'].append(record)
            print(f"Profile {i+1}: browser {record['addedBrowserMs']:.3f} ms; process loopback {record['addedWasapiMs']}",flush=True)
            args.output.write_text(json.dumps(report,indent=2)+'\n', encoding='utf8')
    report['medianAddedBrowserMs']=statistics.median(r['addedBrowserMs'] for r in report['profiles'])
    device=[r['addedWasapiMs'] for r in report['profiles'] if r['addedWasapiMs'] is not None]
    report['medianAddedWasapiMs']=statistics.median(device) if len(device)==3 else None
    if args.require_wasapi:
        report['completeWasapiProfiles']=len(device)
        report['gates']={'pairedThreeProfiles':len(device)==3,
                         'medianAtMost100Ms':len(device)==3 and report['medianAddedWasapiMs']<=100}
    args.output.write_text(json.dumps(report,indent=2)+'\n', encoding='utf8')
    if args.require_wasapi and not all(report['gates'].values()):
        raise RuntimeError('WASAPI release measurement failed: '+repr(report['gates']))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--browser',required=True)
    p.add_argument('--archive',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--require-wasapi',action='store_true',help='Require all three process loopbacks and a median added delay <=100 ms.')
    p.add_argument('--sustained',action='store_true',help='Use the calibrated sustained two-tone observer in both phases.')
    p.add_argument('--keep-markers',type=Path,help='Keep these generated process-only marker WAVs for independent reanalysis.')
    variants=p.add_mutually_exclusive_group()
    variants.add_argument('--fast',action='store_true',help='Observe the single stereo terminal of fast-preview.')
    variants.add_argument('--component',action='store_true',help='Verify the component-only default gain selections.')
    asyncio.run(run(p.parse_args()))
