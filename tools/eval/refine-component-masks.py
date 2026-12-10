"""Select the causal detail correction on held-author development mixtures before Chrome QA."""
import importlib.util
import hashlib
import json
from pathlib import Path
import numpy as np
import torch

spec=importlib.util.spec_from_file_location('components',Path(__file__).with_name('train-components.py'))
tr=importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)

def detail(probs, power, settings):
    """Refine the three impact masks on native bins using a strictly causal estimate of the bed."""
    center=(tr.EDGES[:-1]+tr.EDGES[1:]-1)/2
    k=np.arange(tr.N//2+1)
    q=np.stack([[np.interp(k,center,p) for p in frame] for frame in probs])
    if not settings['strength']:return q[:,:-1]
    strength=settings['strength']
    # One shared impact allocation leaves the other six source masks untouched.
    mag=np.sqrt(power)
    mean=np.sum(q[:,:3]*mag[:,None,:],axis=-1)/(np.sum(mag,axis=-1)[:,None]+1e-10)
    group=q[:,:3].sum(axis=1)
    peak=np.max(np.where(mag > .25*mag.mean(1,keepdims=True),group,0),axis=1)
    conf=np.clip((np.maximum(mean.sum(1),.7*peak)-settings['floor'])/.48,0,1)
    membership=np.power(q[:,:3]+.5*mean[:,:,None],settings['sharp'])
    membership/=membership.sum(axis=1,keepdims=True)+1e-12
    unselected=q[:,3:-1].sum(axis=1)
    bed=np.zeros(power.shape[1],'f')
    for t,row in enumerate(power):
        novel=np.clip(1-settings['bed']*bed/(row+1e-16),0,1)
        assigned=np.maximum(group[t]*(.25+.75*novel),novel*conf[t]*(1-unselected[t]))
        q[t,:3]=(1-strength)*q[t,:3] + strength*membership[t]*assigned
        up=.075*(1-.85*conf[t])
        bed+=np.where(row>bed,up,.26)*(row-bed)
    return q[:,:-1]

def collect(net,bank,device):
    rng=np.random.default_rng(202611187)
    all_cases=[]
    for group in tr.IDS+['clean']:
        for rep in range(24):
            bed,stems=tr.wave_scene(bank,rng,group)
            if group!='clean' and (group not in stems or np.max(abs(stems[group]))<1e-5):continue
            mixture=bed+sum(stems.values(),0)
            spectra=tr.specgram(mixture)
            feat=tr.features(np.sqrt(tr.powers(spectra)))
            with torch.no_grad():logits=net(torch.from_numpy(feat[None]).to(device))[0].cpu().numpy()
            target=stems.get(group)
            if target is not None:
                sel=np.flatnonzero(abs(target)>max(np.max(abs(target))*.015,1e-5))
                if not len(sel):continue
                event=np.zeros(tr.LENGTH,dtype=bool)
                for pos in np.unique(sel//240):event[pos*240:min(tr.LENGTH,pos*240+240)]=True
                event[:tr.N]=False;event[-tr.N:]=False
                first=np.zeros(tr.LENGTH,dtype=bool);first[sel[0]:sel[0]+960]=True
            else:
                event=np.zeros(tr.LENGTH,dtype=bool);event[tr.N:-tr.N]=True
                first=event
            all_cases.append({'group':group,'logits':logits,'power':abs(spectra)**2,'bed':bed,'bedS':tr.specgram(bed),'target':target,'targetS':None if target is None else tr.specgram(target),'extra':[(c,x,tr.specgram(x)) for c,x in stems.items() if c!=group], 'event':event,'first':first})
    return all_cases

def measure(cases,settings):
    rows=[]
    for case in cases:
        group=case['group']
        logits=case['logits'].copy();logits[:,-1]+=settings['offset']
        e=np.exp(logits-np.max(logits,axis=1,keepdims=True))
        p=e/e.sum(axis=1,keepdims=True)
        mask=detail(p,case['power'],settings)
        selected=group if group!='clean' else 'gunshot'
        g=1-.85*mask[:,tr.IDS.index(selected)]
        def render(s):
            x=np.fft.irfft(s*g,axis=-1)*tr.N*tr.WINDOW
            out=np.zeros(tr.LENGTH)
            for t,f in enumerate(x):out[t*tr.H:t*tr.H+tr.N]+=f
            return out
        def delta(y,x,ok):
            return float(10*np.log10((np.sum(y[ok]**2)+1e-14)/(np.sum(x[ok]**2)+1e-14)))
        event=case['event']
        r={'class':group,'backgroundDb':delta(render(case['bedS']),case['bed'],event)}
        if case['target'] is not None:
            y=render(case['targetS'])
            r.update(targetDb=delta(y,case['target'],event),first20msDb=delta(y,case['target'],case['first']))
        if case['extra']:
            r['otherDb']=[{'class':c,'gainDb':delta(render(s),x,event)} for c,x,s in case['extra']]
        rows.append(r)
    metrics={}
    for group in tr.IDS+['clean']:
        xs=[r for r in rows if r['class']==group]
        metrics[group]={'n':len(xs),'backgroundDb':float(np.median([x['backgroundDb'] for x in xs]))}
        if group!='clean':
            metrics[group].update({k:float(np.median([x[k] for x in xs])) for k in ('targetDb','first20msDb')})
            metrics[group]['joint']=sum(x['targetDb']<=-6 and abs(x['backgroundDb'])<=1 for x in xs)
    return metrics,rows

def run():
    banks=tr.read_banks();device='cuda' if torch.cuda.is_available() else 'cpu'
    net=tr.Model().to(device);net.load_state_dict(torch.load(tr.WORK/'net.pt',weights_only=True,map_location=device));net.eval()
    cases=collect(net,banks['validation'],device)
    table=[]
    for offset in [0,.9]:
        for strength,bed,sharp,floor in [(0,1,1,.1),(.75,1.3,1.35,.13),(1.,1.9,1.7,.18),(1.,.95,1.7,.09)]:
            setting=dict(offset=offset,strength=strength,bed=bed,sharp=sharp,floor=floor)
            metrics,rows=measure(cases,setting)
            # Prefer a clean background within 1 dB. Then reward joint focal
            # cases, and separation of the focal foreground from its actual bed.
            focus=tr.IDS[:3]
            joint=sum(metrics[c]['joint'] for c in focus)
            differential=sum(min(8,metrics[c]['backgroundDb']-metrics[c]['targetDb']) for c in focus)/3
            rank=(metrics['clean']['backgroundDb']>=-1,
                  joint+2*differential + .15*sum(metrics[c]['joint'] for c in tr.IDS[3:]))
            table.append({'setting':setting,'classes':metrics,'rank':rank})
            print(setting,rank,[(c,round(metrics[c]['targetDb'],2),round(metrics[c]['backgroundDb'],2),metrics[c]['joint']) for c in focus],flush=True)
    chosen=max(table,key=lambda x:x['rank'])
    info,rows=measure(cases,chosen['setting'])
    tr.dump(tr.EVIDENCE/'detail-development.json',{'criteria':'Fixed author-partitioned dev only. Prefer clean median within 1 dB, then rank by focal joint successes, selected-to-background separation and other-class joint successes. All single-selector tests use 15 percent target gain. First 20 ms starts at 1.5 percent of each reference target peak.','variants':table,'chosen':chosen,'individual':rows})
    model=json.loads(tr.MODEL.read_bytes())
    model['backgroundLogitOffset']=chosen['setting']['offset'];model['detail']=chosen['setting']
    tr.MODEL.write_text(json.dumps(model,separators=(',',':'))+'\n',encoding='utf8')
    print('Selected',chosen['setting'],hashlib.sha256(tr.MODEL.read_bytes()).hexdigest(),flush=True)
if __name__=='__main__':run()
