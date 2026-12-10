"""Record a known gunfire/speech mix on both sides of the actual selective Chromium worklet."""
import argparse
import asyncio
import base64
import hashlib
import json
import shutil
import tempfile
import wave
from zipfile import ZipFile
from pathlib import Path

import numpy as np
from playwright.async_api import async_playwright
from scipy.signal import correlate, resample_poly

from sites import Attached

WORK = Path("work/selective-validation")
EVIDENCE = Path("eval/selective-layered/rapid-reference")
URL = "http://127.0.0.1/selective-development"
EXT = Path("dist/selective-gunshot/extension").resolve()
METHOD = """function(kind) {
 const nodes=this.filter(n=>n.context.state==="running");
 if(nodes.length!==(kind==="dry"?1:2)) throw Error("Unexpected playback nodes for "+kind+": "+nodes.length);
 globalThis.meters??={};
 meters[kind]={node:nodes[0],nodes,frames:[]};
}"""
PROBE = """class PairMonitor extends AudioWorkletProcessor {
 constructor(){super();this.dry=new Float32Array(2048);this.wet=new Float32Array(2048);this.used=0;this.first=0;}
 process(inputs){
   const n=inputs[0][0]?.length??128;
   if(!this.used)this.first=currentFrame;
   for(let i=0;i<n;i++){
     this.dry[this.used]=inputs[0][0]?.[i]??0;this.wet[this.used]=inputs[1][0]?.[i]??0;this.used++;
     if(this.used===2048){
       this.port.postMessage({dry:this.dry,wet:this.wet,tMs:this.first*1000/sampleRate});
       this.used=0;this.first=currentFrame+i+1;
     }
   }
   return true;
 }
}
registerProcessor('qa-paired-observer',PairMonitor);
"""


async def add_meter(client, kind, prototype, method=METHOD):
    obj = await client.send("Runtime.evaluate", {"expression":prototype+".prototype"})
    objs = await client.send("Runtime.queryObjects", {"prototypeObjectId":obj["result"]["objectId"]})
    result = await client.send("Runtime.callFunctionOn", {"objectId":objs["objects"]["objectId"],
        "functionDeclaration":method, "arguments":[{"value":kind}]})
    if "exceptionDetails" in result:
        raise RuntimeError(result["exceptionDetails"])


def db(ratio):
    return float(20*np.log10(max(1e-12, abs(ratio))))


async def retrieve(client, kind):
    result = await client.js("""(() => {
      const frames=meters[KIND].frames;
      const parts=[], rate=meters.dry.node.context.sampleRate;
      for (let i=1;i<frames.length;i++) {
        if (Math.abs((frames[i].tMs-frames[i-1].tMs)*rate/1000-frames[i-1].samples.length)>0.1)
          throw Error('Probe dropped audio blocks');
      }
      for(const f of frames) parts.push(String.fromCharCode(...new Uint8Array(f.samples.buffer)));
      return {raw:btoa(parts.join('')), first:frames[0].tMs, rate};
    })()""".replace("KIND",json.dumps(kind)))
    return np.frombuffer(base64.b64decode(result["raw"]), "<f4"), result["first"], result["rate"]


async def run(browser, smoke=False, output=None):
    evidence = output or (WORK/"browser-smoke" if smoke else EVIDENCE)
    stems = np.load(WORK/"rapid-fire.npz")
    native_stems=[resample_poly(stems[key],3,1) for key in ("shot","bed")]
    native_input=WORK/"rapid-fire-native48.wav"
    native_mix=native_stems[0]+native_stems[1]
    assert np.max(np.abs(native_mix)) < 1
    with wave.open(str(native_input),"wb") as native:
        native.setparams((1,2,48000,0,"NONE",""))
        native.writeframes(np.rint(native_mix*32767).astype("<i2").tobytes())
    async def route(request):
        if request.request.url == URL:
            return await request.fulfill(body="<title>Selective development WAV</title>",content_type="text/html")
        if request.request.url == URL+".wav":
            return await request.fulfill(path=native_input,content_type="audio/wav")
        return await request.abort()

    evidence.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hush-selective-qa-") as profile:
      async with async_playwright() as pw:
        package=EXT.parent/"selective-hush.zip"
        archive_hash=hashlib.sha256(package.read_bytes()).hexdigest()
        test_ext=Path(profile)/"extension"
        shutil.copytree(EXT,test_ext)
        with ZipFile(package) as z:
            assert set(z.namelist())=={p.relative_to(test_ext).as_posix() for p in test_ext.rglob("*") if p.is_file()}
            assert all(z.read(f)==(test_ext/f).read_bytes() for f in z.namelist())
        with (test_ext/"qa-paired-observer.js").open("x",encoding="utf8") as f: f.write(PROBE)
        ctx = await pw.chromium.launch_persistent_context(str(Path(profile)/"profile"), executable_path=browser, headless=True,
          ignore_default_args=["--mute-audio","--disable-extensions"], args=["--enable-unsafe-extension-debugging",
            "--autoplay-policy=no-user-gesture-required","--disable-background-networking",
            "--disable-renderer-backgrounding","--disable-background-timer-throttling"])
        try:
            await ctx.route("http://127.0.0.1/**",route)
            cdp = await ctx.browser.new_browser_cdp_session()
            await cdp.send("Extensions.loadUnpacked", {"path": str(test_ext.resolve())})
            sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker")
            page = ctx.pages[0]
            await page.goto(URL)
            await page.evaluate("""async()=>{globalThis.playCtx=new AudioContext({sampleRate:48000});await playCtx.resume();
              globalThis.track=await playCtx.decodeAudioData(await(await fetch(location.href+'.wav')).arrayBuffer());}""")
            # The tab has its local test stimulus in memory; start, infer, and change modes offline.
            await ctx.set_offline(True)
            infos = (await cdp.send("Target.getTargets",{"filter":[{"type":"tab"},{"exclude":True}]}))["targetInfos"]
            tab = next(t for t in infos if t["url"]==URL)
            await cdp.send("Extensions.triggerAction",{"id":sw.url.split("/")[2],"targetId":tab["targetId"]})
            await asyncio.sleep(3)
            infos = (await cdp.send("Target.getTargets"))["targetInfos"]
            off = Attached(cdp)
            await off.attach(next(t["targetId"] for t in infos if t["url"].endswith("/offscreen.html")))
            tab_id = await sw.evaluate('async()=>(await chrome.tabCapture.getCapturedTabs()).find(t=>t.status==="active").tabId')
            await add_meter(off,"dry","MediaStreamAudioSourceNode")
            await add_meter(off,"wet","GainNode")
            rate = await off.js("""(async()=>{
              const ctx=meters.dry.node.context;
              await ctx.suspend();
              await ctx.audioWorklet.addModule('qa-paired-observer.js');
              const sink=new AudioWorkletNode(ctx,'qa-paired-observer',
                {numberOfInputs:2,numberOfOutputs:0,channelCount:1,channelCountMode:'explicit'});
              // Tap the actual sum sent to destination: processed AND aligned fail-open gains.
              meters.dry.node.connect(sink,0,0);for(const gain of meters.wet.nodes)gain.connect(sink,0,1);
              sink.port.onmessage=({data})=>{
                if(!meters.dry.collect)return;
                for(const key of ['dry','wet'])meters[key].frames.push({samples:data[key],tMs:data.tMs});
              }; meters.dry.recorder=sink;
              await ctx.resume(); return ctx.sampleRate;
            })()""")
            stats = []
            assert rate==48000
            shot,bed = native_stems
            ref = shot+bed
            modes=[("original",1),("reduce",.15),("mute",0),("boost",2)]
            for name,gain in modes[:1] if smoke else modes:
                await sw.evaluate("(v)=>chrome.storage.local.set({selectiveGunshotGain:v})",gain)
                await asyncio.sleep(2.1)
                state = await off.js(f"chrome.runtime.sendMessage({{dest:'sw',type:'read',tabId:{int(tab_id)}}})")
                status = state["value"]["status"]
                assert status["ready"] and abs(gain-status["targetGain"])<.0001 and not status.get("error"),status
                await off.js("Object.values(meters).forEach(p=>{p.frames=[];p.collect=true})")
                await page.evaluate("""async()=>{const src=playCtx.createBufferSource();src.buffer=track;
                  src.connect(playCtx.destination);await new Promise(resolve=>{src.onended=resolve;src.start(playCtx.currentTime+.3)});}""")
                await asyncio.sleep(.4)
                await off.js("Object.values(meters).forEach(p=>p.collect=false)")
                dry, dry_start, _ = await retrieve(off,"dry")
                wet, wet_start, _ = await retrieve(off,"wet")
                index = int(np.argmax(correlate(dry,ref,mode="valid",method="fft")))
                delay = status["latencySamples"]
                wet_index = index+round((dry_start-wet_start)/1000*rate)+delay
                dry = dry[index:index+len(ref)]; wet=wet[wet_index:wet_index+len(ref)]
                assert len(wet)==len(ref) and len(dry)==len(ref)
                # Store the controlled lab fixture taps for inspection if alignment fails.
                np.savez(WORK/(name+"-browser-taps.npz"),dry=dry,wet=wet)
                # Long recordings lose enough precision in float32 dot products
                # to report correlations above one even for correctly aligned taps.
                dry64, ref64 = dry.astype(np.float64), ref.astype(np.float64)
                corr=float(np.dot(dry64,ref64)/(np.linalg.norm(dry64)*np.linalg.norm(ref64)))
                # Reject unaligned clocks and silent/paused reports.
                assert corr>.98,(name,corr)
                active=(np.arange(len(ref))/rate>=1.4)&(np.arange(len(ref))/rate<8.67)
                X=np.column_stack([shot[active],bed[active]])
                before=np.linalg.lstsq(X,dry[active],rcond=None)[0]
                after=np.linalg.lstsq(X,wet[active],rcond=None)[0]
                peak=float(np.max(abs(wet))); difference=float(np.max(abs(wet-dry)))
                if name=="original": assert difference < .0001,("unity lost",difference)
                frame=round(rate*.01)
                size=len(ref)//frame*frame
                rms=lambda values:np.sqrt(np.mean(values[:size].reshape(-1,frame)**2,axis=1))
                voice_only=(rms(bed)>.01)&(rms(shot)<.00001)&(rms(dry)>.005)
                voice_delta=20*np.log10(np.maximum(rms(wet),1e-10)/np.maximum(rms(dry),1e-10))
                stats.append(dict(mode=name,targetGain=gain,actualShotDb=db(after[0]/before[0]),
                    actualBedDb=db(after[1]/before[1]),wetPeak=peak,maxAbsDryDifference=difference,
                    referenceCorrelation=corr,sampleRate=rate,latencySamples=delay,
                    speechOnly10msFrames=int(np.sum(voice_only)),
                    speechFramesDropped20Db=int(np.sum(voice_only & (voice_delta < -20))),
                    speechFramesMoved3Db=int(np.sum(voice_only & (np.abs(voice_delta)>3)))))
                pcm=np.rint(np.clip(wet,-1,32767/32768)*32768).astype("<i2")
                with wave.open(str(evidence/("listen-"+name+".wav")), "wb") as wav:
                    wav.setparams((1,2,rate,0,"NONE",""))
                    wav.writeframes(pcm.tobytes())
                print(name,stats[-1],flush=True)
            data=dict(chromium=ctx.browser.version,browserContextOfflineDuringCapture=True,
                fixture="constructed rapid-fire with overlapping speech",
                sha256=archive_hash,rows=stats,
                method="Fresh Chromium, real toolbar action, local known-stem development page. Every production asset byte matched the ZIP; a single QA-only observation module in the temporary copy tapped input and the sum of both destination gains, with no audio output. Checked for missing PCM blocks and removed declared DSP delay. Fitted levels relative to matching live dry samples. WAVs share one digital gain. Physical speaker latency is unmeasured.")
            (evidence/"browser-playback.json").write_text(json.dumps(data,indent=2)+"\n",encoding="utf8")
            if not smoke:
                segments=[]
                for label in ("original","reduce"):
                    with wave.open(str(evidence/("listen-"+label+".wav")),"rb") as wav:
                        assert wav.getframerate()==rate and wav.getnchannels()==1
                        segments.append(wav.readframes(4*rate))
                with wave.open(str(evidence/"compare-original-then-reduced.wav"),"wb") as wav:
                    wav.setparams((1,2,rate,0,"NONE",""))
                    wav.writeframes(segments[0]+bytes(rate)+segments[1])  # 0.5 s silence at PCM16
        finally:
            await ctx.close()


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--browser",required=True)
    p.add_argument("--smoke",action="store_true",help="Check only aligned unity; save under the ignored work directory.")
    p.add_argument("--output-dir",type=Path,help="Separate evidence directory for a labelled development candidate.")
    args = p.parse_args()
    asyncio.run(run(args.browser,args.smoke,args.output_dir))
