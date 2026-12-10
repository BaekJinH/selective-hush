"""Compare the frozen baseline and new impact heads on identical held-author development audio."""
import argparse
import hashlib
import json
import numpy as np
import torch
from train_component_r2 import ImpactNet, quantize
from train_component_competition import CompetitiveNet
import component_r2_data as data

old,tr=data.old,data.tr


def interpolate(x):
    return x[...,old.LOW]*(1-old.FRAC)+x[...,old.HIGH]*old.FRAC


def read_layers(net, layers):
    import base64
    for dest, layer in zip((net.enc,net.near,net.far,net.out),layers):
        w=np.frombuffer(base64.b64decode(layer["weight"]),dtype="i1").reshape(layer["output"],-1)
        with torch.no_grad():
            dest.weight.copy_(torch.from_numpy((w*np.asarray(layer["scale"])[:,None]).astype("f")))
            dest.bias.copy_(torch.tensor(layer["bias"]))
    return net.eval()


def logits_at_bins(net, x, detail, limits):
    raw=interpolate(net(torch.from_numpy(x[None,:,:net.enc.in_features]))[0].numpy())
    return raw[:,0]+(3*np.tanh(raw[:,1:])*detail[:,:limits]).sum(1)


def regions(source):
    event=np.zeros(tr.LENGTH,dtype=bool)
    event[tr.N:-tr.N]=True
    if np.max(abs(source))<1e-6:
        return event,event
    active=np.flatnonzero(abs(source)>max(1e-7,np.max(abs(source))*.015))
    for_mask=np.zeros(tr.LENGTH,dtype=bool)
    for k in np.unique(active//240):
        for_mask[k*240:k*240+240]=True
    # Ignore unpadded STFT boundaries in both reference and estimate.
    event&=for_mask
    first=np.zeros_like(event)
    first[active[0]:min(tr.LENGTH-tr.N,active[0]+960)]=True
    return event,first


def make_cases(model, banks, nets):
    base_net=read_layers(tr.Model(),model["layers"])
    rows=[]
    with torch.no_grad():
        for stratum,bed,stems in data.development(banks["validation"]):
            mix=tr.specgram(bed+sum(stems.values(),0))
            x,d=data.phase_features(mix)
            raw=base_net(torch.from_numpy(x[None,:,:3*tr.B]))[0]
            raw[:,-1]+=model["backgroundLogitOffset"]
            probabilities=interpolate(raw.softmax(1).numpy())
            group=probabilities[:,:3].sum(1)
            ratios=probabilities[:,:3]/(group[:,None]+1e-12)
            target,other=data.selected_sources(stems,bed)
            event,first=regions(target)
            logits={name:logits_at_bins(n,x,d,5 if name=="phase" else 3)
                    for name,n in nets.items() if name!="competition"}
            independent_ratios=None
            if "competition" in nets:
                raw=interpolate(nets["competition"](torch.from_numpy(x[None]))[0].numpy())
                m=raw[:,:3].max(1,keepdims=True)
                exp=np.exp(raw[:,:3]-m)
                independent_ratios=exp/exp.sum(1,keepdims=True)
                logits["competition"]=m[:,0]+np.log(exp.sum(1))+(3*d*np.tanh(raw[:,3:])).sum(1)
            rows.append({"stratum":stratum,"bed":bed,"bS":tr.specgram(bed),
                   "other":other,"oS":tr.specgram(other),"target":target,"tS":tr.specgram(target),
                   "event":event,"first":first,"group":group,"ratios":ratios,
                   "nonImpactEvidence":np.log1p(probabilities[:,3:-1].sum(1)/(.025+group)),
                   "stems":{k:(v,tr.specgram(v)) for k,v in stems.items()},
                   "logits":logits,"competitiveRatios":independent_ratios})
    return rows


def mask_for(row,settings):
    name,offset,temperature,keep_frag,*veto=settings
    logit=row["logits"][name]-offset
    if veto:logit=logit-veto[0]*row["nonImpactEvidence"]
    p=1/(1+np.exp(-np.clip(logit*temperature,-30,30)))
    if not keep_frag:
        return p
    fragment=row["ratios"][:,2]
    return row["group"]*fragment+p*(1-fragment)


def delta(stem,spec,mask,event):
    if not np.any(event) or np.max(abs(stem[event]))<1e-8:
        return 0.
    return float(old.delta(old.reconstruct(spec,mask),stem,event))


def scores(rows, settings, level, include_singles=False):
    individual=[]
    for row in rows:
        k=row["stratum"];mask=mask_for(row,settings)
        # Original model partition includes a tiny denominator protection.
        ratios=row["competitiveRatios"] if settings[0]=="competition" else row["ratios"]
        keep=1-(1-level)*mask*ratios.sum(1)
        e,f=row["event"],row["first"]
        rec={"stratum":k,"backgroundDb":delta(row["bed"],row["bS"],keep,e),
             "unselectedDb":delta(row["other"],row["oS"],keep,e)}
        if k not in ("bed-only","non-impact"):
            out=old.reconstruct(row["tS"],keep)
            rec["first20Db"]=float(old.delta(out,row["target"],f))
            rec["wholeDb"]=float(old.delta(out,row["target"],e))
        elif k=="non-impact":
            v,s=next(iter(row["stems"].values()))
            region,_=regions(v)
            rec["nonImpactSourceDb"]=delta(v,s,keep,region)
        if include_singles and k in ("overlap-shot","overlap-boom","overlap-fragment","compound"):
            single={}
            for i,c in enumerate(tr.IDS[:3]):
                gain=1-(1-level)*mask*ratios[:,i]
                a={"backgroundDb":delta(row["bed"],row["bS"],gain,e)}
                if c in row["stems"]:
                    v,s=row["stems"][c];ev,first=regions(v)
                    a["selectedDb"]=delta(v,s,gain,ev)
                    a["first20Db"]=delta(v,s,gain,first)
                a["otherStemsDb"]={j:delta(v,s,gain,regions(v)[0])
                                    for j,(v,s) in row["stems"].items() if j!=c}
                single[c]=a
            rec["single"]=single
        individual.append(rec)
    summary={}
    for k in data.STRATA:
        rr=[r for r in individual if r["stratum"]==k]
        out={"n":len(rr)}
        for key in rr[0]:
            if key.endswith("Db"):
                out[key]=float(np.median([r[key] for r in rr]))
        if "wholeDb" in out:
            good_bed=lambda r:abs(r["backgroundDb"])<=1
            out["jointWhole"]=sum(good_bed(r) and r["wholeDb"]<=-6 for r in rr)
            out["jointFirst"]=sum(good_bed(r) and r["first20Db"]<=-6 for r in rr)
            out["jointMute"]=sum(good_bed(r) and max(r["first20Db"],r["wholeDb"])<=-40 for r in rr)
        summary[k]=out
    return summary,individual


def rank(s):
    ok=(abs(s["bed-only"]["backgroundDb"])<=1 and abs(s["non-impact"]["nonImpactSourceDb"])<=1)
    counts=sum(s[k]["jointFirst"]+s[k]["jointWhole"] for k in data.STRATA[:6])
    contrast=sum(s[k]["backgroundDb"]-s[k]["wholeDb"] for k in data.STRATA[2:6])
    return (ok,counts,contrast)


def run(names, export):
    torch.set_num_threads(2)
    origin=json.loads(tr.MODEL.read_bytes())
    nets={"v1":read_layers(old.Group(),origin["impactLayers"])}
    for name in names:
        net=CompetitiveNet() if name=="competition" else ImpactNet(name=="phase")
        net.load_state_dict(torch.load(data.WORK/(name+".pt"),weights_only=True,map_location="cpu"))
        nets[name]=quantize(net).eval()
    banks=data.open_banks()
    rows=make_cases(origin,banks,nets)
    results=[]
    trials=[("v1",origin["impactOffset"],origin["impactTemperature"],origin["protectFragments"])]
    for n in names:
        trials.extend((n,o,t,protect) for o,t in ((-.6,1.5),(0,1.5),(.5,2),(1.,3),(1.65,3),(2.4,3))
                      for protect in (True,False))
        if n!="magnitude":
            trials.extend((n,o,t,protect,veto) for o,t in ((0,2),(.65,2.5),(1.3,3))
                          for protect in (True,False) for veto in (1.25,2.5))
    for settings in trials:
        by,_=scores(rows,settings,.15)
        print(settings,rank(by),[round(by[k]["wholeDb"],1) for k in data.STRATA[:6]],flush=True)
        results.append({"settings":settings,"rank":rank(by),"scores":by})
    chosen=max(results,key=lambda r:r["rank"])
    detail={}
    for name,settings in (("baseline",trials[0]),("selected",chosen["settings"])):
        for level in (.15,0):
            ss,dd=scores(rows,settings,level,True)
            detail[f"{name}/{level}"]={"scores":ss,"individual":dd}
    tr.dump(data.EVIDENCE/"development.json",{"seed":data.VALIDATION_SEED,"casesPerStratum":data.COUNT,
       "trainingRoster":"../component-preview/training-sources.json",
       "ranking":"Clean bed and unrelated target within 1 dB median, then maximize whole and first20 6 dB successes with concurrent bed +/-1, then macro foreground/bed contrast on mixed scenes. All decisions on development only.",
       "variants":results,"chosen":chosen,"paired":detail})
    if export:
        name,off,temp,protect,*veto=chosen["settings"]
        if name=="v1":raise RuntimeError("Development did not justify updating the estimator.")
        n=nets[name]
        final={**origin,"format":2,"impactFeatures":name,
               "impactOffset":off,"impactTemperature":temp,"protectFragments":protect,"nonImpactVeto":veto[0] if veto else 0.,
               "impactLayers":[tr.pack(m) for m in (n.enc,n.near,n.far,n.out)]}
        path=tr.MODEL.with_name("component-mask-v2.json")
        path.write_text(json.dumps(final,separators=(",",":"))+"\n",encoding="utf8")
        print("frozen weights",hashlib.sha256(path.read_bytes()).hexdigest(),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("head",nargs="+",choices=["phase","magnitude","competition"])
    parser.add_argument("--export",action="store_true")
    a=parser.parse_args()
    run(a.head,a.export)
