"""Retrain on matched positive/negative silence starts and warmed streaming context."""
import argparse
import json
import math
import numpy as np
import torch
import torch.nn.functional as F
import component_r3_data as data
from component_r2_data import phase_features, selected_sources,old
from train_component_r2 import ImpactNet,BINS
from train_component_competition import CompetitiveNet
from score_component_r2 import read_layers

tr=data.tr


def prepare(count):
    bank=data.banks()["train"]
    folder=data.WORK/"corpus";folder.mkdir(exist_ok=True,parents=True)
    rng=np.random.default_rng(data.TRAIN_SEED)
    def array(k,dtype,dims):
        return np.lib.format.open_memmap(folder/(k+".npy"),mode="w+",dtype=dtype,shape=(count,tr.T,*dims))
    xs=array("features","f2",(4*tr.B,)); ds=array("details","i1",(5,len(BINS)))
    ys=array("targets","u1",(3,len(BINS))); ws=array("weights","u1",(len(BINS),))
    for i in range(count):
        kind=rng.choice(data.GROUPS)
        bed,stems=data.scene(bank,rng,kind,True)
        target,other=selected_sources(stems,bed)
        mix=tr.specgram(target+other)
        feat,details=phase_features(mix)
        p=np.stack([abs(tr.specgram(stems[c]))**2 if c in stems else np.zeros_like(mix.real) for c in tr.IDS[:3]],axis=1)
        mass=p.sum(1)+abs(tr.specgram(other))**2
        y=p/(1e-15+mass[:,None,:])
        w=(mass+1e-14)**.38
        w/=max(1e-9,w.mean())
        # Emphasize *all* onsets including currently unselected references.
        # Initial silence still reaches the temporal encoder, with small loss.
        original=target+other
        active=np.flatnonzero(abs(original)>max(1e-6,np.max(abs(original))*.015))
        if len(active):
            first=max(0,(active[0]-tr.N)//tr.H+1)
            w[first:first+9]*=2.6
        idx=np.minimum(256,BINS+i%4)
        xs[i]=feat;ds[i]=np.rint(30*details[:,:,idx]).astype("i1")
        ys[i]=np.rint(255*y[:,:,idx]).astype("u1")
        ws[i]=np.rint(20*np.minimum(12.5,w[:,idx])).astype("u1")
        if i%1500==0:print("r3 prepare",i,flush=True)
    for a in (xs,ds,ys,ws): a.flush()
    (folder/"complete.json").write_text(json.dumps({"count":count,"seed":data.TRAIN_SEED}),encoding="utf8")


def fit(family,steps):
    device="cuda" if torch.cuda.is_available() else "cpu"
    seed=data.TRAIN_SEED+(family=="joint")
    torch.manual_seed(seed);rng=np.random.default_rng(seed)
    folder=data.WORK/"corpus"
    xs,ds,ys,ws=[np.load(folder/(k+".npy"),mmap_mode="r") for k in ("features","details","targets","weights")]
    joint=family=="joint"
    net=CompetitiveNet() if joint else ImpactNet(True)
    # Start with the shipped phase representation. An expanded joint output is
    # fitted from independent initial weights for category discrimination.
    prior=json.loads(tr.MODEL.with_name("component-mask-v2.json").read_bytes())
    base=read_layers(ImpactNet(True),prior["impactLayers"])
    for name in ("enc","near","far"):
        getattr(net,name).load_state_dict(getattr(base,name).state_dict())
    if not joint:net.out.load_state_dict(base.out.state_dict())
    net=net.to(device).train()
    opt=torch.optim.AdamW(net.parameters(),lr=.0011,weight_decay=.00006)
    for step in range(steps):
        ii=rng.integers(len(xs),size=44)
        idx=torch.from_numpy(np.minimum(256,BINS[None,:]+(ii%4)[:,None])).to(device)
        x=torch.from_numpy(xs[ii]).to(device,dtype=torch.float32)
        d=torch.from_numpy(ds[ii]).to(device,dtype=torch.float32)/30
        y=torch.from_numpy(ys[ii]).to(device,dtype=torch.float32)/255
        w=torch.from_numpy(ws[ii]).to(device,dtype=torch.float32)/20
        # In a worklet, many silent frames have already advanced the hidden
        # state even with zero PCM. Jointly cover cold and fully primed states.
        warm=(0,12,40,40)[step%4]
        v=net(F.pad(x,(0,0,warm,0)))[:,warm:]
        lo=torch.as_tensor(old.LOW,device=device)[idx][:,None,None,:].expand(-1,tr.T,v.shape[2],-1)
        hi=torch.as_tensor(old.HIGH,device=device)[idx][:,None,None,:].expand_as(lo)
        f=torch.as_tensor(old.FRAC,device=device)[idx][:,None,None,:]
        v=v.gather(-1,lo)*(1-f)+v.gather(-1,hi)*f
        if joint:
            impact=v[:,:,:3]+(3*d*v[:,:,3:].tanh()).sum(2,keepdim=True)
            z=torch.cat((impact,torch.zeros_like(impact[:,:,:1])),2)
            labels=torch.cat((1.30*y,(1-y.sum(2,keepdim=True)).clamp_min(0)),2)
            loss=-(w*(labels*z.log_softmax(2)).sum(2)).mean()
        else:
            z=v[:,:,0]+(3*d*v[:,:,1:].tanh()).sum(2)
            p=y.sum(2).clamp(0,1)
            loss=(w*(-1.30*p*F.logsigmoid(z)-(1-p)*F.logsigmoid(-z))).mean()
        opt.zero_grad(set_to_none=True);loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),4.)
        for pg in opt.param_groups:pg["lr"]=.00014+.0011*(1+math.cos(math.pi*step/steps))*.5
        opt.step()
        if step%400==0:print("r3 fit",family,step,round(float(loss.detach()),4),flush=True)
    torch.save(net.state_dict(),data.WORK/(family+".pt"))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--count",type=int,default=11500)
    p.add_argument("--steps",type=int,default=2350)
    p.add_argument("--reuse",action="store_true")
    p.add_argument("--family",choices=["phase","joint","both"],default="both")
    args=p.parse_args();torch.set_num_threads(2)
    if not args.reuse:prepare(args.count)
    for k in (["phase","joint"] if args.family=="both" else [args.family]):fit(k,args.steps)
