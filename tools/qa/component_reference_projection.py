"""Measure known mono-downmixed components at simultaneous dry and terminal Chrome taps."""
import asyncio
import numpy as np
from scipy.signal import correlate

from fast_chrome import TERMINAL
from selective_playback import PROBE, add_meter, retrieve


def db(value):
    return float(20*np.log10(max(1e-12,abs(value))))


async def record(off,sw,page,refs,destination,status,cases,aligned=False):
    await add_meter(off,'wet','GainNode',TERMINAL)
    await off.js("""(async()=>{
      const c=meters.dry.node.context;await c.audioWorklet.addModule('qa-reference-pair.js');
      const p=new AudioWorkletNode(c,'qa-paired-observer',{numberOfInputs:2,numberOfOutputs:0,
        channelCount:1,channelCountMode:'explicit'});
      meters.dry.node.connect(p,0,0);meters.wet.node.connect(p,0,1);
      p.port.onmessage=({data})=>{if(meters.dry.collect)for(const k of ['dry','wet'])
        meters[k].frames.push({samples:data[k],tMs:data.tMs});};
      meters.dry.recorder=p;
    })()""")
    destination.mkdir(parents=True,exist_ok=True)
    captures=[]
    for order,(n,mixed) in enumerate(cases):
        await sw.evaluate('refs=>chrome.storage.local.set({componentReferences:refs})',refs[:n])
        if aligned:
            await page.evaluate("""n=>{
              if(globalThis.playing)playing.stop();
              const x=ac.createBufferSource();x.buffer=buffers[n];x.loop=true;x.connect(ac.destination);
              x.start(Math.ceil((ac.currentTime+.05)*ac.sampleRate/512)*512/ac.sampleRate);
              globalThis.playing=x;
            }""",mixed)
        else:await page.evaluate('n=>play(n)',mixed)
        await asyncio.sleep(.5)
        await off.js("Object.values(meters).forEach(p=>{p.frames=[];p.collect=true})")
        await asyncio.sleep(4.8)
        await off.js("meters.dry.collect=false")
        dry,ts,rate=await retrieve(off,'dry'); wet,ws,wr=await retrieve(off,'wet')
        assert ts==ws and rate==wr==48000 and dry.shape==wet.shape
        st=await status()
        assert st['ready'] and not st.get('error')
        path=destination/f'{order}-{n}-registered-{mixed}-mixed.npz'
        np.savez(path,dry=dry,wet=wet,delay=st['latencySamples'])
        captures.append((n,mixed,path,{'exactWorker':st.get('exactWorker'),'exactWorkerError':st.get('exactWorkerError'),
            'statusSuppliesWorkerMode':'exactWorker' in st,'captureTimestampMs':ts}))
    return captures


def analyze(fixtures,registrations,mixed,path,independent=True):
    with np.load(path) as z:
        delay=int(z['delay']);dry=z['dry'].astype(float);wet=z['wet'].astype(float)
    if delay:dry,wet=dry[:-delay],wet[delay:]
    common={'registrations':registrations,'signalsPresent':mixed,'pairedFrames':len(dry),'delaySamples':delay,
        'terminalLevelChangeDb':db(np.linalg.norm(wet)/np.linalg.norm(dry)),
        'correctionRelativeToDryDb':db(np.linalg.norm(wet-dry)/np.linalg.norm(dry))}
    if mixed==0:return common
    bed=np.fromfile(fixtures/'mixture-0.f32','<f4').reshape(-1,2).mean(axis=1,dtype=np.float64)
    stems=[np.fromfile(fixtures/f'stem-{j}.f32','<f4').astype(float) for j in range(mixed)]
    X=np.column_stack([bed,*stems]); dry_coef=[];wet_coef=[];events=[]
    # The bare fixture's left and right are downmixed by the paired mono tap.
    first,period,length=(19031,20992,10200) if independent else (16384,24000,12000)
    for start in range(first,len(bed)-12000,period):
        x=X[start-1500:start+length]; ref=x.sum(axis=1); power=float(np.dot(ref,ref))
        corr=correlate(dry,ref,mode='valid',method='fft')
        e=np.r_[0.,np.cumsum(dry**2)]; rms=np.sqrt(np.maximum(1e-18,(e[len(ref):]-e[:-len(ref)])*power))
        scores=corr/rms;i=int(np.argmax(scores)); score=float(scores[i])
        events.append({'fixtureStartSample':start,'capturedStartSample':i,'dryCorrelation':score})
        if score<.92:continue
        coefficients=np.linalg.lstsq(x,np.column_stack([dry[i:i+len(x)],wet[i:i+len(x)]]),rcond=None)[0]
        dry_coef.append(coefficients[:,0]);wet_coef.append(coefficients[:,1])
    common['events']=events; common['matchedEvents']=len(dry_coef)
    if not dry_coef:
        common['error']='No source event met registered dry-alignment correlation of 0.92.'
        return common
    dry_coef=np.asarray(dry_coef);wet_coef=np.asarray(wet_coef)
    relative=np.sum(dry_coef*wet_coef,axis=0)/np.maximum(1e-20,np.sum(dry_coef**2,axis=0))
    common['bedGainDb']=db(relative[0]);common['sourceGainDb']=[db(x) for x in relative[1:]]
    return common
