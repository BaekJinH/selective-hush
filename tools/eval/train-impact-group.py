"""Train the separate impact-group estimator and evaluate simultaneous selections on development stems."""
import argparse
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

spec=importlib.util.spec_from_file_location('base',Path(__file__).with_name('train-components.py'))
tr=importlib.util.module_from_spec(spec);spec.loader.exec_module(tr)
CENTER=(tr.EDGES[:-1]+tr.EDGES[1:]-1)/2
NATIVE=np.arange(tr.N//2+1)
LOW=np.maximum(0,np.minimum(tr.B-1,np.searchsorted(CENTER,NATIVE,side='right')-1))
HIGH=np.minimum(tr.B-1,LOW+1)
FRAC=np.maximum(0,(NATIVE-CENTER[LOW])/np.maximum(1,CENTER[HIGH]-CENTER[LOW])).astype('f')
GAINS=(0.,.15)

def detailed(m):
    short=np.zeros(m.shape[1],'f')
    long=short.copy()
    d=np.zeros((len(m),3,m.shape[1]),'f')
    for i,x in enumerate(m):
        d[i,0]=np.minimum(4,np.log1p(x/(.000012+short)))-math.log(2)
        d[i,1]=np.minimum(4,np.log1p(x/(.000012+long)))-math.log(2)
        short+=np.where(x>short,.13,.38)*(x-short)
        long+=np.where(x>long,.029,.24)*(x-long)
    near=(np.take(m,np.maximum(NATIVE-1,0),axis=1)+np.take(m,np.minimum(NATIVE+1,NATIVE[-1]),axis=1))*.5
    d[:,2]=np.minimum(4,np.log1p(m/(.000012+near)))-math.log(2)
    return d

class Group(nn.Module):
    def __init__(self):
        super().__init__()
        self.enc=nn.Linear(tr.B*3,48)
        self.near=nn.Linear(48*5,56)
        self.far=nn.Linear(56*4,48)
        self.out=nn.Linear(48+56+48,tr.B*4)
    def forward(self,x):
        a=self.enc(x).relu()
        b=self.near(torch.cat([tr.lag(a,i) for i in [0,1,3,8,20]],-1)).relu()
        c=self.far(torch.cat([tr.lag(b,i) for i in [0,1,5,16]],-1)).relu()
        return self.out(torch.cat((a,b,c),-1)).reshape(*x.shape[:2],4,tr.B)

def pool(bank,rng,i):
    bed,stems=tr.wave_scene(bank,rng)
    if i%5==0:
        # Encourage learning all three foregrounds over sustained speech/music.
        for c in tr.IDS[:3]:
            if c in stems:continue
            x=tr.pick_event(bank,c,rng)
            at=rng.integers(tr.H,int(tr.LENGTH*.57))
            y=np.zeros_like(bed);n=min(len(x),len(y)-at);y[at:at+n]=x[:n]
            y*=min(6,tr.rms(bed)/max(tr.rms(x),.008)*10**rng.uniform(-.65,.55))
            stems[c]=y
    fx=sum((x for c,x in stems.items() if c in tr.IDS[:3]),0)
    target=np.zeros_like(bed)+fx
    other=bed+sum((x for c,x in stems.items() if c not in tr.IDS[:3]),0)
    return other,target

def fit(bank,nexamples,steps,device):
    rng=np.random.default_rng(1811228);torch.manual_seed(1811228)
    stride=3;indices=np.arange(0,255,stride)
    K=len(indices)
    xs=np.empty((nexamples,tr.T,tr.B*3),'f2')
    details=np.empty((nexamples,tr.T,3,K),'i1')
    truth=np.empty((nexamples,tr.T,K),'u1')
    weights=np.empty_like(truth)
    for i in range(nexamples):
        other,target=pool(bank,rng,i)
        cap=min(1,.95/max(.01,np.max(abs(other+target))))
        other=other*cap;target=target*cap
        mix=tr.specgram(other+target)
        p=abs(tr.specgram(target))**2;bg=abs(tr.specgram(other))**2
        chosen=indices+i%stride
        # Sampling offset cycles by scene; inference uses every native FFT bin.
        xs[i]=tr.features(np.sqrt(tr.powers(mix)))
        details[i]=np.rint(detailed(abs(mix))[:,:,chosen]*30).astype('i1')
        truth[i]=np.rint(255*p[:,chosen]/(1e-16+p[:,chosen]+bg[:,chosen])).astype('u1')
        w=(p+bg+1e-14)**.32
        weights[i]=np.rint(30*np.minimum(8,w[:,chosen]/max(1e-9,w.mean()))).astype('u1')
        if i%1500==0:print('prepared group',i,flush=True)
    model=Group().to(device)
    opt=torch.optim.AdamW(model.parameters(),lr=.0018,weight_decay=.00005)
    for step in range(steps):
        ii=rng.integers(0,nexamples,56)
        x=torch.from_numpy(xs[ii]).to(device,dtype=torch.float32)
        d=torch.from_numpy(details[ii]).to(device,dtype=torch.float32)/30
        y=torch.from_numpy(truth[ii]).to(device,dtype=torch.float32)/255
        w=torch.from_numpy(weights[ii]).to(device,dtype=torch.float32)/30
        cc=indices[None,:]+(ii%stride)[:,None]
        lo=torch.from_numpy(LOW[cc]).to(device).long()[:,None,None,:].expand(-1,tr.T,4,-1)
        hi=torch.from_numpy(HIGH[cc]).to(device).long()[:,None,None,:].expand_as(lo)
        frac=torch.from_numpy(FRAC[cc]).to(device)[:,None,None,:]
        coarse=model(x)
        params=torch.gather(coarse,-1,lo)*(1-frac)+torch.gather(coarse,-1,hi)*frac
        predicted=params[:,:,0]+(d*torch.tanh(params[:,:,1:])*3).sum(2)
        loss=(w*(-1.4*y*F.logsigmoid(predicted)-(1-y)*F.logsigmoid(-predicted))).mean()
        opt.zero_grad(set_to_none=True);loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),4)
        for param in opt.param_groups:param['lr']=.00022+.0016*(1+math.cos(math.pi*step/steps))/2
        opt.step()
        if step%300==0:print('group step',step,float(loss.detach()),flush=True)
    torch.save(model.state_dict(),tr.WORK/'group.pt')
    return model

def cases(banks,rng):
    for cls in tr.IDS[:3]+['compound','clean','other']:
        for repeat in range(32):
            seed=tr.IDS[repeat%3] if cls=='compound' else tr.IDS[3+repeat%6] if cls=='other' else cls
            bed,stems=tr.wave_scene(banks,rng,seed)
            if cls=='compound':
                for c in tr.IDS[:3]:
                    if c in stems:continue
                    x=tr.pick_event(banks,c,rng)
                    at=round(tr.RATE*(.13+rng.uniform(.002,.032)))
                    y=np.zeros_like(bed);m=min(len(x),len(y)-at);y[at:at+m]=x[:m]
                    y*=min(8,10**rng.uniform(-.6,.6)*tr.rms(bed)/max(tr.rms(x),.008))
                    stems[c]=y
            if cls=='other':stems={k:v for k,v in stems.items() if k not in tr.IDS[:3]}
            scale=min(1,.94/max(.01,np.max(abs(bed+sum(stems.values(),0)))))
            yield cls,bed*scale,{c:x*scale for c,x in stems.items()}

def reconstruct(spectra,mask):
    frames=np.fft.irfft(spectra*mask,axis=-1)*tr.N*tr.WINDOW
    out=np.zeros(tr.LENGTH)
    for i,a in enumerate(frames):out[i*tr.H:i*tr.H+tr.N]+=a
    return out

def prepare(c,b,ss,net,group,device):
    mix=b+sum(ss.values(),0);s=tr.specgram(mix)
    x=tr.features(np.sqrt(tr.powers(s)))
    with torch.no_grad():
        t=torch.from_numpy(x[None]).to(device)
        base=net(t)[0].cpu().numpy()
        base[:,-1]+=.9
        e=np.exp(base-base.max(1,keepdims=True));base=e/e.sum(1,keepdims=True)
        base=base[:,:,LOW]*(1-FRAC)+base[:,:,HIGH]*FRAC
        v=group(t)[0].cpu().numpy()
        v=v[:,:,LOW]*(1-FRAC)+v[:,:,HIGH]*FRAC
        logit=v[:,0]+(3*np.tanh(v[:,1:])*detailed(abs(s))).sum(1)
    target=sum((ss[k] for k in tr.IDS[:3] if k in ss),np.zeros_like(b))
    other=b+sum((v for k,v in ss.items() if k not in tr.IDS[:3]),0)
    event=np.zeros(tr.LENGTH,dtype=bool);event[tr.N:-tr.N]=True
    first=event.copy()
    if np.max(abs(target))>1e-5:
        active=np.flatnonzero(abs(target)>np.max(abs(target))*.015)
        event[:]=False;first[:]=False
        for i in np.unique(active//240):event[i*240:min(tr.LENGTH,i*240+240)]=True
        first[active[0]:active[0]+960]=True
    return dict(cls=c,base=base,logit=logit,target=target,other=other,bed=b,
                tS=tr.specgram(target),bS=tr.specgram(b),oS=tr.specgram(other),event=event,first=first,
                alone=ss.get(c),aloneS=tr.specgram(ss[c]) if c in ss else None)

def delta(y,x,where):
    return 10*np.log10((np.sum(y[where]**2)+1e-14)/(np.sum(x[where]**2)+1e-14))

def measure(data,setting):
    strength,offset,temperature,protect_fragments=setting
    rows=[]
    for s in data:
        base=s['base'][:,:3].sum(1)
        p=1/(1+np.exp(-np.clip((s['logit']-offset)*temperature,-30,30)))
        alpha=strength
        if protect_fragments:
            alpha=alpha*(1-s['base'][:,2]/(base+1e-10))
        mask=base+alpha*(p-base)
        for gain in GAINS:
            keep=1-(1-gain)*mask
            row={'cls':s['cls'],'level':gain,
                 'backgroundDb':float(delta(reconstruct(s['bS'],keep),s['bed'],s['event'])),
                 'unselectedDb':float(delta(reconstruct(s['oS'],keep),s['other'],s['event']))}
            if s['cls'] not in ('other','clean'):
                y=reconstruct(s['tS'],keep)
                row['first20Db']=float(delta(y,s['target'],s['first']))
                row['wholeDb']=float(delta(y,s['target'],s['event']))
            if s['alone'] is not None and s['cls'] in tr.IDS[:3]:
                own=s['base'][:,tr.IDS.index(s['cls'])]/(base+1e-12)
                lone=1-(1-gain)*mask*own
                y=reconstruct(s['aloneS'],lone)
                row['singleTargetDb']=float(delta(y,s['alone'],s['event']))
                row['singleBedDb']=float(delta(reconstruct(s['bS'],lone),s['bed'],s['event']))
            rows.append(row)
    by={}
    for cls in tr.IDS[:3]+['compound','clean','other']:
        for gain in GAINS:
            group=[r for r in rows if r['cls']==cls and r['level']==gain]
            d={k:float(np.median([r[k] for r in group if k in r])) for k in group[0] if k not in ('cls','level')}
            d['n']=len(group)
            if cls not in ('other','clean'):
                d['joint']=sum(r['wholeDb']<=-6 and abs(r['backgroundDb'])<=1 for r in group)
                d['jointFirst']=sum(r['first20Db']<=-6 and abs(r['backgroundDb'])<=1 for r in group)
            by[f'{cls}/{gain:g}']=d
    return by,rows

def evaluate(net,group,banks,device):
    data=[prepare(c,b,s,net,group,device) for c,b,s in cases(banks['validation'],np.random.default_rng(8124911))]
    table=[]
    variants=[(0,0,1,False),(.65,.45,1,False),(1,-.65,1,False),(1,0,1,False),(1,.65,1,False),(1,1.25,1,False)]
    # The first head leaked into steady bed/debris. Sharpen uncertain posterior
    # ownership and retain the existing fragment allocation in this second family.
    variants+=[(1,v,t,True) for v in (.45,.95,1.45) for t in (2.0,4.0)]
    for strength,offset,temperature,protect_fragments in variants:
        scores,rows=measure(data,(strength,offset,temperature,protect_fragments))
        focus=[scores[c+'/0.15'] for c in ('gunshot','explosion','fragment','compound')]
        count=sum(x['joint']+x['jointFirst'] for x in focus)
        sep=sum(x['backgroundDb']-x['wholeDb'] for x in focus)
        rank=(scores['clean/0.15']['backgroundDb']>=-1 and scores['other/0.15']['unselectedDb']>=-1,count,sep)
        table.append({'strength':strength,'offset':offset,'temperature':temperature,'protectFragments':protect_fragments,'rank':rank,'scores':scores})
        print('group candidate',strength,offset,temperature,protect_fragments,rank,[(round(a['wholeDb'],2),round(a['backgroundDb'],2),a['joint']) for a in focus],flush=True)
    choice=max(table,key=lambda r:r['rank'])
    _,rows=measure(data,(choice['strength'],choice['offset'],choice['temperature'],choice['protectFragments']))
    tr.dump(tr.EVIDENCE/'joint-development.json',{'seed':8124911,'sourceSplit':'validation authors from training-sources.json','selectedClasses':tr.IDS[:3],'casesPerStratum':32,'criteria':'Prioritize clean and unrelated-source median changes within 1 dB, then maximize sum of joint >=6 dB target reduction and +/-1 dB bed successes in first20ms and whole event at 15% across shot, explosion, fragments and compounds. Break ties by target/bed contrast. 0% is reported on identical mixtures. All decisions before Chrome validation.','variants':table,'chosen':choice,'individual':rows})
    model=json.loads(tr.MODEL.read_bytes())
    model.pop('detail',None)
    model['impactBlend']=choice['strength'];model['impactOffset']=choice['offset']
    model['impactTemperature']=choice['temperature'];model['protectFragments']=choice['protectFragments']
    model['impactLayers']=[tr.pack(group.enc),tr.pack(group.near),tr.pack(group.far),tr.pack(group.out)] if choice['strength'] else []
    tr.MODEL.write_text(json.dumps(model,separators=(',',':'))+'\n',encoding='utf8')
    print('group final',choice['strength'],choice['offset'],hashlib.sha256(tr.MODEL.read_bytes()).hexdigest(),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--examples',type=int,default=7600);p.add_argument('--steps',type=int,default=2100);p.add_argument('--score-only',action='store_true');args=p.parse_args()
    torch.set_num_threads(4);device='cuda' if torch.cuda.is_available() else 'cpu'
    banks=tr.read_banks()
    net=tr.Model().to(device);net.load_state_dict(torch.load(tr.WORK/'net.pt',weights_only=True,map_location=device));net.eval()
    if args.score_only:
        group=Group().to(device);group.load_state_dict(torch.load(tr.WORK/'group.pt',weights_only=True,map_location=device))
    else:group=fit(banks['train'],args.examples,args.steps,device)
    group.eval();evaluate(net,group,banks,device)
