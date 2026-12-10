"""Choose v2 confidence settings only on disjoint earlier-development validation authors."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch


spec=importlib.util.spec_from_file_location("training",Path(__file__).with_name("train-selective-gunshot.py"))
training=importlib.util.module_from_spec(spec)
spec.loader.exec_module(training)
N=256
H=N//2
WINDOW=np.sin(np.pi*(np.arange(N)+.5)/N).astype(np.float32)
LOWERS=[-.18,0,.20,.35,.50,.65,.80,.90]
FLOORS=[0,.20]


def load_net(packed):
    net=training.MaskNet()
    for name,layer in zip(("embed","context","out"),packed["layers"]):
        m=np.frombuffer(base64.b64decode(layer["weight"]),np.int8).reshape(layer["output"],layer["input"])
        mod=net.get_submodule(name)
        mod.weight.data.copy_(torch.from_numpy((m*np.asarray(layer["scale"])[:,None]).astype(np.float32)))
        mod.bias.data.copy_(torch.tensor(layer["bias"],dtype=torch.float32))
    return net.eval()


def prepare(net, x):
    padded=np.pad(x,(H,N))
    framed=np.lib.stride_tricks.sliding_window_view(padded,N)[::H]
    spec=np.fft.rfft(framed*WINDOW,axis=-1).astype(np.complex64)
    levels=np.log1p(np.abs(spec)*(750/N))
    with torch.no_grad():
        pred=net(torch.from_numpy(levels[None].astype(np.float32)))[0].numpy()
    return spec,pred


def render(x, spec, pred, lower, floor):
    u=np.clip((pred[:,-1]-lower)/.18,0,1)
    m=np.maximum(0,(pred[:,:-1]-floor)/(1-floor))*(u*u*(3-2*u))[:,None]
    frames=np.fft.irfft(spec*m,n=N,axis=-1).astype(np.float32)*WINDOW
    half=np.zeros((len(frames)+1,H),np.float32)
    half[:-1]+=frames[:,:H];half[1:]+=frames[:,H:]
    estimated=half.ravel()[H:H+len(x)]
    delta=-.85*(1-np.exp(-(N+np.arange(len(x))+1)/(16000*.008)))
    return x+delta*estimated


def energy(x):
    m=len(x)//160*160
    return np.mean(x[:m].reshape(-1,160)**2,axis=1)


def main():
    torch.set_num_threads(2)
    evidence=training.read(training.EVIDENCE/"gunshot-training.json")
    packed=training.read(training.OUT)
    assert packed["format"]==2
    net=load_net(packed)
    bank=training.load_audio(evidence["sources"],"validation")
    rng=np.random.default_rng(52611)
    mixtures=[]
    while len(mixtures)<128:
        s,b=training.mixture(bank,rng)
        if np.max(abs(s))>.001 and np.max(abs(b))>.001:
            mixtures.append((s,b))
    stats={(lo,f):dict(lower=lo,floor=f,active=0,changed=0,targets=[],beds=[]) for lo in LOWERS for f in FLOORS}
    for s,b in [(None,b) for b in bank["bed"]]+mixtures:
        x=b if s is None else s+b
        spec,pred=prepare(net,x)
        if s is None:
            e=energy(x); active=e>=1e-6
        else:
            # Measured where the original shot is active (no artificial silent interval padding).
            a=np.abs(s)>np.max(np.abs(s))*.01
            refs=np.stack([s[a],b[a]],axis=0).astype(np.float64)
            project=np.linalg.solve(refs@refs.T,refs)
        for (lo,f),r in stats.items():
            y=render(x,spec,pred,lo,f)
            if s is None:
                ratios=np.abs(10*np.log10(np.maximum(energy(y),1e-16)/np.maximum(e,1e-16)))
                r["active"]+=int(active.sum());r["changed"]+=int(np.sum(active & (ratios>3)))
            else:
                coeff=project@y[a]
                db=20*np.log10(np.maximum(1e-12,np.abs(coeff)))
                r["targets"].append(db[0]);r["beds"].append(db[1])
    rows=[]
    for r in stats.values():
        t,b=np.array(r.pop("targets")),np.array(r.pop("beds"))
        rows.append(dict(**r,cleanMovedPercent=100*r["changed"]/r["active"],
            paired=len(t), medianShotDb=float(np.median(t)),medianAbsBedDb=float(np.median(abs(b))),
            bedWithin1Db=int(np.sum(abs(b)<=1)),shotAtLeast6DbQuieter=int(np.sum(t<=-6))))
    def rank(r):
        violation=max(0,r["cleanMovedPercent"]/5-1)+max(0,r["medianAbsBedDb"]-1)
        return (violation,r["medianShotDb"])
    chosen=min(rows,key=rank)
    packed["gate"]={"lower":chosen["lower"],"width":.18,"maskFloor":chosen["floor"]}
    training.save(training.OUT,packed,compact=True)
    digest=hashlib.sha256(training.OUT.read_bytes()).hexdigest()
    evidence.update(modelSha256=digest)
    training.save(training.EVIDENCE/"gunshot-training.json",evidence)
    training.save(training.EVIDENCE/"gunshot-calibration.json",
                  dict(seed=52611,reference="earlier-development author-disjoint validation only",
                       modelSha256=digest,cleanSeconds=sum(len(b)/16000 for b in bank["bed"]),
                       candidateGrid=rows,selected=chosen))
    training.notices(evidence["sources"],digest)
    training.parity_vectors()
    print(json.dumps(chosen),digest,flush=True)


if __name__=="__main__":
    main()
