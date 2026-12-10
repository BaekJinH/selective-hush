"""Fit causal per-class spectral masks from the existing author-partitioned development bank."""
import argparse
import base64
import hashlib
import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import torch
from scipy import signal
from torch import nn
from torch.nn import functional as F

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / 'work/component-training'
EVIDENCE = ROOT / 'eval/component-preview'
MODEL = ROOT / 'packages/engine/src/component-mask-v1.json'
IDS = ['gunshot','explosion','fragment','glass_break','dog_bark','scream','chewing','siren','baby_cry']
N, H, RATE, T = 512, 256, 48000, 88
LENGTH = (T-1)*H + N
EDGES = np.unique(np.rint(np.geomspace(1,258,76)-1).astype(int))
B = len(EDGES)-1
WINDOW = np.sin(np.pi*(np.arange(N)+.5)/N).astype('f')
# Registered by the independent Chrome QA owner before training. Metadata only.
EXCLUDED_IDS = {'855654','519623','210102','811927','351963','67307','330847','364662'}
EXCLUDED_AUTHORS = {s.casefold() for s in ['serøutōnin//deprivəd','nathanchurchyard','GrayJoy','claywh','CLaforet','nicStage','thatjeffcarter','TOC1']}
spec = importlib.util.spec_from_file_location('development', Path(__file__).with_name('train-context-gunshot.py'))
dev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dev)

def specgram(x):
    frames = np.lib.stride_tricks.sliding_window_view(x, N)[::H]
    return np.fft.rfft(frames*WINDOW,axis=-1).astype('F') / N

def powers(s):
    p = (s.real*s.real + s.imag*s.imag)
    return (np.add.reduceat(p,EDGES[:-1],axis=-1)/np.diff(EDGES)).astype('f')

def dump(path, value):
    path.parent.mkdir(exist_ok=True,parents=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False)+'\n',encoding='utf8')

def read_banks():
    rows=json.loads((ROOT/'fixtures/selective-context-dev/sources-expanded.json').read_bytes())['sources']
    banks={k:{i:[] for i in IDS+['bed']} for k in ('train','validation')}
    roster=[]
    for row in rows:
        source_id=row['source'].strip('/').split('/')[-1]
        if row['author'].casefold() in EXCLUDED_AUTHORS or source_id in EXCLUDED_IDS:continue
        group={'shot':'gunshot','explosion':'explosion','bed':'bed'}.get(row['kind'],Path(row['file']).name.split('-')[0])
        if group not in banks['train']:continue
        path=ROOT/row.get('originalFile',row.get('originalPath',row['file']))
        sha=row.get('originalSha256',row['sha256'])
        if hashlib.sha256(path.read_bytes()).hexdigest()!=sha:raise RuntimeError(f'Changed source {path}')
        cache=ROOT/'work/context-training/audio'/(sha+'.npy')
        if cache.exists():
            x=np.load(cache).astype('f',copy=False)
        else:
            import subprocess
            raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-i',str(path),'-ar',str(RATE),'-ac','1','-f','f32le','-'])
            x=np.frombuffer(raw,'<f4')
        if len(x)<N:continue
        if group=='bed':
            x=x[:60*RATE]
        else:
            # Use the strongest part of each original; filenames label the recording, not every second.
            block=240
            envelope=np.mean(x[:len(x)//block*block].reshape(-1,block)**2,axis=1)
            k=int(np.argmax(envelope))*block
            pad=round(RATE*(.9 if group not in ('gunshot','explosion') else .35))
            x=x[max(0,k-pad):min(len(x),k+pad*2)]
        if np.max(abs(x))<1e-6:continue
        banks[row['partition']][group].append(x)
        roster.append({**{k:row[k] for k in ['source','title','author','license','partition']},'group':group,'path':str(path.relative_to(ROOT).as_posix()),'sha256':sha})
    train_authors={r['author'].casefold() for r in roster if r['partition']=='train'}
    val_authors={r['author'].casefold() for r in roster if r['partition']=='validation'}
    assert not train_authors & val_authors,train_authors&val_authors
    dump(EVIDENCE/'training-sources.json',{'roster':roster,'sourceManifest':'fixtures/selective-context-dev/sources-expanded.json','generated':['Synthetic resonant metal impacts with several band-limited noise components, onset spacings and decay times for fragment. No source-isolated real fragment stems used.','Original synthesized music and percussive negative controls from previous development generators.'],'excludedChromeIds':sorted(EXCLUDED_IDS),'excludedChromeAuthors':sorted(EXCLUDED_AUTHORS),'protectedAudioOpened':False})
    return banks

def rms(x):return np.sqrt(np.mean(x*x)+1e-12)
def unit(x):return x/max(np.max(abs(x)),1e-6)

def generate_bed(bank,rng,n):
    if rng.random()<.14:
        x=dev.broad_percussion(rng,n) if rng.random()<.5 else dev.old.synthetic_music(rng,n)
    else:
        x=bank['bed'][rng.integers(len(bank['bed']))]
        j=rng.integers(max(1,len(x)-n+1))
        x=x[j:j+n]
        if len(x)<n:x=np.pad(x,(0,n-len(x)))
    return unit(np.asarray(x,dtype='f'))

def pick_event(bank,c,rng):
    if c=='fragment':
        return dev.tail_pair(rng)[1]
    x=bank[c][rng.integers(len(bank[c]))]
    width=round(RATE*rng.uniform(.10,.44))
    if c=='gunshot':width=round(RATE*rng.uniform(.06,.28))
    if c=='explosion':width=round(RATE*rng.uniform(.18,.70))
    if c in ('gunshot','explosion') or len(x)<width:
        k=max(0,int(np.argmax(abs(x)))-round(RATE*rng.uniform(.001,.014)))
    else:
        k=rng.integers(max(1,len(x)-width+1))
    y=x[k:k+width]
    if np.max(abs(y),initial=0)<1e-5:
        k=max(0,int(np.argmax(abs(x)))-width//5)
        y=x[k:k+width]
    if len(y)>6:
        y=y.copy()
        y[:4]*=np.linspace(0,1,4,dtype='f')
        m=min(len(y)//3,200)
        y[-m:]*=np.linspace(1,0,m,dtype='f')
    return unit(y)

def wave_scene(bank,rng,forced=None):
    bed=generate_bed(bank,rng,LENGTH)
    if rng.random()<.40:bed=unit(bed+.55*generate_bed(bank,rng,LENGTH))
    bed=(bed*rng.uniform(.05,.7)).astype('f')
    stems={}
    if forced=='clean' or (forced is None and rng.random()<.19):
        return bed,stems
    first=forced or rng.choice(IDS,p=[.23,.18,.13,.08,.08,.08,.07,.075,.075])
    groups=[first]
    if rng.random()<.44:
        if first=='gunshot' and rng.random()<.66:
            groups.append(rng.choice(['fragment','explosion']))
        else:
            groups.append(rng.choice([c for c in IDS if c!=first]))
    for c in groups:
        x=pick_event(bank,c,rng)
        if not len(x):continue
        y=np.zeros(LENGTH,'f')
        at=int(rng.uniform(.01,.53)*LENGTH)
        if forced is not None:at=round(.13*RATE)
        m=min(len(x),LENGTH-at)
        y[at:at+m]+=x[:m]
        if c in ('gunshot','fragment') and rng.random()<.5:
            j=at
            for _ in range(rng.integers(1,4)):
                j+=round(rng.uniform(.045,.12)*RATE)
                if j>=LENGTH:break
                m=min(len(x),LENGTH-j)
                y[j:j+m]+=rng.uniform(.35,1)*x[:m]
        # Active segment amplitude spans quiet foreground to much louder than the bed.
        y*= min(12,10**(rng.uniform(-12,15)/20)*max(rms(bed),.01)/max(rms(x),.005))
        stems[c]=y
    scale=min(1,.9/max(np.max(abs(bed+sum(stems.values(),0))),.01))
    return bed*scale,{c:x*scale for c,x in stems.items()}

def features(m):
    avg=m.mean(axis=-1,keepdims=True)
    # Relative rise over a strictly causal per-band envelope gives the first
    # frame access to newly arrived energy without another lookahead.
    prev=np.zeros(B,'f')
    rise=np.empty_like(m)
    for t,row in enumerate(m):
        rise[t]=np.minimum(4,np.log1p(row/(.00003+prev)))
        prev+=np.where(row>prev,.10,.36)*(row-prev)
    return np.concatenate((np.log1p(1700*m),np.log1p(3*m/(.00001+avg)),rise),axis=-1).astype('f')

def example(bank,rng,forced=None):
    bed,stems=wave_scene(bank,rng,forced)
    mix=bed+sum(stems.values(),0)
    truth=np.zeros((T,len(IDS)+1,B),dtype='f')
    truth[:,len(IDS)]=powers(specgram(bed))
    for c,s in stems.items(): truth[:,IDS.index(c)]=powers(specgram(s))
    f=features(np.sqrt(powers(specgram(mix))))
    return f,truth

def lag(x,k):
    if k==0:return x
    return F.pad(x[:,:-k,:],(0,0,k,0))

class Model(nn.Module):
    def __init__(self):
        super().__init__()
        self.enc=nn.Linear(B*3,56)
        self.near=nn.Linear(56*5,72)
        self.far=nn.Linear(72*4,72)
        self.out=nn.Linear(56+72+72,(len(IDS)+1)*B)
    def forward(self,x):
        a=self.enc(x).relu()
        b=self.near(torch.cat([lag(a,i) for i in [0,1,3,8,20]],-1)).relu()
        c=self.far(torch.cat([lag(b,i) for i in [0,1,5,16]],-1)).relu()
        return self.out(torch.cat((a,b,c),dim=-1)).reshape(*a.shape[:2],len(IDS)+1,B)

def pack(layer):
    w=layer.weight.detach().cpu().numpy()
    scales=np.maximum(1e-8,np.max(abs(w),axis=1)/127)
    weights=np.rint(w/scales[:,None]).astype('i1')
    return {'input':w.shape[1],'output':w.shape[0],'scale':scales.tolist(),'bias':layer.bias.detach().cpu().tolist(),'weight':base64.b64encode(weights.tobytes()).decode()}

def score(net,bank,device,offset):
    rng=np.random.default_rng(202611187)
    rows=[]
    nbin=N//2+1
    for group in IDS+['clean']:
        for _ in range(24):
            bed,stems=wave_scene(bank,rng,group)
            mix=bed+sum(stems.values(),0)
            f=features(np.sqrt(powers(specgram(mix))))
            with torch.no_grad():
                logits=net(torch.from_numpy(f[None]).to(device))[0]
                logits[:,-1]+=offset
                probs=logits.softmax(1).cpu().numpy()
            selected=group if group!='clean' else 'gunshot'
            # A continuous per-band interpolation matches the native renderer.
            center=(EDGES[:-1]+EDGES[1:]-1)/2
            mask=np.stack([np.interp(np.arange(nbin),center,p) for p in probs[:,IDS.index(selected)]])
            gains=1-.85*mask
            def render(stem):
                spectra=specgram(stem)*gains
                frames=np.fft.irfft(spectra,axis=-1)*N*WINDOW
                out=np.zeros(LENGTH)
                for t,frame in enumerate(frames):out[t*H:t*H+N]+=frame
                return out
            target=stems.get(selected)
            event=np.zeros(LENGTH,dtype=bool);event[N:-N]=True
            if target is not None:
                threshold=max(np.max(abs(target))*.015,.0001)
                at=np.flatnonzero(abs(target)>threshold)
                if not len(at):continue
                event[:]=False
                # Restrict to intervals with meaningful target energy to measure overlapping bed.
                for pos in np.unique(at//240):event[pos*240:min(LENGTH,pos*240+240)]=True
                event[:N]=False;event[-N:]=False
                first=np.zeros(LENGTH,dtype=bool);first[at[0]:at[0]+round(.02*RATE)]=True
            def change(x,out,where):
                return 10*np.log10((np.sum(out[where]**2)+1e-14)/(np.sum(x[where]**2)+1e-14))
            b=change(bed,render(bed),event)
            rec={'class':group,'backgroundDb':float(b)}
            if target is not None:
                y=render(target)
                rec.update(targetDb=float(change(target,y,event)),first20msDb=float(change(target,y,first)))
            rows.append(rec)
    by={}
    for group in IDS+['clean']:
        subset=[r for r in rows if r['class']==group]
        by[group]={k:round(float(np.median([r[k] for r in subset])),4) for k in subset[0] if k!='class'}
        by[group]['n']=len(subset)
        if group!='clean':by[group]['joint']=sum(r['targetDb']<=-6 and abs(r['backgroundDb'])<=1 for r in subset)
    return by

def fit(steps,examples):
    torch.set_num_threads(4);torch.manual_seed(18112026)
    rng=np.random.default_rng(18112026)
    WORK.mkdir(exist_ok=True,parents=True)
    banks=read_banks()
    device='cuda' if torch.cuda.is_available() else 'cpu'
    net=Model().to(device)
    opt=torch.optim.AdamW(net.parameters(),lr=.0018,weight_decay=.00004)
    # Compact in-memory supervised corpus. Samples outside known labels map to the background.
    xs=np.empty((examples,T,3*B),'f2')
    ys=np.empty((examples,T,len(IDS)+1,B),'u1')
    ws=np.empty((examples,T,B),'f2')
    for i in range(examples):
        f,p=example(banks['train'],rng)
        total=np.sum(p,axis=1)
        prob=p/(1e-16+total[:,None,:])
        xs[i]=f;ys[i]=np.rint(prob*255).astype('u1')
        weight=np.power(total+1e-14,.32)
        ws[i]=np.minimum(8,weight/(1e-10+weight.mean()))
        if i%1000==0:print('prepared',i,flush=True)
    # CPU-backed tensors keep GPU usage limited to minibatches.
    print('training',device,'features',B,'examples',examples,flush=True)
    for step in range(steps):
        idx=rng.integers(0,examples,48)
        x=torch.from_numpy(xs[idx]).to(device,dtype=torch.float)
        p=torch.from_numpy(ys[idx]).to(device,dtype=torch.float)/255
        w=torch.from_numpy(ws[idx]).to(device,dtype=torch.float)
        logits=net(x)
        loss=-(F.log_softmax(logits,2)*p).sum(2)
        # Count source-active bands more strongly at foreground onset and
        # teach the model to allocate minority energy in a loud bed.
        weight=1+.7*p[:,:,:-1].sum(2).sqrt()
        loss=(loss*w*weight).mean()
        opt.zero_grad(set_to_none=True);loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),4)
        for pg in opt.param_groups:pg['lr']=.00025+.00155*(1+math.cos(math.pi*step/steps))/2
        opt.step()
        if step%150==0:print('step',step,'loss',float(loss.detach()),flush=True)
    torch.save(net.state_dict(),WORK/'net.pt')
    return net,banks,device

def finish(net,banks,device):
    net.eval()
    table=[]
    for offset in [-1.2,0,.9]:
        stats=score(net,banks['validation'],device,offset)
        # Rank by joint success across nine classes with additional weight on focal impact classes.
        # For ties protect clean music/speech before stronger estimated attenuation.
        joint=sum(stats[c]['joint']*(2 if c in IDS[:3] else 1) for c in IDS)
        key=(int(stats['clean']['backgroundDb'] >= -1),joint,stats['clean']['backgroundDb'])
        table.append({'backgroundLogitOffset':offset,'byClass':stats,'rank':key})
        print('candidate',offset,key,{c:stats[c] for c in IDS[:3]},flush=True)
    chosen=max(table,key=lambda v:v['rank'])
    dump(EVIDENCE/'training-dev.json',{'sampleRate':RATE,'frame':N,'hop':H,'registeredSettings':[ -1.2,0,.9],'trainSeed':18112026,'validationSeed':202611187,'mixedDevelopmentCasesPerClass':24,'gain':.15,'calibration':'Author-held-apart development, overlapping selected/unselected and protected background. Focal classes weighted twice in count of joint target <= -6 dB and background +/-1 dB successes. Prioritize clean-background median >=-1 dB. First 20 ms starts at 1.5 percent peak. No Chrome QA scoring for model selection.','candidates':table,'selectedOffset':chosen['backgroundLogitOffset']})
    model={'format':1,'rate':RATE,'size':N,'classes':IDS,'edges':EDGES.tolist(),'backgroundLogitOffset':chosen['backgroundLogitOffset'],'layers':[pack(net.enc),pack(net.near),pack(net.far),pack(net.out)]}
    MODEL.write_text(json.dumps(model,separators=(',',':'))+'\n',encoding='utf8')
    print('wrote',MODEL,len(MODEL.read_bytes()),hashlib.sha256(MODEL.read_bytes()).hexdigest(),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--steps',type=int,default=2600);p.add_argument('--examples',type=int,default=10500);p.add_argument('--score-only',action='store_true');a=p.parse_args()
    if a.score_only:
        banks=read_banks();device='cuda' if torch.cuda.is_available() else 'cpu';net=Model().to(device);net.load_state_dict(torch.load(WORK/'net.pt',weights_only=True,map_location=device))
    else:net,banks,device=fit(a.steps,a.examples)
    finish(net,banks,device)
