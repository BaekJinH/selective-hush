"""Compute signed stereo worklet goldens with NumPy reconstruction and packed weights."""
import hashlib
import json
import numpy as np
import torch
import component_r2_data as data
from train_component_r2 import ImpactNet
from train_component_competition import CompetitiveNet
from score_component_r2 import interpolate, read_layers

tr=data.tr
v1=data.module("v1parity","component-parity.py")


def render(source, levels, model, base_net, new_net):
    x=np.r_[np.zeros(tr.H,"f"),source,np.zeros(tr.N,"f")]
    s=tr.specgram(x)
    f,d=data.phase_features(s)
    with torch.no_grad():
        raw=base_net(torch.from_numpy(f[None,:,:3*tr.B]))[0]
        raw[:,-1]+=model["backgroundLogitOffset"]
        posterior=interpolate(raw.softmax(1).numpy())
        v=interpolate(new_net(torch.from_numpy(f[None,:,:new_net.enc.in_features]))[0].numpy())
    impact=posterior[:,:3].sum(1)
    orig_ratio=posterior[:,:3]/(impact[:,None]+1e-12)
    if model["impactFeatures"]=="competition":
        m=v[:,:3].max(1,keepdims=True)
        exp=np.exp(v[:,:3]-m)
        ratio=exp/exp.sum(1,keepdims=True)
        logit=m[:,0]+np.log(exp.sum(1))+(3*d*np.tanh(v[:,3:])).sum(1)
    else:
        ratio=orig_ratio
        logit=v[:,0]+(3*d[:,:v.shape[1]-1]*np.tanh(v[:,1:])).sum(1)
    veto=model["nonImpactVeto"]*np.log1p(posterior[:,3:-1].sum(1)/(.025+impact))
    prob=1/(1+np.exp(-np.clip((logit-model["impactOffset"]-veto)*model["impactTemperature"],-30,30)))
    blend=(1-posterior[:,2]/(impact+1e-10)) if model["protectFragments"] else 1.
    adjusted=impact+blend*(prob-impact)
    cut=np.asarray([1-levels.get(c,1) for c in tr.IDS])
    removal=(ratio*cut[None,:3,None]).sum(1)*adjusted
    removal+=(posterior[:,3:-1]*cut[None,3:,None]).sum(1)*(1-adjusted)/(1-impact+1e-12)
    frames=np.fft.irfft(s*removal,axis=-1)*tr.N*tr.WINDOW
    estimate=np.zeros(len(x)+tr.N)
    for i,frame in enumerate(frames):
        estimate[(i+1)*tr.H:(i+1)*tr.H+tr.N]+=frame
    return np.r_[np.zeros(tr.N),source][:len(source)]-estimate[:len(source)]


if __name__=="__main__":
    torch.set_num_threads(2)
    path=tr.MODEL.with_name("component-mask-v2.json")
    model=json.loads(path.read_bytes())
    net=CompetitiveNet() if model["impactFeatures"]=="competition" else ImpactNet(model["impactFeatures"]=="phase")
    base=read_layers(tr.Model(),model["layers"]);read_layers(net,model["impactLayers"])
    old=json.loads((tr.ROOT/"packages/engine/test/selective/components-quantized.json").read_bytes())
    levels=old["levels"];ix=old["indices"]
    l,r=[render(v1.wave(8192,ch),levels,model,base,net) for ch in (False,True)]
    tr.dump(tr.ROOT/"packages/engine/test/selective/components-quantized-v2.json",{
        "modelSha256":hashlib.sha256(path.read_bytes()).hexdigest(),"levels":levels,"indices":ix,
        "left":l[ix].tolist(),"right":r[ix].tolist(),"rmsLeft":float(np.sqrt(np.mean(l*l))),
        "rmsRight":float(np.sqrt(np.mean(r*r)))})
