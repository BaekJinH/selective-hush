"""Measure a fixed, dev-only sample through actual tab capture and the production gain node."""
import argparse
import asyncio
import csv
import hashlib
import json
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import async_playwright
from sites import Attached

SITE = "http://127.0.0.1/hush-dev-audio"
IDS = ['scream','gunshot','explosion','chewing','dog_bark','siren','baby_cry','glass_break']
MONITOR = """function(kind) {
  const node=this.find(n=>n.context.state==="running");
  if(!node)throw Error("No matching live production node: "+kind);
  globalThis.probes??={};
  probes[kind]={node,rows:[]};
  return true;
}"""
START_METERS = """(async()=>{
 const ctx=probes.dry.node.context;
 await ctx.suspend();
 for(const probe of Object.values(probes)){
  const {node,rows}=probe;
  const meter=new AudioWorkletNode(ctx,'tap',{numberOfOutputs:0,channelCount:1,channelCountMode:'explicit'});
  node.connect(meter);
  probe.meter=meter;
  meter.port.onmessage=({data:{samples,tMs}})=>{
    let square=0,first=-1;
    for(let i=0;i<samples.length;i++){square+=samples[i]*samples[i];if(first<0 && Math.abs(samples[i])>.005)first=i;}
    rows.push([tMs,Math.sqrt(square/samples.length),first,node.context.sampleRate]);
  };
 }
 await ctx.resume();
 return true;
})()"""


async def meter(client, kind, prototype):
    obj=await client.send('Runtime.evaluate',{'expression':prototype+'.prototype'})
    matches=await client.send('Runtime.queryObjects',{'prototypeObjectId':obj['result']['objectId']})
    result=await client.send('Runtime.callFunctionOn',{'objectId':matches['objects']['objectId'],
        'functionDeclaration':MONITOR,'arguments':[{'value':kind}]})
    if 'exceptionDetails' in result:
        raise RuntimeError(result['exceptionDetails'])


def negative_examples(clips):
    diagnosis = json.loads(Path("eval/r4/dev-diagnosis.json").read_text(encoding="utf8"))
    selected = {}
    for row in diagnosis["negative"]:
        for event in row["on"]["events"]:
            mode = "guard" if event["reason"] == "transient" else "classifier"
            selected.setdefault(mode, row["file"])
    labels = {row["file"]:row for row in clips if row["class"] == "negative"}
    return [labels[name] for name in dict.fromkeys(selected.values())], selected


def negative_audio(samples, onset, changes):
    # Dry silence carries no wet/dry gain observation. Preserve this distinction.
    runs = []
    previous = None
    for t, ratio in samples:
        if ratio < .95:
            if previous is None or t - previous > 10.1:
                runs.append({"fromMs":round(t-onset,1), "observableMs":0, "minGain":1})
            runs[-1]["observableMs"] += 10
            runs[-1]["minGain"] = min(runs[-1]["minGain"], ratio)
            previous = t
        else:
            previous = None
    return {"observedBlocks":len(samples), "wetDryReducedRuns":runs, "productionTransitions":changes}


async def run(executable, extension, label, corpus, negatives=False):
    locations = {"dev":("fixtures/dev","eval/evidence/v3"), "r4-dev":("fixtures/r4-dev","eval/evidence/v4"),
                 "r5-positive-dev":("fixtures/r5-dev/positives","eval/evidence/v5-preview")}
    dev, evidence = map(Path, locations[corpus])
    if label == "r5-preview-c":
        evidence = Path("eval/evidence/v5-preview-c")
    with (dev/'labels.csv').open(encoding='utf-8-sig',newline='') as src:
        clips=list(csv.DictReader(src))
    cases=[r for k in ('gunshot','explosion') for r in [x for x in clips if x['class']==k][:2]]
    assert len(cases)==4
    selected = None
    if negatives:
        assert corpus == "r4-dev"
        cases, selected = negative_examples(clips)
    allowed={'/'+r['file']:dev/r['file'] for r in cases}
    async def route(req):
        url=urlsplit(req.request.url)
        if url.path=='/hush-dev-audio':
            return await req.fulfill(body='<title>Hush development audio</title>',content_type='text/html')
        if url.path in allowed:
            return await req.fulfill(path=allowed[url.path],content_type='audio/wav')
        await req.abort()
    result={'split':corpus,'revision':label,'zipSha256':hashlib.sha256((extension.parent/'selective-hush.zip').read_bytes()).hexdigest(),
            'method':'First two dev manifest entries each for gunshot and explosion. Single selected class, frozen Med, 15% target, guard ON, zero pre-delay. Marker anchors the source timeline at the dry production input. A second production tap samples the gain output; endpoint is first full matched 10 ms block at wet/dry RMS <=0.20 with nonzero dry signal. Marker crossing uncertainty <1 ms, block resolution 10 ms. Clean Chromium profile, local page and WAV bytes only.','rows':[]}
    if negatives:
        result.update(selection=selected,method="First full new-dev negative with a guard-initiated episode and first with a classifier-initiated episode in pinned r3 replay, in manifest order. Replay on a fresh real tab capture with all eight rules enabled. Wet/dry RMS uses complete matched non-silent 10 ms blocks. Silent intervals are unobserved. Status transitions are collected from the actual extension.")
    with tempfile.TemporaryDirectory(prefix='hush-dev-probe-') as profile:
      async with async_playwright() as pw:
        ctx=await pw.chromium.launch_persistent_context(profile,executable_path=executable,headless=True,
          ignore_default_args=['--mute-audio'],args=['--enable-unsafe-extension-debugging','--autoplay-policy=no-user-gesture-required',
          '--disable-renderer-backgrounding','--disable-background-timer-throttling','--disable-background-networking',
          '--load-extension='+str(extension),'--disable-extensions-except='+str(extension)])
        try:
            cdp=await ctx.browser.new_browser_cdp_session()
            sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
            await ctx.route('http://127.0.0.1/**',route)
            page=ctx.pages[0]
            await page.goto(SITE)
            await page.evaluate("async()=>{globalThis.sound=new AudioContext();await sound.resume()}")
            tabs=(await cdp.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
            tab=next(t for t in tabs if t['url']==SITE)
            await cdp.send('Extensions.triggerAction',{'id':sw.url.split('/')[2],'targetId':tab['targetId']})
            await asyncio.sleep(3)
            tab_id=await sw.evaluate('async()=>(await chrome.tabCapture.getCapturedTabs()).find(t=>t.status==="active").tabId')
            ts=(await cdp.send('Target.getTargets'))['targetInfos']
            off=Attached(cdp)
            await off.attach(next(t['targetId'] for t in ts if t['url'].endswith('/offscreen.html')))
            for t in ts:
                if t['url'].endswith('/popup.html'):
                    await cdp.send('Target.closeTarget',{'targetId':t['targetId']})
            await meter(off,'dry','MediaStreamAudioSourceNode')
            await meter(off,'wet','GainNode')
            await off.js(START_METERS)
            result['chromium']=ctx.browser.version
            if negatives:
                await sw.evaluate('''() => {
                  globalThis.qaChanges=[];
                  chrome.runtime.onMessage.addListener(m=>{
                    if(m.dest==="sw" && m.type==="changed"){
                      const s=m.status, event=s.currentEvent;
                      qaChanges.push({wallMs:Date.now(), reason:s.reason, eventId:event?.id ?? null});
                    }
                  });
                }''')
            for clip in cases:
                rules={id:{'enabled':negatives or id==clip['class'],'action':'reduce','level':.15,'sensitivity':'med'} for id in IDS}
                request={'dest':'sw','type':'settings','tabId':tab_id,'settings':{
                    'rules':rules,'preset':'custom','preDelayMs':0,'overlay':False,'guard':True}}
                saved=await off.js('chrome.runtime.sendMessage('+json.dumps(request)+')')
                assert saved['ok'],saved
                await asyncio.sleep(2)
                await off.js("Object.values(probes).forEach(p=>p.rows.length=0)")
                if negatives:
                    await sw.evaluate('() => { qaChanges.length=0 }')
                duration=await page.evaluate("""async file=>{const b=await sound.decodeAudioData(await (await fetch('/'+file)).arrayBuffer());
                  const at=sound.currentTime+.18; const marker=sound.createOscillator(),amp=sound.createGain();
                  marker.frequency.value=330;amp.gain.value=.025;marker.connect(amp).connect(sound.destination);
                  marker.start(at);marker.stop(at+.08);const source=sound.createBufferSource();source.buffer=b;
                  source.connect(sound.destination);source.start(at+1.8);return b.duration;}""",clip['file'])
                await asyncio.sleep(duration+2.4)
                series=await off.js("({dry:probes.dry.rows,wet:probes.wet.rows})")
                dry=series['dry']; wet={round(t,3):r for t,r,_,_ in series['wet']}
                marker=next(t+1000*i/sr for t,_,i,sr in dry if i>=0)
                onset=marker+1800+float(clip['onsetMs']); end=marker+1800+float(clip['offsetMs'])
                samples=[(t,wet[round(t,3)]/r) for t,r,_,_ in dry if r>.0001 and round(t,3) in wet and onset<=t+10<=end]
                leak=next((round(t+10-onset,1) for t,g in samples if g<=.20),None)
                marker_ratios=[wet[round(t,3)]/r for t,r,_,_ in dry if marker+20<=t<=marker+60 and r>.005 and round(t,3) in wet]
                if not marker_ratios or not all(.90<r<1.1 for r in marker_ratios):
                    raise RuntimeError(f"Bad marker at {marker}: gains={marker_ratios}, dry={dry[:2]}, wet={series['wet'][:2]}")
                if negatives:
                    changes = await sw.evaluate('() => qaChanges')
                    result['rows'].append(dict(file=clip['file'],markerGain=marker_ratios,**negative_audio(samples,onset,changes)))
                    continue
                result['rows'].append(dict(file=clip['file'],label=clip['class'],leakMs=leak,markerGain=marker_ratios,
                    observedBlocks=len(samples),dryMarkerMs=round(marker,2)))
        finally: await ctx.close()
    evidence.mkdir(parents=True,exist_ok=True)
    prefix = 'dev-neg-browser-' if negatives else 'dev-browser-'
    (evidence/(prefix+label+'.json')).write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result['rows']))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--browser',required=True);p.add_argument('--extension',type=Path,required=True)
    p.add_argument('--revision',choices=['r2','r3','r4','r5-preview-b','r5-preview-c'],required=True)
    p.add_argument('--corpus',choices=['dev','r4-dev','r5-positive-dev'],default='dev')
    p.add_argument('--negative-examples',action='store_true',help='Sample complete new-dev negatives using the saved incumbent diagnosis')
    args=p.parse_args();asyncio.run(run(args.browser,args.extension.resolve(),args.revision,args.corpus,args.negative_examples))
