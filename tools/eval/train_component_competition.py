"""Joint per-band gunfire, explosion, fragment and residual competition."""
import argparse
import json
import math
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
import component_r2_data as data
from train_component_r2 import BINS, ImpactNet

old,tr=data.old,data.tr
SEED=811262


class CompetitiveNet(ImpactNet):
    def __init__(self):
        super().__init__(True)
        # The three class logits compete with an implicit zero-logit bed.
        # Local bin evidence shifts impact odds while retaining class ownership.
        self.out=nn.Linear(self.out.in_features,tr.B*8)


def prepare(bank,count):
    rng=np.random.default_rng(SEED)
    out=data.WORK/"competition"
    out.mkdir(parents=True,exist_ok=True)
    def array(key,dtype,shape):
        return np.lib.format.open_memmap(out/(key+".npy"),mode="w+",dtype=dtype,shape=(count,tr.T,*shape))
    x=array("features","f2",(4*tr.B,)); d=array("details","i1",(5,len(BINS)))
    y=array("classes","u1",(3,len(BINS))); w=array("weights","u1",(len(BINS),))
    for i in range(count):
        k=rng.choice(data.STRATA,p=[.055,.065,.10,.12,.08,.14,.16,.28])
        bed,stems=data.scene(bank,rng,k,True)
        if k=="non-impact" and rng.random()<.45:
            bed*=10**rng.uniform(-2.5,-.75)
        if k not in ("quiet-shot","quiet-boom","bed-only","non-impact") and rng.random()<.38:
            _,others=data.scene(bank,rng,"non-impact",True)
            stems.update(others)
        if k=="bed-only" and rng.random()<.55:
            # Speech/music enter suddenly as user changes a video or at an edit.
            pos=int(rng.uniform(.05,.21)*tr.RATE)
            bed[:pos]=0
            bed[pos:pos+48]*=np.linspace(0,1,48)
        volume=10**rng.uniform(-.55,.19)
        bed*=volume
        for v in stems.values():v*=volume
        target,other=data.selected_sources(stems,bed)
        local=tr.specgram(target+other)
        f,ds=data.phase_features(local)
        p=np.stack([abs(tr.specgram(stems[c]))**2 if c in stems else np.zeros_like(local.real)
                    for c in tr.IDS[:3]],axis=1)
        background=abs(tr.specgram(other))**2
        mass=p.sum(axis=1)+background
        idx=np.minimum(256,BINS+i%4)
        desired=p/(mass[:,None,:]+1e-16)
        weights=(mass+1e-14)**.39
        weights/=max(1e-9,weights.mean())
        for v in stems.values():
            active=np.flatnonzero(abs(v)>max(1e-6,np.max(abs(v))*.015))
            if len(active):
                first=max(0,(active[0]-tr.N)//tr.H+1)
                weights[first:first+5]*=1.7
        x[i]=f;d[i]=np.rint(ds[:,:,idx]*30).astype("i1")
        y[i]=np.rint(255*desired[:,:,idx]).astype("u1")
        w[i]=np.rint(26*np.minimum(weights[:,idx],9.7)).astype("u1")
        if i%1000==0:print("prepare competitive",i,count,flush=True)
    for a in (x,d,y,w):a.flush()
    (out/"complete.json").write_text(json.dumps({"seed":SEED,"count":count}),encoding="utf8")


def fit(steps,device):
    rng=np.random.default_rng(SEED);torch.manual_seed(SEED)
    out=data.WORK/"competition"
    xs,ds,ys,ws=[np.load(out/(k+".npy"),mmap_mode="r") for k in ("features","details","classes","weights")]
    model=CompetitiveNet().to(device)
    opt=torch.optim.AdamW(model.parameters(),lr=.0019,weight_decay=.00005)
    for step in range(steps):
        ii=rng.integers(len(xs),size=48)
        idx=torch.from_numpy(np.minimum(256,BINS[None,:]+(ii%4)[:,None])).to(device)
        x=torch.from_numpy(xs[ii]).to(device,dtype=torch.float32)
        d=torch.from_numpy(ds[ii]).to(device,dtype=torch.float32)/30
        y=torch.from_numpy(ys[ii]).to(device,dtype=torch.float32)/255
        w=torch.from_numpy(ws[ii]).to(device,dtype=torch.float32)/26
        v=model(x)
        lo=torch.as_tensor(old.LOW,device=device)[idx][:,None,None,:].expand(-1,tr.T,8,-1)
        hi=torch.as_tensor(old.HIGH,device=device)[idx][:,None,None,:].expand_as(lo)
        frac=torch.as_tensor(old.FRAC,device=device)[idx][:,None,None,:]
        v=v.gather(-1,lo)*(1-frac)+v.gather(-1,hi)*frac
        impacts=v[:,:,:3]+(d*3*v[:,:,3:].tanh()).sum(2,keepdim=True)
        all_logits=torch.cat((impacts,torch.zeros_like(impacts[:,:,:1])),dim=2)
        bg=(1-y.sum(2)).clamp_min(0)
        labels=torch.cat((1.24*y,bg[:,:,None]),dim=2)
        loss=-(w*(labels*all_logits.log_softmax(2)).sum(2)).mean()
        opt.zero_grad(set_to_none=True);loss.backward();nn.utils.clip_grad_norm_(model.parameters(),4.)
        for p in opt.param_groups:p["lr"]=.00016+.0017*(1+math.cos(math.pi*step/steps))*.5
        opt.step()
        if step%300==0:print("competition",step,round(float(loss.detach()),4),flush=True)
    torch.save(model.state_dict(),data.WORK/"competition.pt")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--count",type=int,default=9500)
    p.add_argument("--steps",type=int,default=2700)
    p.add_argument("--reuse",action="store_true")
    args=p.parse_args()
    torch.set_num_threads(3)
    if not args.reuse:prepare(data.open_banks()["train"],args.count)
    fit(args.steps,"cuda" if torch.cuda.is_available() else "cpu")
