"""Isolate the old mask's dependence on pre-onset context with identical following PCM."""
import json
import numpy as np
import torch
from torch.nn import functional as F
import component_r3_data as data
from component_r2_data import phase_features,selected_sources,scene as v2_scene
from train_component_r2 import ImpactNet
from score_component_r2 import interpolate,read_layers

tr=data.tr


def condition(x,original,at,base,impact,model):
    mix=tr.specgram(np.pad(x,(tr.H,tr.H)))
    f,d=phase_features(mix)
    t=F.pad(torch.from_numpy(f[None]),(0,0,40,0))
    b=base(t[:,:,:3*tr.B])[0,40:];b[:,-1]+=.9
    p=interpolate(b.softmax(1).numpy())
    g=p[:,:3].sum(1);veto=np.log1p(p[:,3:-1].sum(1)/(.025+g))
    v=interpolate(impact(t)[0,40:].numpy())
    logit=v[:,0]+(3*d*np.tanh(v[:,1:])).sum(1)-model["nonImpactVeto"]*veto
    prob=1/(1+np.exp(-np.clip((logit-model["impactOffset"])*model["impactTemperature"],-30,30)))
    keep=1-.85*prob*g/(g+1e-12)
    target=tr.specgram(np.pad(original,(tr.H,tr.H)))
    out=np.zeros(len(original)+2*tr.H)
    for i,frame in enumerate(np.fft.irfft(target*keep,axis=-1)*tr.N*tr.WINDOW):
        out[i*tr.H:i*tr.H+tr.N]+=frame
    y=out[tr.H:tr.H+len(original)]
    eb=np.sum(original[at:at+960]**2)
    return float(10*np.log10((np.sum(y[at:at+960]**2)+1e-16)/(eb+1e-16)))


def run():
    torch.set_num_threads(2);bank=data.banks()
    v2=json.loads(tr.MODEL.with_name("component-mask-v2.json").read_bytes())
    base=read_layers(tr.Model(),v2["layers"]);model=read_layers(ImpactNet(True),v2["impactLayers"])
    rng=np.random.default_rng(817229);paired=[]
    with torch.no_grad():
        for group in ("speech-start","music-start"):
            for i in range(32):
                ref,_=data.scene(bank["validation"],rng,group,False)
                idx=np.flatnonzero(abs(ref)>max(1e-8,.015*np.max(abs(ref))))[0]
                # The tested waveform is identical. Only the input seen before
                # its first nonzero sample differs; both filters act on ref.
                original=np.r_[np.zeros(12288,"f"),ref]
                zero=original.copy();cue=original.copy()
                first=np.flatnonzero(abs(cue)>1e-9)[0]
                noise=data.bed_clip(bank["validation"],"speech" if group=="speech-start" else "music",rng)
                cue[:first]=np.resize(noise,first)*max(.002,np.max(abs(ref)))
                at=idx+12288
                paired.append({"category":group,"afterSilenceFirstDb":condition(zero,original,at,base,model,v2),
                               "afterAudioFirstDb":condition(cue,original,at,base,model,v2)})
    counts={}
    rng=np.random.default_rng(846122)
    for protocol in ("v2","v3"):
        for cls in ("quiet-shot","quiet-boom","bed-only","non-impact"):
            quiet=0
            for i in range(96):
                if protocol=="v2":b,st=v2_scene(bank["train"],rng,cls,False)
                else:
                    c={"quiet-shot":"quiet-shot","quiet-boom":"quiet-boom","bed-only":"speech-start","non-impact":"distractor-start"}[cls]
                    b,st=data.scene(bank["train"],rng,c,False)
                t,o=selected_sources(st,b)
                quiet+=bool(np.mean((t[:1200]+o[:1200])**2)<10**-7.5)
            counts[protocol+"/"+cls]={"n":96,"initial25msBelowMinus75Dbfs":quiet}
    summary={}
    for group in ("speech-start","music-start"):
        rr=[r for r in paired if r["category"]==group]
        summary[group]={k:float(np.median([r[k] for r in rr])) for k in rr[0] if k!="category"}
        summary[group]["pairedMedianSilenceMinusAudioDb"]=float(np.median([r["afterSilenceFirstDb"]-r["afterAudioFirstDb"] for r in rr]))
    tr.dump(data.EVIDENCE/"context-diagnosis.json",{"previousModel":"0.8.1.0","pairedSeed":817229,
            "method":"Keep the exact following validation waveform and first-20ms source interval. Precede it by digital silence, or by unrelated licensed audio at the validation source peak until its first nonzero sample. Compute the conditional mask on that mix, then reapply it only to the identical following reference PCM. This isolates context response from overlap-added pre-onset sound energy.",
            "summary":summary,"individual":paired,"trainingPrior":counts,"priorSeed":846122})


if __name__=="__main__":run()
