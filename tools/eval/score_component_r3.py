"""Score warmed silent-to-active input boundaries before freezing the next model."""
import hashlib
import json
import numpy as np
import torch
import torch.nn.functional as F
import component_r3_data as data
from component_r2_data import phase_features, selected_sources, old
from train_component_r2 import ImpactNet,quantize
from train_component_competition import CompetitiveNet
from score_component_r2 import interpolate,read_layers

tr=data.tr
NEG=("speech-start","music-start","distractor-start","UI-start","continuous-bed")
QUIET=("quiet-shot","quiet-boom","quiet-fragment")
MIX=("overlap-shot","overlap-boom","compound","mixed-start")
BASE=("v1",1.45,4.,0.,40)
CURRENT=("v2",1.3,3.,1.25,40)


def spectrum(x):
    return tr.specgram(np.pad(x,(tr.H,tr.H)))


def render(s,keep):
    frames=np.fft.irfft(s*keep,axis=-1)*tr.N*tr.WINDOW
    out=np.zeros(tr.LENGTH+2*tr.H)
    for i,frame in enumerate(frames):out[i*tr.H:i*tr.H+tr.N]+=frame
    return out[tr.H:tr.H+tr.LENGTH]


def regions(x):
    peak=np.max(abs(x))
    if peak<1e-8:raise ValueError("empty reference")
    ix=np.flatnonzero(abs(x)>max(1e-9,.015*peak))
    active=np.zeros(len(x),dtype=bool)
    for k in np.unique(ix//240):active[k*240:(k+1)*240]=True
    active[-tr.N:]=False
    return int(ix[0]),active


def fetch_models():
    v1=json.loads(tr.MODEL.read_bytes())
    v2=json.loads(tr.MODEL.with_name("component-mask-v2.json").read_bytes())
    nets={"base":read_layers(tr.Model(),v1["layers"]),"v1":read_layers(old.Group(),v1["impactLayers"]),
          "v2":read_layers(ImpactNet(True),v2["impactLayers"])}
    for family in ("phase","joint"):
        n=ImpactNet(True) if family=="phase" else CompetitiveNet()
        n.load_state_dict(torch.load(data.WORK/(family+".pt"),weights_only=True,map_location="cpu"))
        nets[family]=quantize(n).eval()
    return nets


def outputs(mix,nets,warm):
    f,d=phase_features(mix)
    x=F.pad(torch.from_numpy(f[None]),(0,0,warm,0))
    raw=nets["base"](x[:,:,:3*tr.B])[0,warm:]
    raw[:,-1]+=.9
    prob=interpolate(raw.softmax(1).numpy())
    group=prob[:,:3].sum(1)
    old_ratios=prob[:,:3]/(group[:,None]+1e-12)
    veto=np.log1p(prob[:,3:-1].sum(1)/(.025+group))
    results={}
    for name,n in nets.items():
        if name=="base":continue
        v=interpolate(n(x[:,:,:n.enc.in_features])[0,warm:].numpy())
        if name=="joint":
            mx=v[:,:3].max(1,keepdims=True)
            ee=np.exp(v[:,:3]-mx);r=ee/ee.sum(1,keepdims=True)
            logit=mx[:,0]+np.log(ee.sum(1))+(3*d*np.tanh(v[:,3:])).sum(1)
        else:
            r=old_ratios
            logit=v[:,0]+(3*d[:,:v.shape[1]-1]*np.tanh(v[:,1:])).sum(1)
        results[name]=(logit,r)
    magnitude=np.abs(mix).mean(1)
    window=np.lib.stride_tricks.sliding_window_view(np.pad(magnitude,(16,0)),16)[:-1]
    # 4th smallest of the previous 16 frames, divided by current magnitude.
    prior=np.minimum(1,np.partition(window,3,axis=1)[:,3]/(.00001+magnitude))[:,None]
    return results,group,old_ratios[:,2],veto,d[:,4],prior


def get_mask(context,setting):
    n,offset,temp,penalty,_,*extra=setting
    results,base,fragment,veto,stable,prior=context
    z,ratios=results[n]
    bias=offset+penalty*veto
    if extra:
        coherent,history=extra
        bias=bias+coherent*stable+history*prior
    p=1/(1+np.exp(-np.clip(temp*(z-bias),-30,30)))
    if n=="v1":p=base*fragment+p*(1-fragment)
    return p,ratios


def take(stem,spec,mask,where):
    if np.max(abs(stem[where]),initial=0)<1e-9:return 0.
    return float(old.delta(render(spec,mask),stem,where))


def score(row,group,ratios,level,singles):
    k,bed,stems,target,other,bs,ts,os,at,event=row
    keep=1-(1-level)*group*ratios.sum(1)
    k0=slice(at,at+960)
    ref=other if k in NEG else target
    y=render(os if k in NEG else ts,keep)
    r={"stratum":k,"first":float(old.delta(y,ref,k0)),"whole":float(old.delta(y,ref,event))}
    if k in NEG:
        ends=min(8,(len(ref)-at)//960)
        x=ref[at:at+960*ends].reshape(-1,960)
        out=y[at:at+960*ends].reshape(-1,960)
        p=(x*x).mean(-1)
        dips=(p>=1e-6)&((out*out).mean(-1)<=(10**-.6)*p)
        r["severe"]=bool(np.any(dips[1:] & dips[:-1]))
    else:
        r["bed"]=take(bed,bs,keep,event)
        if singles:
            controls={}
            for i,c in enumerate(tr.IDS[:3]):
                own=1-(1-level)*group*ratios[:,i]
                controls[c]={}
                for j,v in stems.items():
                    if np.max(abs(v))<1e-9:continue
                    at2,ev=regions(v)
                    out=render(spectrum(v),own)
                    controls[c][j]={"first":float(old.delta(out,v,slice(at2,at2+960))),
                                    "whole":float(old.delta(out,v,ev))}
            r["controls"]=controls
    return r


def measure(bank,nets,settings,level,detail=False):
    out={str(s):[] for s in settings}
    for k,bed,stems in data.development(bank):
        target,other=selected_sources(stems,bed)
        ref=other if k in NEG else target
        at,event=regions(ref)
        row=(k,bed,stems,target,other,spectrum(bed),spectrum(target),spectrum(other),at,event)
        mx=spectrum(target+other)
        with torch.no_grad():
            contexts={warm:outputs(mx,nets,warm) for warm in set(s[4] for s in settings)}
        for s in settings:
            p,r=get_mask(contexts[s[4]],s)
            out[str(s)].append(score(row,p,r,level,detail))
    return out


def summarize(rr):
    out={}
    for k in data.GROUPS:
        subset=[r for r in rr if r["stratum"]==k]
        d={s:float(np.median([r[s] for r in subset])) for s in ("first","whole")}
        d["n"]=len(subset)
        if k in NEG:
            d["severe"]=sum(r["severe"] for r in subset)
            d["first6"]=sum(r["first"]<=-6 for r in subset)
        else:
            d["bed"]=float(np.median([r["bed"] for r in subset]))
            d["firstJoint"]=sum(r["first"]<=-6 and abs(r["bed"])<=1 for r in subset)
            d["wholeJoint"]=sum(r["whole"]<=-6 and abs(r["bed"])<=1 for r in subset)
            d["muteJoint"]=sum(max(r["first"],r["whole"])<=-40 and abs(r["bed"])<=1 for r in subset)
        out[k]=d
    return out


def counts(by):
    return {"badStarts":sum(by[k]["severe"] for k in NEG),
            "badFirst":sum(by[k]["first6"] for k in NEG),
            "quiet":sum(by[k]["firstJoint"]+by[k]["wholeJoint"] for k in QUIET),
            "mixed":sum(by[k]["firstJoint"]+by[k]["wholeJoint"] for k in MIX)}


def go():
    torch.set_num_threads(2);bank=data.banks()["validation"];nets=fetch_models()
    cold=(*CURRENT[:-1],0)
    trials=[BASE,CURRENT,cold]+[(n,o,t,v,40) for n in ("phase","joint") for o,t in ((-.5,1.5),(0,2),(.6,2),(1.2,3)) for v in (0.,1.25)]
    trials+=[(n,o,t,1.25,40,c,h) for n in ("phase","joint") for o,t in ((0,4.5),(.45,5.5))
             for c,h in ((0.,0.),(.9,0.),(0.,1.3),(.65,.9))]
    records=measure(bank,nets,trials,.15)
    summaries={str(s):summarize(records[str(s)]) for s in trials}
    initial=counts(summaries[str(CURRENT)])
    def rank(s):
        c=counts(summaries[str(s)])
        return (c["quiet"]>=initial["quiet"]*.75 and c["mixed"]>=initial["mixed"]*.65,
                -c["badStarts"],-c["badFirst"],c["quiet"]+c["mixed"])
    for s in trials:print("r3",s,counts(summaries[str(s)]),rank(s),flush=True)
    choice=max([CURRENT]+trials[3:],key=rank)
    final={"prior":BASE,"current":CURRENT,"selected":choice}
    paired={}
    for level in (.15,0):
        dd=measure(bank,nets,list(set(final.values())),level,True)
        for name,s in final.items():
            paired[f"{name}/{level}"]={"strata":summarize(dd[str(s)]),"individual":dd[str(s)]}
    results={"seed":data.DEV_SEED,"casesPerStratum":data.COUNT,"baselineCounts":initial,
             "includedPreviousResults":False,"variants":[{"setting":s,"rank":rank(s),"counts":counts(summaries[str(s)]),"strata":summaries[str(s)]} for s in trials],
             "chosen":choice,"selectedCounts":counts(summaries[str(choice)]),"paired":paired}
    tr.dump(data.EVIDENCE/"development.json",results)
    if choice==CURRENT:raise RuntimeError("No qualifying onset repair.")
    name,offset,temp,penalty,_,*extras=choice
    coherent,history=extras or (0.,0.)
    n=nets[name]
    v2=json.loads(tr.MODEL.with_name("component-mask-v2.json").read_bytes())
    model={**v2,"format":3,"impactFeatures":name,"impactOffset":offset,"impactTemperature":temp,
           "nonImpactVeto":penalty,"protectFragments":False,"coherenceOffset":coherent,"priorLevelOffset":history,
           "impactLayers":[tr.pack(m) for m in (n.enc,n.near,n.far,n.out)]}
    path=tr.MODEL.with_name("component-mask-v3.json")
    path.write_text(json.dumps(model,separators=(",",":"))+"\n",encoding="utf8")
    print("r3 weight SHA-256",hashlib.sha256(path.read_bytes()).hexdigest(),flush=True)


if __name__=="__main__":go()
