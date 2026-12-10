"""Train independent, zero-lookahead impact estimates and compare on licensed dev stems."""
import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
import component_r2_data as data

old, tr = data.old, data.tr
BINS = np.arange(0, 255, 4)
SEED = 841122


class ImpactNet(nn.Module):
    def __init__(self, phase):
        super().__init__()
        self.phase = phase
        self.enc = nn.Linear(tr.B*(4 if phase else 3), 56)
        self.near = nn.Linear(56*5, 64)
        self.far = nn.Linear(64*4, 48)
        self.out = nn.Linear(56+64+48, tr.B*(6 if phase else 4))

    def forward(self, x):
        a = self.enc(x).relu()
        b = self.near(torch.cat([tr.lag(a,i) for i in (0,1,3,8,20)], -1)).relu()
        c = self.far(torch.cat([tr.lag(b,i) for i in (0,1,5,16)], -1)).relu()
        return self.out(torch.cat((a,b,c),-1)).reshape(*a.shape[:2], -1, tr.B)


def prepare(bank, count):
    rng = np.random.default_rng(SEED)
    output = data.WORK / "corpus"
    output.mkdir(exist_ok=True,parents=True)
    def array(name,dtype,dims):
        return np.lib.format.open_memmap(output/(name+".npy"),mode="w+",dtype=dtype,shape=(count,tr.T,*dims))
    x = array("features","f2",(4*tr.B,))
    d = array("details","i1",(5,len(BINS)))
    y = array("masks","u1",(len(BINS),))
    w = array("weights","u1",(len(BINS),))
    start = time.monotonic()
    for i in range(count):
        group=rng.choice(data.STRATA,p=[.09,.11,.16,.17,.11,.18,.10,.08])
        bed,stems=data.scene(bank,rng,group,True)
        target,other=data.selected_sources(stems,bed)
        pf=abs(tr.specgram(target))**2
        pb=abs(tr.specgram(other))**2
        mix=tr.specgram(target+other)
        feat,detail=data.phase_features(mix)
        idx=np.minimum(256,BINS+i%4)
        mass=pf+pb
        desired=pf/(mass+1e-15)
        weights=(mass+1e-14)**.40
        weights/=max(1e-9,weights.mean())
        if len(stems):
            active=np.flatnonzero(abs(target)>max(1e-6,np.max(abs(target))*.015))
            if len(active):
                first=max(0,(active[0]-tr.N)//tr.H+1)
                weights[first:first+6]*=2.5
        x[i]=feat
        d[i]=np.rint(detail[:,:,idx]*30).astype("i1")
        y[i]=np.rint(255*desired[:,idx]).astype("u1")
        w[i]=np.rint(26*np.minimum(weights[:,idx],9.7)).astype("u1")
        if i%500==0: print("prepare",i,count,round(time.monotonic()-start,1),flush=True)
    for a in (x,d,y,w):a.flush()
    (output/"complete.json").write_text(json.dumps({"count":count,"seed":SEED}),encoding="utf8")


def fit(phase, steps, device):
    rng=np.random.default_rng(SEED+int(phase))
    torch.manual_seed(SEED+int(phase))
    corpus=data.WORK/"corpus"
    xs,ds,ys,ws=[np.load(corpus/(name+".npy"),mmap_mode="r") for name in ("features","details","masks","weights")]
    count=json.loads((corpus/"complete.json").read_bytes())["count"]
    model=ImpactNet(phase).to(device)
    opt=torch.optim.AdamW(model.parameters(),lr=.002,weight_decay=.00005)
    for step in range(steps):
        index=rng.integers(count,size=48)
        idx=torch.from_numpy(np.minimum(256,BINS[None,:]+(index%4)[:,None])).to(device)
        x=torch.from_numpy(xs[index,:,:model.enc.in_features]).to(device,dtype=torch.float32)
        d=torch.from_numpy(ds[index,:,:5 if phase else 3]).to(device,dtype=torch.float32)/30
        y=torch.from_numpy(ys[index]).to(device,dtype=torch.float32)/255
        w=torch.from_numpy(ws[index]).to(device,dtype=torch.float32)/26
        coeff=model(x)
        lo=torch.as_tensor(old.LOW,device=device)[idx][:,None,None,:].expand(-1,tr.T,coeff.shape[2],-1)
        hi=torch.as_tensor(old.HIGH,device=device)[idx][:,None,None,:].expand_as(lo)
        f=torch.as_tensor(old.FRAC,device=device)[idx][:,None,None,:]
        coeff=coeff.gather(-1,lo)*(1-f)+coeff.gather(-1,hi)*f
        pred=coeff[:,:,0]+(d*3*coeff[:,:,1:].tanh()).sum(2)
        # Weighted IRM objective. Alternative source-power-normalized decisions
        # are assessed on validation via target, concurrent bed and clean controls.
        loss=(w*(-1.6*y*F.logsigmoid(pred)-(1-y)*F.logsigmoid(-pred))).mean()
        opt.zero_grad(set_to_none=True)
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(),4.)
        for p in opt.param_groups:p["lr"]=.00018+.0018*(1+math.cos(math.pi*step/steps))*.5
        opt.step()
        if step%250==0:print("learn",phase,step,round(float(loss.detach()),4),flush=True)
    torch.save(model.state_dict(),data.WORK/("phase.pt" if phase else "magnitude.pt"))
    return model.eval()


def quantize(net):
    """Use the exact row-scaled int8 values while selecting and reporting."""
    mats=[net.enc,net.near,net.far,net.out]
    with torch.no_grad():
        for m in mats:
            scale=m.weight.abs().amax(-1,keepdim=True).clamp_min(1e-8)/127
            m.weight.copy_((m.weight/scale).round().clamp(-127,127)*scale)
    return net


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("mode",choices=("prepare","magnitude","phase"))
    parser.add_argument("--count",type=int,default=6800)
    parser.add_argument("--steps",type=int,default=1950)
    args=parser.parse_args()
    torch.set_num_threads(3)
    if args.mode=="prepare":prepare(data.open_banks()["train"],args.count)
    else:fit(args.mode=="phase",args.steps,"cuda" if torch.cuda.is_available() else "cpu")
