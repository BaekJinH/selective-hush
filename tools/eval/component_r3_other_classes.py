"""Frozen, paired development check for the six complementary controls."""
import json
import numpy as np
import torch
from torch.nn import functional as F
import component_r3_data as data
from component_r2_data import phase_features,old
from train_component_r2 import ImpactNet
from train_component_competition import CompetitiveNet
from score_component_r2 import interpolate,read_layers
from score_component_r3 import spectrum,render,regions

tr=data.tr
SEED=3081626


def measure():
    torch.set_num_threads(2)
    bank=data.banks()["validation"]
    rng=np.random.default_rng(SEED)
    v2=json.loads(tr.MODEL.with_name("component-mask-v2.json").read_bytes())
    v3=json.loads(tr.MODEL.with_name("component-mask-v3.json").read_bytes())
    models={"0.8.1":(v2,read_layers(ImpactNet(True),v2["impactLayers"])),
            "0.8.2":(v3,read_layers(CompetitiveNet(),v3["impactLayers"]))}
    base=read_layers(tr.Model(),v3["layers"])
    rows=[]
    with torch.no_grad():
        for c in tr.IDS[3:]:
            ci=tr.IDS.index(c)
            for i in range(16):
                bed,stems=tr.wave_scene(bank,rng,c)
                mixture=bed+sum(stems.values(),0)
                feat,d=phase_features(spectrum(mixture))
                t=F.pad(torch.from_numpy(feat[None]),(0,0,40,0))
                raw=base(t[:,:,:3*tr.B])[0,40:]
                raw[:,-1]+=v3["backgroundLogitOffset"]
                post=interpolate(raw.softmax(1).numpy())
                bgroup=post[:,:3].sum(1)
                veto=np.log1p(post[:,3:-1].sum(1)/(.025+bgroup))
                source=stems[c];ss=spectrum(source);bs=spectrum(bed)
                at,ev=regions(source)
                for tag,(meta,net) in models.items():
                    h=interpolate(net(t)[0,40:].numpy())
                    if tag=="0.8.2":
                        m=h[:,:3].max(1,keepdims=True)
                        z=m[:,0]+np.log(np.exp(h[:,:3]-m).sum(1))+(3*d*np.tanh(h[:,3:])).sum(1)
                    else:z=h[:,0]+(3*d*np.tanh(h[:,1:])).sum(1)
                    z=meta["impactTemperature"]*(z-meta["impactOffset"]-meta["nonImpactVeto"]*veto)
                    impact=1/(1+np.exp(-np.clip(z,-30,30)))
                    conditional=post[:,ci]*(1-impact)/(1-bgroup+1e-12)
                    for level in (.15,0.):
                        keep=1-(1-level)*conditional
                        tgt=render(ss,keep)
                        record={"class":c,"case":i,"model":tag,"level":level,
                                "first20Db":float(old.delta(tgt,source,slice(at,at+960))),
                                "wholeDb":float(old.delta(tgt,source,ev)),
                                "bedDb":float(old.delta(render(bs,keep),bed,ev)),
                                "otherStemsDb":{}}
                        for other,v in stems.items():
                            if other!=c:
                                _,oe=regions(v)
                                record["otherStemsDb"][other]=float(old.delta(render(spectrum(v),keep),v,oe))
                        rows.append(record)
    stats={}
    for c in tr.IDS[3:]:
        for tag in models:
            for level in (.15,0.):
                rr=[r for r in rows if r["class"]==c and r["model"]==tag and r["level"]==level]
                summary={k:float(np.median([r[k] for r in rr])) for k in ("first20Db","wholeDb","bedDb")}
                summary["n"]=len(rr)
                summary["joint6"]=sum(r["wholeDb"]<=-6 and abs(r["bedDb"])<=1 for r in rr)
                summary["jointMute"]=sum(max(r["wholeDb"],r["first20Db"])<=-40 and abs(r["bedDb"])<=1 for r in rr)
                stats[f"{c}/{tag}/{level}"]=summary
    tr.dump(data.EVIDENCE/"other-selectors.json",{"seed":SEED,"source":"Original author-held-out validation bank, 16 new mixtures with each forced foreground, fresh 0.8.2 Chrome sources excluded. Paired conditions and two gain settings evaluated after freeze; this is development-only.",
             "productionCommits":{"0.8.1":"8fec8e8fcca6eb5195ad4b22803d05121f1a0b8b","0.8.2":"c372925b60921a0203410dda1650f6ca2f771114"},
             "method":"Both quantized heads, same extended stereo-parity-tested 48k Fourier mask reconstruction on mono reference stems. Prepend 40 silent feature frames. First time crosses 1.5% source peak and whole active 5ms regions; original band logits for unselected categories share the complement of the new impact estimate. Report all other labeled stems additionally. This is not a live browser or held-out release recall trial.",
             "summary":stats,"individual":rows})


if __name__=="__main__":measure()
