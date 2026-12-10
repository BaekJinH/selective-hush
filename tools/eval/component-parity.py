"""Generate signed sample references from the shipped quantized matrices in independent PyTorch/NumPy."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import numpy as np
import torch

spec=importlib.util.spec_from_file_location('group',Path(__file__).with_name('train-impact-group.py'))
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
tr=g.tr
model=json.loads(tr.MODEL.read_bytes())

def load(net,layers):
    for dest,layer in zip([net.enc,net.near,net.far,net.out], layers):
        w=np.frombuffer(base64.b64decode(layer['weight']),dtype='i1').reshape(layer['output'],-1)
        with torch.no_grad():
            dest.weight.copy_(torch.from_numpy((w*np.array(layer['scale'])[:,None]).astype('f')))
            dest.bias.copy_(torch.tensor(layer['bias']))
    return net.eval()

def wave(count,right):
    i=np.arange(count)
    x=.034*np.sin((.043 if right else .019)*i) + .016*np.cos(.082*i)
    for at in (431,1292,1967,5317,5442):
        j=np.maximum(0,i-at)
        burst=(np.cos(.151*j+.0003*j*j)+np.sin(.587*j)+np.cos(2.17*j)) * np.exp(-j/150)
        x+= (i>=at)*burst*(.09 if right else .16)
    return x.astype('f')

def render(source,levels,net,group):
    x=np.r_[np.zeros(tr.H,'f'),source,np.zeros(tr.N,'f')]
    s=tr.specgram(x);mag=abs(s)
    f=torch.from_numpy(tr.features(np.sqrt(tr.powers(s)))[None])
    with torch.no_grad():
        head=net(f)[0];head[:,-1]+=model['backgroundLogitOffset']
        base=head.softmax(1).cpu().numpy()
        base=base[:,:,g.LOW]*(1-g.FRAC)+base[:,:,g.HIGH]*g.FRAC
        coeff=group(f)[0].cpu().numpy()
        coeff=coeff[:,:,g.LOW]*(1-g.FRAC)+coeff[:,:,g.HIGH]*g.FRAC
        logit=coeff[:,0]+(3*np.tanh(coeff[:,1:])*g.detailed(mag)).sum(1)
    prob=1/(1+np.exp(-np.clip(model['impactTemperature']*(logit-model['impactOffset']),-30,30)))
    impact=base[:,:3].sum(1)
    alpha=model['impactBlend']*(1-base[:,2]/(impact+1e-10)) if model['protectFragments'] else model['impactBlend']
    group_ownership=impact+alpha*(prob-impact)
    reductions=np.array([1-levels.get(c,1) for c in tr.IDS])
    removal=(base[:,:3]*reductions[None,:3,None]).sum(1)*group_ownership/(impact+1e-12)
    removal+=(base[:,3:-1]*reductions[None,3:,None]).sum(1)*(1-group_ownership)/(1-impact+1e-12)
    frames=np.fft.irfft(s*removal,axis=-1)*tr.N*tr.WINDOW
    estimate=np.zeros(len(x)+tr.N)
    for n,frame in enumerate(frames):estimate[(n+1)*tr.H:(n+1)*tr.H+tr.N]+=frame
    out=np.r_[np.zeros(tr.N),source][:len(source)]-estimate[:len(source)]
    return out

if __name__=='__main__':
    torch.set_num_threads(2);net=load(tr.Model(),model['layers']);group=load(g.Group(),model['impactLayers'])
    n=8192
    levels={'gunshot':0,'explosion':.15,'fragment':.15,'siren':.3}
    l,r=[render(wave(n,side),levels,net,group) for side in [False,True]]
    indices=[512,704,944,959,978,1009,1066,1182,1805,1941,2520,2687,3723,5831,5886,6100,7916,8109]
    path=tr.ROOT/'packages/engine/test/selective/components-quantized.json'
    tr.dump(path,{'modelSha256':hashlib.sha256(tr.MODEL.read_bytes()).hexdigest(),'levels':levels,'indices':indices,'left':l[indices].tolist(),'right':r[indices].tolist(),'rmsLeft':float(np.sqrt(np.mean(l*l))),'rmsRight':float(np.sqrt(np.mean(r*r)))})
