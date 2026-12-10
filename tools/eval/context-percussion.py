"""Independent procedural percussion preservation distribution at native 16/48 kHz.

No repository unit waveform, its seed, or evaluation recording is an input.
"""
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch
from scipy.signal import butter, resample_poly, sosfilt

spec=importlib.util.spec_from_file_location("calibration",Path(__file__).with_name("calibrate-context-gunshot.py"))
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
m=c.v4
SEED=271808


def signature(packed):
    selected={k:packed[k] for k in ("layers","frequencyHz","near","far","normalizationBins")}
    return hashlib.sha256(json.dumps(selected,separators=(",",":")).encode()).hexdigest()


def make_scene(rng,case):
    rate=48000;n=int(3.2*rate);t=np.arange(n)/rate
    tones=np.zeros(n,np.float32);hits=np.zeros(n,np.float32)
    for _ in range(int(rng.integers(1,5))):
        hz=rng.uniform(80,1800)
        tones+=rng.uniform(.035,.18)*np.sin(2*np.pi*hz*t+rng.uniform(-np.pi,np.pi))*(.8+.2*np.sin(2*np.pi*rng.uniform(.2,1.2)*t))
    gap=rng.uniform(.075,.43)
    at=rng.uniform(.15,.6)
    while at<n/rate:
        decay=rng.uniform(.007,.055)
        width=int(rate*min(.20,decay*rng.uniform(2.5,5.5)))
        tx=np.arange(width)/rate
        hit=(rng.uniform(-1,1,width) if case%2 else rng.normal(size=width)).astype(np.float32)
        family=case%4
        if family==1:hit=sosfilt(butter(2,rng.uniform(1800,6500),fs=rate,btype="highpass",output="sos"),hit)
        if family==2:hit=sosfilt(butter(2,rng.uniform(2200,10000),fs=rate,btype="lowpass",output="sos"),hit)
        if family==3:hit=sosfilt(butter(2,[rng.uniform(150,600),rng.uniform(2500,11000)],fs=rate,btype="bandpass",output="sos"),hit)
        hit*=np.exp(-tx/decay)
        m.add(hits,hit,int(at*rate),rng.uniform(.5,1.3))
        at+=gap*rng.uniform(.90,1.10)
    hits*=10**(rng.uniform(-3,12)/20)*m.rms(tones)/m.rms(hits)
    scale=10**(rng.uniform(-16,-1.5)/20)/max(abs(hits+tones))
    return hits*scale,tones*scale


def native_prepare(x,rate,net,previous):
    n=2**round(np.log2(rate*.020));hop=n//2
    window=np.sin(np.pi*(np.arange(n)+.5)/n)
    frames=np.lib.stride_tricks.sliding_window_view(np.pad(x,(hop,n+4*hop)),n)[::hop]
    spectra=np.fft.rfft(frames*window).astype(np.complex64)
    mag=m.grid(abs(spectra)/n,rate,n)
    low=c.oldcal.interp(abs(spectra)/n,np.minimum(n/2,np.arange(129)*62.5*n/rate))
    low[:,np.arange(129)*62.5>rate/2]=0
    with torch.no_grad():
        logits=net(torch.from_numpy(m.inputs(mag)[None].astype(np.float32)))[0].numpy()
        prior=previous(torch.from_numpy(c.v3.inputs(low)[None].astype(np.float32)))[0].numpy()
    return n,hop,window,spectra,logits,prior


def reconstruct(n,hop,window,spectra,prob,rate,length,old):
    hz=np.arange(n//2+1)*rate/n
    if old:
        mask=c.oldcal.interp(prob,np.minimum(128,hz/62.5))
        blend=np.clip((hz-8000)/1000,0,1)
        mask+=blend*(prob[:,96:].mean(-1,keepdims=True)-mask)
    else:mask=c.oldcal.interp(prob,np.interp(hz,m.FREQUENCIES,np.arange(m.BINS)))
    frames=np.fft.irfft(spectra*mask,n=n).astype(np.float32)*window
    result=np.zeros((len(frames)+1,hop),np.float32)
    result[:-1]+=frames[:,:hop];result[1:]+=frames[:,hop:]
    return result.ravel()[hop:hop+length]


torch.set_num_threads(2)
packed=json.loads(m.MODEL.read_bytes());net=m.load_weights(packed)
oldpacked=json.loads(Path("packages/engine/src/gunshot-mask-v3.json").read_bytes())
previous=c.v3.load_weights(oldpacked)
rng=np.random.default_rng(SEED)
scenes=[make_scene(rng,i) for i in range(32)]
input_hash=hashlib.sha256()
rows={str(setting):[] for setting in ["v3"]+c.OFFSETS}
for rate in (16000,48000):
    for case,(hit,bed) in enumerate(scenes):
        if rate==16000:hit,bed=(resample_poly(x,1,3).astype(np.float32) for x in (hit,bed))
        x=hit+bed
        input_hash.update(rate.to_bytes(4,"little"));input_hash.update(np.asarray(x,dtype="<f4").tobytes())
        n,hop,window,spectra,logits,prior=native_prepare(x,rate,net,previous)
        refs=np.stack((hit,bed)).astype(np.float64)
        projection=np.linalg.pinv(refs@refs.T)@refs
        frame=rate//100;length=len(x)//frame*frame
        dry_energy=np.mean(x[:length].reshape(-1,frame)**2,axis=-1)
        active=dry_energy>=1e-6
        for setting in ["v3"]+c.OFFSETS:
            scores=prior-oldpacked["logitOffset"] if setting=="v3" else logits-setting
            prob=1/(1+np.exp(-np.clip(scores,-20,20)))
            estimate=reconstruct(n,hop,window,spectra,prob,rate,len(x),setting=="v3")
            wet=x-estimate # mute setting is the strongest preservation test
            coefficients=projection@estimate
            wet_energy=np.mean(wet[:length].reshape(-1,frame)**2,axis=-1)
            change=10*np.log10(np.maximum(wet_energy[active],1e-16)/dry_energy[active])
            rows[str(setting)].append(dict(rate=rate,case=case,pulseDb=c.db(1-coefficients[0]),toneDb=c.db(1-coefficients[1]),
                pulseResidualDb=c.db(m.rms(wet-bed)/m.rms(hit)),activeFrames=int(active.sum()),changed3db=int((abs(change)>3).sum())))
        if case%8==0:print("percussion",rate,case,flush=True)
summaries=[]
for setting,values in rows.items():
    groups={}
    for rate in (16000,48000):
        group=[r for r in values if r["rate"]==rate]
        p95=float(np.percentile([abs(r["pulseDb"]) for r in group],95))
        worst=max(abs(r["pulseDb"]) for r in group)
        moved=100*sum(r["changed3db"] for r in group)/sum(r["activeFrames"] for r in group)
        groups[str(rate)]=dict(cases=len(group),medianPulseDb=float(np.median([r["pulseDb"] for r in group])),
            p95AbsPulseDb=p95,worstAbsPulseDb=worst,changed3dbPercent=moved,
            qualifies=p95<=1 and worst<=3 and moved<=1)
    summaries.append(dict(offset=setting,rates=groups,qualifies=all(g["qualifies"] for g in groups.values())))
m.save(m.EVIDENCE/"training-percussion-preservation.json",dict(seed=SEED,modelSignature=signature(packed),
    caseInputsSha256=input_hash.hexdigest(),gainSetting=0,criteria=dict(p95AbsPulseDb=1,worstAbsPulseDb=3,changed3dbPercent=1),
    candidates=summaries,rows=rows))
print(json.dumps(summaries,indent=2))
