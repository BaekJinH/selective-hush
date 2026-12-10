"""Local paired output capture from frozen multi-target and fast MV3 release archives."""
import argparse
import asyncio
import json
import tempfile
from pathlib import Path
from zipfile import ZipFile

from playwright.async_api import async_playwright

from component_inputs import MANIFEST, OUT, WORK
from fast_chrome import TERMINAL
from layered_chrome import attach_probes, record_case
from layered_stems import digest, json_write
from selective_playback import PROBE
from context_chrome import registration

URL='http://127.0.0.1/component-scenes'
MANIFEST_SHA='b0399254ac13c4fd90053dcaea9ef57cc21914b2eaf475826491bbbcf4a8dfe1'
LEVELS={
    'legacy':None,
    'reduce':{'gunshot':.15,'explosion':.15,'fragment':.15},
    'mute':{'gunshot':0,'explosion':0,'fragment':0},
    'gun-only':{'gunshot':0}, 'unselected':{}, 'dog-mute':{'dog_bark':0},
}


async def run(args, *, manifest=MANIFEST, manifest_sha=MANIFEST_SHA, working_dir=WORK,
              evidence_dir=OUT, archive_label=None, modes=None, setup_profile=None):
    assert digest(manifest)==manifest_sha and digest(args.archive)==args.sha256
    cases=json.loads(manifest.read_bytes())['cases']
    for row in cases: assert digest(working_dir/(row['name']+'.wav'))==row['inputSha256']
    label=archive_label or ('legacy' if args.legacy else 'component')
    out=working_dir/'capture'/label
    out.mkdir(parents=True,exist_ok=True)
    path=evidence_dir/(label+'-captures.json')
    if path.exists():
        receipt=json.loads(path.read_bytes())
        assert receipt['sha256']==args.sha256 and receipt['inputManifestSha256']==manifest_sha
        if not args.resume:raise ValueError('Existing capture; resume only after an interrupted run')
        for r in receipt['captures']:
            for attempt in r['takes']: assert digest(out/attempt['file'])==attempt['sha256']
    else:
        receipt={'archive':args.archive.name,'sha256':args.sha256,'inputManifestSha256':manifest_sha,'captures':[]}
    finished={(r['mode'],r['scene']) for r in receipt['captures']}
    async def serve(route):
        if route.request.url==URL:
            return await route.fulfill(body='<title>Component test playback</title>',content_type='text/html')
        for row in cases:
            if route.request.url==URL+'/'+row['name']:
                return await route.fulfill(path=working_dir/(row['name']+'.wav'),content_type='audio/wav')
        return await route.abort()
    with tempfile.TemporaryDirectory(prefix='hush-components-',ignore_cleanup_errors=True) as tmp:
        ext=Path(tmp)/'ext'
        with ZipFile(args.archive) as z:
            z.extractall(ext)
            assert all(z.read(k)==(ext/k).read_bytes() for k in z.namelist())
        with (ext/'qa-paired-observer.js').open('x',encoding='utf8') as f:f.write(PROBE)
        async with async_playwright() as pw:
            ctx=await pw.chromium.launch_persistent_context(str(Path(tmp)/'profile'),executable_path=args.browser,headless=True,
                ignore_default_args=['--disable-extensions','--mute-audio'],args=['--enable-unsafe-extension-debugging',
                '--autoplay-policy=no-user-gesture-required','--disable-background-networking','--disable-renderer-backgrounding',
                '--disable-background-timer-throttling'])
            errors=[]
            ctx.on('weberror',lambda e:errors.append(str(e.error)))
            try:
                await ctx.route('http://127.0.0.1/**',serve)
                cdp=await ctx.browser.new_browser_cdp_session()
                await cdp.send('Extensions.loadUnpacked',{'path':str(ext)})
                sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
                p=ctx.pages[0]
                await p.goto(URL)
                await p.evaluate("""async names=>{
                    globalThis.playCtx=new AudioContext({sampleRate:48000});await playCtx.resume();globalThis.tracks={};
                    for(const n of names)tracks[n]=await playCtx.decodeAudioData(await(await fetch(location.href+'/'+n)).arrayBuffer());
                }""",[r['name'] for r in cases])
                await ctx.set_offline(True)
                off,tid=await attach_probes(cdp,sw,URL,TERMINAL)
                async def state():
                    msg=await off.js(f"chrome.runtime.sendMessage({{dest:'sw',type:'read',tabId:{tid}}})")
                    assert msg['ok'],msg
                    return msg['value']
                first=await state()
                if setup_profile:
                    receipt['profileSetup']=await setup_profile(ctx,sw,p)
                receipt.update(browser=ctx.browser.version,initialState=first,offlineDuringCapture=True)
                if receipt.get('profileSetup',{}).get('supported') is False:
                    receipt['pageErrors']=errors
                    json_write(path,receipt)
                    return
                for mode,levels in LEVELS.items():
                    if modes is not None and mode not in modes:continue
                    if (mode=='legacy')!=args.legacy:continue
                    if mode=='legacy':
                        assert first['settings']['peakEnabled'] and first['settings']['peakCeiling']==.25 and not first['settings']['preDelayMs']
                    else:
                        await sw.evaluate('x=>chrome.storage.local.set({componentLevels:x})',levels)
                        for _ in range(50):
                            status=(await state())['status']
                            normalized={k:v for k,v in status.get('levels',{}).items() if v!=1}
                            if status.get('ready') and normalized==levels:break
                            await asyncio.sleep(.1)
                        assert status.get('ready') and normalized==levels,(mode,status)
                    for row in cases:
                        if mode not in row['modes'] or (mode,row['name']) in finished:continue
                        status=(await state())['status']
                        assert status.get('active') and not status.get('error') and not status.get('peakError'),status
                        delay=status['peakLatencySamples' if args.legacy else 'latencySamples']
                        takes=[]
                        for attempt in range(2):
                            filename=f"{mode}-{row['name']}-{attempt+1}.npz"
                            dest=out/filename
                            corr,_,_,_=await record_case(p,off,row,delay,dest,working_dir,include_clock=not args.legacy)
                            align=registration(working_dir/(row['name']+'.wav'),dest)
                            takes.append({'file':filename,'sha256':digest(dest),'dryInitialCorr':corr,'registration':align})
                            if align['correlation']>=.98:break
                        receipt['captures'].append({'mode':mode,'scene':row['name'],'delaySamples':delay,'takes':takes})
                        receipt['pageErrors']=errors
                        json_write(path,receipt)
                        print(label,mode,row['name'],len(takes),align['correlation'],flush=True)
            finally:
                await ctx.close()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--browser',required=True)
    parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--sha256',required=True)
    parser.add_argument('--legacy',action='store_true')
    parser.add_argument('--resume',action='store_true')
    asyncio.run(run(parser.parse_args()))
