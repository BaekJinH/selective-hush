"""Frozen shipped weights: nine single-selector controls on the existing held-author dev bank."""
import importlib.util
from pathlib import Path
import numpy as np
import torch

spec=importlib.util.spec_from_file_location('parity',Path(__file__).with_name('component-parity.py'))
par=importlib.util.module_from_spec(spec);spec.loader.exec_module(par)
tr,g,model=par.tr,par.g,par.model

def run():
    torch.set_num_threads(2)
    net=par.load(tr.Model(),model['layers'])
    group=par.load(g.Group(),model['impactLayers'])
    bank=tr.read_banks()['validation']
    rng=np.random.default_rng(202611187)
    rows=[]
    for cls in tr.IDS:
        for case in range(24):
            bed,stems=tr.wave_scene(bank,rng,cls)
            target=stems[cls]
            other=bed+sum((y for c,y in stems.items() if c!=cls),0)
            mixture=other+target
            if np.max(abs(target))<1e-5:continue
            active=np.flatnonzero(abs(target)>np.max(abs(target))*.015)
            event=np.zeros(tr.LENGTH,dtype=bool);first=event.copy()
            for j in np.unique(active//240):event[j*240:(j+1)*240]=True
            event[:tr.N]=False;event[-tr.N:]=False
            first[active[0]:active[0]+960]=True
            spectra=tr.specgram(mixture);mag=abs(spectra)
            feat=torch.from_numpy(tr.features(np.sqrt(tr.powers(spectra)))[None])
            with torch.no_grad():
                head=net(feat)[0];head[:,-1]+=model['backgroundLogitOffset'];base=head.softmax(1).cpu().numpy()
                base=base[:,:,g.LOW]*(1-g.FRAC)+base[:,:,g.HIGH]*g.FRAC
                v=group(feat)[0].cpu().numpy();v=v[:,:,g.LOW]*(1-g.FRAC)+v[:,:,g.HIGH]*g.FRAC
                logit=v[:,0]+(3*np.tanh(v[:,1:])*g.detailed(mag)).sum(1)
            p=1/(1+np.exp(-np.clip((logit-model['impactOffset'])*model['impactTemperature'],-30,30)))
            orig=base[:,:3].sum(1)
            alpha=model['impactBlend']*(1-base[:,2]/(orig+1e-10)) if model['protectFragments'] else model['impactBlend']
            group_mask=orig+alpha*(p-orig)
            idx=tr.IDS.index(cls)
            owned=base[:,idx]*group_mask/(orig+1e-12) if idx<3 else base[:,idx]*(1-group_mask)/(1-orig+1e-12)
            st,so,sb=tr.specgram(target),tr.specgram(other),tr.specgram(bed)
            for level in [0,.15]:
                keep=1-(1-level)*owned
                y=g.reconstruct(st,keep)
                rows.append({'class':cls,'case':case,'level':level,'first20Db':float(g.delta(y,target,first)),
                             'targetDb':float(g.delta(y,target,event)),
                             'backgroundDb':float(g.delta(g.reconstruct(sb,keep),bed,event)),
                             'allOtherDb':float(g.delta(g.reconstruct(so,keep),other,event))})
    summary={}
    for cls in tr.IDS:
        for level in [0,.15]:
            v=[r for r in rows if r['class']==cls and r['level']==level]
            metrics={k:float(np.median([r[k] for r in v])) for k in ['first20Db','targetDb','backgroundDb','allOtherDb']}
            metrics['joint']=sum(r['targetDb']<=-6 and abs(r['allOtherDb'])<=1 for r in v);metrics['n']=len(v)
            summary[f'{cls}/{level:g}']=metrics
    import hashlib
    tr.dump(tr.EVIDENCE/'single-selectors.json',{'modelSha256':hashlib.sha256(tr.MODEL.read_bytes()).hexdigest(),
        'seed':202611187,'method':'Fixed shipped int8 weights, single selected class among nine. Exact phase of known reference stems. Original development author partition and the same base training-dev set. No settings changed. Each mixture scored at 0% and 15%. Joint counts require <=-6 dB target and all unselected components within +/-1 dB. First 20 ms relative to 1.5% isolated target peak. Stage predicts one shared gain field for each analyzed mono mixture, then applies the exact same field separately to reference stems.',
        'groups':summary,'individual':rows})
    for cls in tr.IDS:
        m=summary[cls+'/0.15'];print(cls,round(m['first20Db'],2),round(m['targetDb'],2),round(m['allOtherDb'],2),m['joint'])

if __name__=='__main__': run()
