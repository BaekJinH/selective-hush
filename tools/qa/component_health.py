"""Verify installed component controls, real reference import, dry fallback and local operation in Chrome."""
import argparse
import asyncio
import base64
from hashlib import sha256
from http.server import ThreadingHTTPServer
import io
import json
from pathlib import Path
import tempfile
from time import monotonic
from threading import Thread
import traceback
import wave
from zipfile import ZipFile

import numpy as np
from PIL import Image
from playwright.async_api import async_playwright

from fast_health import Monitor
from fast_network_control import calibrate, Endpoint
from selective_controls import wait_for

ROOT = Path(__file__).resolve().parents[2]
URL = 'http://127.0.0.1/component-health'
START = """async () => {
  const context = new AudioContext(); await context.resume();
  for (const frequency of [1500,2800]) {
    const o=context.createOscillator(),g=context.createGain();
    o.frequency.value=frequency;g.gain.value=.09;o.connect(g).connect(context.destination);o.start();
  }
}"""
HOOK = """(() => {
  globalThis.qa = {graphs:[], faultNext:false};
  const create=AudioContext.prototype.createMediaStreamSource, connect=AudioNode.prototype.connect;
  const worklet=globalThis.AudioWorkletNode, load=Worklet.prototype.addModule;
  AudioContext.prototype.createMediaStreamSource=function(...args){
    const src=create.apply(this,args), row={src,ctx:this};qa.graphs.push(row);return src;
  };
  AudioNode.prototype.connect=function(dest,...args){
    const result=connect.call(this,dest,...args);
    if(this instanceof GainNode && dest===this.context.destination){
      const row=qa.graphs.find(r=>r.ctx===this.context);if(row)row.terminal=this;
    }
    return result;
  };
  Worklet.prototype.addModule=async function(url,...options){
    if(qa.faultNext && String(url).endsWith('components.js')){
      qa.faultNext=false;await load.call(this,'qa-component-fault.js');
    }
    return load.call(this,url,...options);
  };
  globalThis.AudioWorkletNode=class extends worklet {
    constructor(ctx,name,options){
      super(ctx,name,options);
      if(name==='hush-components')qa.graphs.find(r=>r.ctx===ctx).processor=this;
    }
  };
  qa.observe=async(idx,delay)=>{
    const r=qa.graphs[idx],n=8192;
    const make=src=>{const a=r.ctx.createAnalyser();a.fftSize=n;src.connect(a);return a;};
    r.pre=make(r.src);r.post=make(r.terminal);
    await r.ctx.audioWorklet.addModule('qa-component-pair.js');
    const pair=new AudioWorkletNode(r.ctx,'qa-component-pair',{numberOfInputs:2,numberOfOutputs:0,
      channelCount:1,channelCountMode:'explicit',processorOptions:{delay}});
    pair.port.onmessage=({data})=>{
      if(data.faultWindow)r.faultWindow=data.faultWindow;
      else r.pair=data;
    };
    r.src.connect(pair,0,0);r.terminal.connect(pair,0,1);
  };
  qa.read=(idx,delay)=>{
    const r=qa.graphs[idx],n=r.pre.fftSize,rate=r.ctx.sampleRate;
    const dry=new Float32Array(n),wet=new Float32Array(n);
    r.pre.getFloatTimeDomainData(dry);r.post.getFloatTimeDomainData(wet);
    function magnitude(v,f){
      let c=0,s=0,weight=0;
      for(let i=0;i<n;i++){
        const w=.5-.5*Math.cos(2*Math.PI*i/(n-1)),p=2*Math.PI*i*f/rate;
        c+=v[i]*Math.cos(p)*w;s+=v[i]*Math.sin(p)*w;weight+=w;
      }
      return 2*Math.hypot(s,c)/weight;
    }
    const peaks=[1500,2800].map(f=>{const input=magnitude(dry,f),output=magnitude(wet,f);
      return {hz:f,input,output,dB:20*Math.log10(Math.max(output,1e-12)/input)};});
    let maxError=0,power=0,original=0;
    for(let i=delay;i<n;i++){const d=wet[i]-dry[i-delay];maxError=Math.max(maxError,Math.abs(d));power+=d*d;original+=dry[i-delay]**2;}
    if(!r.pair)throw Error('simultaneous observer not ready');
    return {rate,delay,peaks,maxError:r.pair.maxError,relativeError:r.pair.relativeError,
      pairedFrames:r.pair.frames,sequentialAnalyserRelativeError:Math.sqrt(power/Math.max(1e-20,original))};
  };
})()"""

PAIR = """class Paired extends AudioWorkletProcessor{
  constructor(o){super();this.ring=new Float32Array(o.processorOptions.delay);this.pos=0;this.reset();}
  reset(){this.max=0;this.dryEnergy=0;this.diffEnergy=0;this.frames=0;}
  process(inputs){
    const dry=inputs[0]?.[0],wet=inputs[1]?.[0];if(!dry)return true;
    const faultFrame=globalThis.qaComponentFaultFrame;
    if(faultFrame!==undefined && !this.fault){
      this.fault={faultFrame,firstObservedFrame:currentFrame,frames:0,activeDryFrames:0,quietOutputFrames:0,
        maxError:0,dryEnergy:0,errorEnergy:0,longestQuietRun:0};
      this.quietRun=0;
    }
    let inPower=0,outPower=0,errorPower=0,peak=0;
    for(let i=0;i<dry.length;i++){
      const v=this.ring[this.pos];this.ring[this.pos]=dry[i];
      this.pos=(this.pos+1)%this.ring.length;
      const out=wet?.[i]??0,error=v-out;this.max=Math.max(this.max,Math.abs(error));
      this.diffEnergy+=error*error;this.dryEnergy+=v*v;
      inPower+=v*v;outPower+=out*out;errorPower+=error*error;peak=Math.max(peak,Math.abs(error));
    }
    if(this.fault && !this.done){
      const f=this.fault;f.maxError=Math.max(f.maxError,peak);f.dryEnergy+=inPower;f.errorEnergy+=errorPower;
      f.frames+=dry.length;
      if(inPower>dry.length*.01**2)f.activeDryFrames+=dry.length;
      if(inPower>dry.length*.01**2 && outPower<dry.length*1e-5**2){
        f.quietOutputFrames+=dry.length;this.quietRun+=dry.length;
      }else this.quietRun=0;
      f.longestQuietRun=Math.max(f.longestQuietRun,this.quietRun);
      if(f.frames>=sampleRate*.32){
        f.sampleRate=sampleRate;f.relativeError=Math.sqrt(f.errorEnergy/Math.max(1e-20,f.dryEnergy));
        this.port.postMessage({faultWindow:f});this.done=true;
      }
    }
    this.frames+=dry.length;
    if(this.frames>=4096){
      this.port.postMessage({frames:this.frames,maxError:this.max,relativeError:Math.sqrt(this.diffEnergy/Math.max(1e-20,this.dryEnergy))});
      this.reset();
    }
    return true;
  }
};registerProcessor('qa-component-pair',Paired);"""

# This module is loaded only into the second capture's isolated AudioContext.
# All product code runs as archived. A single commanded throw simulates a processor failure.
FAULT = """const native=registerProcessor.bind(globalThis);
globalThis.registerProcessor=(name,Processor)=>{
  if(name!=='hush-components')return native(name,Processor);
  native(name,class extends Processor{
    constructor(...args){super(...args);this.port.addEventListener('message',e=>{
      if(e.data?.qaFailure)this.qaThrowNext=true;
    });this.port.start();}
    process(...args){
      if(this.qaThrowNext){globalThis.qaComponentFaultFrame=currentFrame;throw Error('qaIntentionalComponentFailure');}
      return super.process(...args);
    }
  });
};"""


async def popup_image(panel, output):
    width,height,viewport=await panel.js('[document.body.offsetWidth,document.documentElement.scrollHeight,innerHeight]')
    image=Image.new('RGB',(width,height))
    for y in range(0,height,viewport):
        pos=await panel.js(f'scrollTo(0,{y});scrollY')
        await asyncio.sleep(.10)
        data=await panel.send('Page.captureScreenshot',{'format':'png'})
        frame=Image.open(io.BytesIO(base64.b64decode(data['data'])))
        image.paste(frame.crop((0,0,width,min(viewport,height-pos))),(0,pos))
    image.save(output)
    await panel.js('scrollTo(0,0)')

async def interrupt_processor(off,status,tab_id,graph_index,delay):
    await off.js(f'qa.observe({graph_index},{delay})')
    await wait_for(lambda:off.js(f'qa.graphs[{graph_index}].pair?.relativeError ?? null'),
                   lambda x:x is not None and x<.0001,'simultaneous observer warmup')
    await off.js(f"""(()=>{{
      qa.graphs[{graph_index}].processor.port.postMessage({{qaFailure:true}});
      const end=performance.now()+180;
      while(performance.now()<end){{}}  // Occupy this generated test document's main thread.
      return true;
    }})()""")
    fault=await wait_for(lambda:status(tab_id),lambda s:s.get('error')=='componentProcessorError','native processorerror')
    window=await wait_for(lambda:off.js(f'qa.graphs[{graph_index}].faultWindow ?? null'),bool,'worklet failure window')
    await asyncio.sleep(.4)
    return {'error':fault['error'],'dryOutput':await off.js(f'qa.read({graph_index},{delay})'),
            'handlerStallMs':180,'faultWindow':window}


async def exercise(ctx, ext, temp, report, requests, errors, output, worker_controls=None):
    root=await ctx.browser.new_browser_cdp_session()
    id_=(await root.send('Extensions.loadUnpacked',{'path':str(ext)}))['id']
    report['id']=id_
    sw=ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event('serviceworker')
    start=monotonic()
    panel_ids=set()
    report['panelLifecycle']=[]
    def created(event):
        info=event['targetInfo']
        if info['url'].endswith('/popup.html'):
            panel_ids.add(info['targetId'])
            report['panelLifecycle'].append(dict(ms=round((monotonic()-start)*1000),kind='seen',target=info['targetId']))
    def destroyed(event):
        if event['targetId'] in panel_ids:
            report['panelLifecycle'].append(dict(ms=round((monotonic()-start)*1000),kind='closed',target=event['targetId']))
    root.on('Target.targetInfoChanged',created)
    root.on('Target.targetDestroyed',destroyed)
    await root.send('Target.setDiscoverTargets',{'discover':True})
    async def target(suffix):
        rows=(await root.send('Target.getTargets'))['targetInfos']
        return next((r['targetId'] for r in rows if r['url'].startswith('chrome-extension://'+id_+'/')
                     and r['url'].split('#')[0].endswith(suffix)),None)
    async def watch(suffix):
        monitor=Monitor(root,requests,errors)
        await monitor.attach(await wait_for(lambda:target(suffix),bool,suffix))
        await monitor.send('Network.enable',{});await monitor.send('Runtime.enable',{})
        return monitor
    await watch('/sw.js')
    await sw.evaluate("() => chrome.offscreen.createDocument({url:'offscreen.html',reasons:['USER_MEDIA'],justification:'QA terminal measurement'})")
    off=await watch('/offscreen.html')
    await off.js(HOOK)
    if worker_controls:
        await off.js("""(()=>{
          const OriginalWorker=globalThis.Worker;qa.workerUrls=[];
          globalThis.Worker=class extends OriginalWorker {
            constructor(url,opts){super(url,opts);qa.workerUrls.push(new URL(url,location.href).href);}
          };
        })()""")
    await ctx.route(URL+'*',lambda r:r.fulfill(content_type='text/html',body='<title>Component health</title>'))
    async def toolbar(page):
        await page.bring_to_front()
        tabs=(await root.send('Target.getTargets',{'filter':[{'type':'tab'},{'exclude':True}]}))['targetInfos']
        tab=next(t for t in tabs if t['url']==page.url)
        await root.send('Target.activateTarget',{'targetId':tab['targetId']})
        await root.send('Extensions.triggerAction',{'id':id_,'targetId':tab['targetId']})
    async def popup(page):
        for attempt in range(3):
            try:
                if not await target('/popup.html'):await toolbar(page)
                p=await watch('/popup.html')
                await wait_for(lambda:p.js("document.querySelectorAll('.component-row').length"),lambda n:n==9,'nine classes',2)
                return p
            except Exception as error:
                if attempt==2:raise
                report.setdefault('observerPanelReopens',[]).append(str(error))
                await asyncio.sleep(.4)
    async def picture(page, filename):
        # Native Chrome toolbar panels can dismiss themselves on a focus change.
        # Reacquire the actual toolbar panel for a snapshot if it disappeared.
        for attempt in range(3):
            panel=await popup(page)
            try:
                await popup_image(panel,output/filename)
                return
            except Exception as error:
                # Capturing a transient panel can time out if focus closes it. The
                # user actions and audio checks remain valid and run independently.
                report.setdefault('observerPanelReopens',[]).append(repr(error))
        report.setdefault('missingScreenshots',[]).append(filename)
    captured=lambda:sw.evaluate("async()=>(await chrome.tabCapture.getCapturedTabs()).filter(t=>t.status==='active').map(t=>t.tabId)")
    async def status(id):
        return await sw.evaluate("async id=>(await chrome.runtime.sendMessage({dest:'audio',type:'status',tabId:id})).value",id)
    async def choose(panel,selector,value):
        await panel.js(f"(()=>{{const e=document.querySelector({json.dumps(selector)});e.value={json.dumps(value)};e.dispatchEvent(new Event('change'));}})()")
    page=ctx.pages[0];await page.goto(URL);await page.evaluate(START)
    if report['mode']=='fault-only':
        await sw.evaluate("chrome.storage.local.set({componentLevels:{}})")
        await off.js('qa.faultNext=true')
        await toolbar(page)
        tab=(await wait_for(captured,lambda ids:len(ids)==1,'capture'))[0]
        initial=await wait_for(lambda:status(tab),lambda s:s['ready'],'processor ready')
        assert all(v==1 for v in initial['levels'].values())
        report['fault']=await interrupt_processor(off,status,tab,0,initial['latencySamples'])
        return
    await toolbar(page)
    first=(await wait_for(captured,lambda a:len(a)==1,'capture'))[0]
    initial=await wait_for(lambda:status(first),lambda s:s['ready'],'ready')
    delay=initial['latencySamples']
    await off.js(f'qa.observe(0,{delay})')
    p=await popup(page)
    assert await p.js('document.documentElement.lang')=='ko'
    report['controls']={'initial':initial['levels'],'shown':await p.js("document.querySelectorAll('.component-row').length")}
    await choose(p,'#level-gunshot','0')
    await choose(p,'#level-explosion','0.5')
    levels=(await wait_for(lambda:status(first),lambda s:s['levels']['gunshot']==0 and s['levels']['explosion']==.5,'two independent gains'))['levels']
    report['controls']['simultaneousLevels']=levels
    await root.send('Target.closeTarget',{'targetId':await target('/popup.html')})
    p=await popup(page)
    selected=await p.js("[document.querySelector('#level-gunshot').value,document.querySelector('#level-explosion').value]")
    assert selected==['0','0.5'],selected
    report['controls']['reopened']=selected
    await picture(page,'popup-multiple-ko.png')
    p=await popup(page)
    await p.js("document.querySelectorAll('.component-row input:checked').forEach(e=>e.click())")
    await wait_for(lambda:status(first),lambda s:all(n==1 for n in s['levels'].values()),'all native components disabled')
    await asyncio.sleep(.7)
    measure=lambda idx=0:off.js(f'qa.read({idx},{delay})')
    report['unselected']=await measure()
    assert report['unselected']['relativeError']<.0001,report['unselected']
    p=await popup(page)
    await p.js("setTimeout(()=>document.querySelector('#ref-open').click(),40);true")
    editor=await wait_for(lambda:asyncio.sleep(0,result=next((q for q in ctx.pages if 'reference-editor.html' in q.url),None)),bool,'local editor')
    await watch('/reference-editor.html')
    # Reload with Network enabled so packaged editor resources are positive observations.
    await editor.reload()
    tone=temp/'1500hz.wav'
    signal=np.sin(2*np.pi*1500*np.arange(9600)/48000)*.09
    with wave.open(str(tone),'wb') as wav:
        wav.setparams((1,2,48000,0,'NONE','not compressed'));wav.writeframes((32767*signal).astype('<i2').tobytes())
    await editor.locator('#ref-file').set_input_files(str(tone));await editor.locator('#ref-name').fill('1500 Hz')
    await editor.locator('#ref-submit').click()
    registered=await wait_for(lambda:sw.evaluate("async()=>(await chrome.storage.local.get('componentReferences')).componentReferences?.map(({id,name,enabled,level,spectra})=>({id,name,enabled,level,frames:spectra.length}))"),lambda rows:len(rows)==1,'save local reference')
    await asyncio.sleep(.6)
    await editor.close();await page.bring_to_front();await asyncio.sleep(.3)
    report['editorReturnedTo']=await sw.evaluate("""async()=>{
      const active=(await chrome.tabs.query({active:true,lastFocusedWindow:true}))[0];
      return {url:active?.url, tab:active?.id, captured:(await chrome.tabCapture.getCapturedTabs()).map(t=>[t.tabId,t.status]),
        popup:active&&await chrome.action.getPopup({tabId:active.id})};
    }""")
    assert report['editorReturnedTo']['tab']==first and report['editorReturnedTo']['captured']==[[first,'active']]
    p=await popup(page)
    await wait_for(lambda:p.js("document.querySelector('.reference-row select')?.value"),lambda x:x=='0.15','persisted reference')
    await choose(p,'.reference-row select','0');await asyncio.sleep(.7)
    reference=await measure()
    report['reference']={'registered':registered,'mute':reference}
    await picture(page,'popup-ko.png')
    for command,held,key in [('keyDown',True,'held'),('keyUp',False,'released')]:
        p=await popup(page)
        await p.js("document.querySelector('#compare').focus()")
        await p.send('Input.dispatchKeyEvent',{'type':command,'key':' ','code':'Space','windowsVirtualKeyCode':32})
        await wait_for(lambda:status(first),lambda s:s['bypassed']==held,'A/B '+key)
        await asyncio.sleep(.5)
        report['reference'][key]=await measure()
    p=await popup(page)
    await p.js("document.querySelector('.reference-row button').click()")
    await wait_for(lambda:sw.evaluate("async()=>(await chrome.storage.local.get('componentReferences')).componentReferences?.length"),lambda n:n==0,'remove reference')
    await asyncio.sleep(.6)
    report['reference']['removed']=await measure()
    report['reference']['selectiveGate']=all(m['peaks'][0]['dB']<=-12 and abs(m['peaks'][1]['dB'])<=1
            for m in (reference,report['reference']['released']))
    assert report['reference']['held']['relativeError']<.0001 and report['reference']['removed']['relativeError']<.0001
    if worker_controls:
        synthetic_refs=json.loads(worker_controls.read_bytes())[:5]
        assert len(synthetic_refs)==5 and all(ref['enabled'] and ref['exact'] for ref in synthetic_refs)
        await sw.evaluate('refs=>chrome.storage.local.set({componentReferences:refs})',synthetic_refs)
        state=await wait_for(lambda:status(first),lambda s:(s.get('exactWorker') or {}).get('submittedBlocks',0)>16,
                             'active local exact worker')
        assert not state.get('exactWorkerError') and not state['exactWorker']['errors']
        worker_urls=await off.js('qa.workerUrls.slice()')
        assert worker_urls == ['chrome-extension://'+id_+'/exact-worker.js'],worker_urls
        report['exactWorker']={'constructorURLs':worker_urls,
                              'counters':state['exactWorker']}
        await sw.evaluate('chrome.storage.local.set({componentReferences:[]})')
        await wait_for(lambda:status(first),lambda s:s.get('exactWorker') is None,'remove worker references')
    # Verify isolation and actual Chrome processorerror plus delay-aligned fallback using a second tab.
    existing=await target('/popup.html')
    if existing:await root.send('Target.closeTarget',{'targetId':existing})
    await off.js('qa.faultNext=true')
    other=await ctx.new_page();await other.goto(URL+'-two');await other.evaluate(START);await toolbar(other)
    ids=await wait_for(captured,lambda a:len(a)==2,'two captures');second=next(i for i in ids if i!=first)
    await wait_for(lambda:status(second),lambda s:s['ready'],'second ready')
    report['fault']=await interrupt_processor(off,status,second,1,delay)
    report['fault']['otherTabReady']=(await status(first))['ready']
    await other.close();report['controls']['afterClosingSecond']=await wait_for(captured,lambda a:a==[first],'close one tab')
    p=await popup(page);await p.js("document.querySelector('#toggle').click()")
    await wait_for(captured,lambda a:not a,'stop')
    count=await wait_for(lambda:sw.evaluate("async()=>(await chrome.runtime.getContexts({contextTypes:['OFFSCREEN_DOCUMENT']})).length"),lambda n:n==0,'offscreen closed')
    report['controls']['remainingGraphs']=count
    assert report['fault']['dryOutput']['relativeError']<.0001 and report['fault']['otherTabReady']


async def run(args):
    archive=Path(args.archive).resolve()
    actual=sha256(archive.read_bytes()).hexdigest()
    if actual!=args.sha256:raise ValueError('ZIP hash mismatch')
    output=Path(args.output).resolve();output.mkdir(exist_ok=True,parents=True)
    requests,errors=[],[]
    report={'zip':archive.name,'sha256':actual,'mode':'fault-only' if args.fault_only else 'full',
            'method':'Isolated local Chrome. Generated 1500 Hz and 2800 Hz tones at amplitude 0.09 each. A dual-input worklet observes aligned dry and terminal samples. Full mode also exercises reference import and popup settings. No user recording.'}
    with tempfile.TemporaryDirectory(prefix='hush-components-qa-',ignore_cleanup_errors=True) as temp:
        tmp=Path(temp);ext=tmp/'ext';netlog=tmp/'network.json'
        with ZipFile(archive) as z:
            z.extractall(ext)
            assert all(z.read(n)==(ext/n).read_bytes() for n in z.namelist())
        (ext/'qa-component-fault.js').write_text(FAULT,encoding='utf8')
        (ext/'qa-component-pair.js').write_text(PAIR,encoding='utf8')
        async with async_playwright() as pw:
            ctx=await pw.chromium.launch_persistent_context(str(tmp/'profile'),executable_path=args.browser,headless=True,
                ignore_default_args=['--disable-extensions','--mute-audio'],args=['--enable-unsafe-extension-debugging',
                '--disable-background-networking','--disable-component-update','--disable-background-timer-throttling',
                '--disable-renderer-backgrounding','--autoplay-policy=no-user-gesture-required','--log-net-log='+str(netlog)])
            report['browser']=ctx.browser.version
            try:await exercise(ctx,ext,tmp,report,requests,errors,output,args.worker_controls)
            except Exception:report['error']=traceback.format_exc()
            finally:await ctx.close()
        data=json.loads(netlog.read_bytes());kind=data['constants']['logEventTypes']['URL_REQUEST_START_JOB']
        jobs=[e['params'] for e in data['events'] if e['type']==kind and e.get('params',{}).get('url')]
        owned=[p['url'] for p in jobs if report.get('id','__unloaded__') in json.dumps(p)]
        external=lambda urls:[u for u in urls if u.startswith(('http:','https:','ws:','wss:'))]
        report['network']={'cdpURLs':sorted(set(requests)),'cdpExternal':external(requests),
            'netlogAllJobs':len(jobs),'netlogOwned':len(owned),'netlogExternal':external(owned)}
        if args.net_control:
            server=ThreadingHTTPServer(('127.0.0.1',0),Endpoint);server.observed=[]
            thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                (tmp/'control-test').mkdir()
                control=await calibrate(args.browser,tmp/'control-test','http://127.0.0.1:'+str(server.server_port)+'/positive')
                report['network']['positiveControl']={**control,'received':len(server.observed)}
            finally:server.shutdown();server.server_close();thread.join()
    report['runtimeErrors']=errors
    net=report['network']
    cal=net.get('positiveControl',{})
    fault=report.get('fault',{}).get('faultWindow',{})
    gates={'completed':not report.get('error'),'uncaughtRuntimeErrors':not errors}
    if not args.fault_only:
        gates['referenceControls']=report.get('reference',{}).get('selectiveGate') is True
        gates['externalRequests']=bool(net['cdpURLs']) and net['netlogAllJobs']>0 and not net['cdpExternal'] and not net['netlogExternal']
    if args.net_control:
        gates['networkPositiveControl']=all(cal.get(k)==1 for k in ('received','cdpObserved','netLogAttributedByExtensionId'))
    if args.require_continuous_fault:
        gates['continuousDryOnProcessorError']=(fault.get('frames',0)>=.32*fault.get('sampleRate',1)
                and fault.get('frames')==fault.get('activeDryFrames') and fault.get('quietOutputFrames')==0
                and fault.get('relativeError',1)<.0001 and abs(fault['firstObservedFrame']-fault['faultFrame'])<=128)
    report['gates']=gates
    (output/'health.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    print(ascii({k:report.get(k) for k in ['browser','error','fault','reference','network']}),flush=True)
    return int(not all(gates.values()))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',required=True);parser.add_argument('--sha256',required=True)
    parser.add_argument('--browser',required=True);parser.add_argument('--output',required=True)
    parser.add_argument('--net-control',action='store_true')
    parser.add_argument('--worker-controls',type=Path,help='Also observe a live dedicated worker using generated exact controls.')
    parser.add_argument('--fault-only',action='store_true',help='Measure just the isolated processor-failure control.')
    parser.add_argument('--require-continuous-fault',action='store_true',
                        help='Require active dry tone at the output throughout the render-thread processor failure.')
    raise SystemExit(asyncio.run(run(parser.parse_args())))
