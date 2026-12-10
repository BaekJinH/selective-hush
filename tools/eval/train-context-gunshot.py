"""Train a full-band report-context mask on earlier development recordings only.

The separately declared original-source manifest preserves author-level partitions.
Independent explosions and impacts belong to the background. The same generated
tail material also occurs after gun reports, where it belongs to the target.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import math
import subprocess
import time
from pathlib import Path

import numpy as np
import torch
from scipy.signal import butter, sosfilt
from torch import nn
from torch.nn import functional as F

spec = importlib.util.spec_from_file_location("layered", Path(__file__).with_name("train-layered-gunshot.py"))
old = importlib.util.module_from_spec(spec)
spec.loader.exec_module(old)
RATE = 48000
FFT = 1024
HOP = 512
FREQUENCIES = np.r_[np.arange(129)*62.5, np.arange(33,97)*250.]
BINS = len(FREQUENCIES)
NEAR = [-8,-4,-2,-1,0,1,2,4]
FAR = [-48,-24,-12,-6,-2,0]
FRAMES = 160
SAMPLES = (FRAMES+1)*HOP
SEED = 111177
EVIDENCE = Path("eval/selective-context")
MANIFEST = Path("fixtures/selective-context-dev/sources.json")
MODEL = Path("packages/engine/src/gunshot-mask-v4.json")
GROUPS = ("embedding","near","far","out")
old.RATE = RATE


def save(path,data,compact=False):
    old.earlier.save(path,data,compact=compact)


def load_banks(manifest=MANIFEST):
    info=json.loads(Path(manifest).read_bytes())
    rows=info["sources"] if isinstance(info,dict) else info
    banks={p:{k:[] for k in ("shot","bed","distractor","explosion")} for p in ("train","validation")}
    for r in rows:
        if r.get("partition") not in banks: continue
        path=Path(r.get("originalFile",r.get("originalPath",r.get("file"))))
        expected=r.get("originalSha256",r.get("sha256"))
        assert hashlib.sha256(path.read_bytes()).hexdigest()==expected,path
        cache=Path("work/context-training/audio")/(expected+".npy")
        if cache.exists():
            x=np.load(cache)
        else:
            raw=subprocess.check_output(["ffmpeg","-nostdin","-v","error","-i",str(path),"-ar",str(RATE),"-ac","1","-f","f32le","-"])
            x=np.frombuffer(raw,"<f4").copy()
            cache.parent.mkdir(parents=True,exist_ok=True)
            np.save(cache,x)
        # Whole original recordings retain native-frequency speech and firearm
        # tails. Restrict very long backgrounds to 75 s to keep local RAM bounded.
        if r["kind"]=="shot":
            power=np.convolve(x*x,np.ones(384)/384,"valid")
            peak=int(np.argmax(power))
            x=x[max(0,peak-1200):min(len(x),peak+int(.8*RATE))]
        elif r["kind"]=="explosion":
            power=np.convolve(x*x,np.ones(512)/512,"valid")
            peak=int(np.argmax(power))
            x=x[max(0,peak-1200):min(len(x),peak+int(1.3*RATE))]
        elif len(x)>75*RATE:
            x=x[:75*RATE]
        if np.max(abs(x),initial=0)>1e-5:
            banks[r["partition"]][r["kind"]].append(x)
    assert all(all(group for group in bank.values()) for bank in banks.values())
    return banks,rows


def normalize(x): return x/max(np.max(abs(x),initial=0),1e-6)
def rms(x): return max(1e-6,float(np.sqrt(np.mean(x*x))))
def choose(bank,rng): return bank[int(rng.integers(len(bank)))]
def add(dst,src,at,gain=1): old.add(dst,src,at,gain)


def spectral_eq(x,rng):
    # Native full-band sources retain energy above 8 kHz. Random shelves and
    # resonances vary recording tone without inventing an 8 kHz discontinuity.
    return old.earlier.eq(x,rng)


def tail_pair(rng):
    n=int(RATE*rng.uniform(.22,.54))
    t=np.arange(n)/RATE
    low=sosfilt(butter(2,rng.uniform(100,900),fs=RATE,output="sos"),rng.normal(size=n))
    boom=normalize(low)*np.minimum(1,t/.003)*np.exp(-t/rng.uniform(.025,.12))
    fragments=np.zeros(n)
    for _ in range(int(rng.integers(2,9))):
        at=int(RATE*rng.uniform(.001,.17))
        width=int(RATE*rng.uniform(.012,.095))
        tx=np.arange(width)/RATE
        band=float(rng.uniform(1800,17000))
        q=rng.uniform(.12,.7)
        metallic=np.sin(2*np.pi*band*tx)+q*np.sin(2*np.pi*min(22500,band*rng.uniform(1.07,1.7))*tx)
        metallic+=rng.uniform(.15,.75)*rng.normal(size=width)
        metallic*=np.exp(-tx/rng.uniform(.002,.025))
        add(fragments,metallic,at,rng.uniform(.15,.65))
    return normalize(boom).astype(np.float32),normalize(fragments).astype(np.float32)


def firearm(bank,rng):
    src=choose(bank["shot"],rng)
    pitch=rng.uniform(.78,1.28)
    src=np.interp(np.arange(0,len(src),pitch),np.arange(len(src)),src)
    power=np.convolve(src*src,np.ones(384)/384,"valid")
    peak=int(np.argmax(power))
    at=max(0,peak-int(rng.uniform(.003,.014)*RATE))
    src=src[at:at+int(RATE*rng.uniform(.13,.5))]
    return normalize(spectral_eq(src,rng)).astype(np.float32)


def broad_percussion(rng,n):
    """Independent colored drum/hat families; no evaluation or unit waveform."""
    timebase=np.arange(n)/RATE
    bed=np.zeros(n,np.float32);hits=bed.copy()
    for _ in range(int(rng.integers(1,6))):
        bed+=rng.uniform(.025,.22)*np.sin(2*np.pi*rng.uniform(65,2300)*timebase+rng.uniform(-3,3))
    family=int(rng.integers(5))
    gap=rng.uniform(.055,.46)*RATE
    at=int(rng.uniform(0,.5)*RATE)
    reuse=rng.random()<.5
    sample=None
    while at<n:
        if sample is None or not reuse:
            decay=rng.uniform(.004,.080)
            width=int(RATE*min(.24,decay*rng.uniform(2.5,5.5)))
            t=np.arange(width)/RATE
            z=rng.standard_normal(width) if rng.random()<.5 else rng.uniform(-1,1,width)
            if family==1:z=sosfilt(butter(2,rng.uniform(1200,12000),fs=RATE,btype="lowpass",output="sos"),z)
            elif family==2:z=sosfilt(butter(2,rng.uniform(800,10000),fs=RATE,btype="highpass",output="sos"),z)
            elif family==3:z=sosfilt(butter(2,[rng.uniform(80,1500),rng.uniform(2400,18000)],fs=RATE,btype="bandpass",output="sos"),z)
            elif family==4:z=np.diff(z,prepend=0)
            if rng.random()<.3:z+=rng.uniform(.05,.35)*np.sin(2*np.pi*rng.uniform(90,6000)*t)
            sample=normalize(z)*np.exp(-t/decay)
        add(hits,sample,at,rng.uniform(.5,1.3))
        at+=int(gap*rng.uniform(.85,1.15))
    hits*=10**(rng.uniform(-8,16)/20)*rms(bed)/rms(hits)
    return bed+hits


def scene(bank,rng,n=SAMPLES,kind=None,refine=False,broad_percussion_negative=False):
    """Return separately known body, fragments, linked boom, and background."""
    pool=(["compound"]*3+["gunfire"]*2+["independent"]*2+["real-explosion-pure"]*3+["real-explosion-mixed"]*2+["clean"]+["percussion"]*2
          if refine else ["compound","compound","compound","gunfire","independent","independent","clean","percussion"])
    kind=choose(pool,rng) if kind is None else kind
    bed=spectral_eq(old.earlier.crop(choose(bank["bed"],rng),n,rng),rng)
    bed/=rms(bed)
    if rng.random()<.32:
        second=old.earlier.crop(choose(bank["bed"],rng),n,rng)
        bed+=rng.uniform(.2,1.2)*second/rms(second)
    if rng.random()<.42:
        music=old.synthetic_music(rng,n)
        if rng.random()<.25: bed=music/rms(music)
        else: bed+=rng.uniform(.25,1.2)*music/rms(music)
    if rng.random()<.22:
        noise=old.earlier.crop(choose(bank["distractor"],rng),n,rng)
        bed+=rng.uniform(.3,1.4)*noise/rms(noise)
    if kind=="percussion":
        noise=broad_percussion(rng,n) if broad_percussion_negative else old.noise_percussion(rng,n)
        if rng.random()<.60: bed=noise/rms(noise)
        else: bed+=rng.uniform(.5,2)*noise/rms(noise)
    body=np.zeros(n,np.float32);fragments=body.copy();boom=body.copy()
    if kind.startswith("real-explosion"):
        explosive=np.zeros(n,np.float32)
        sample=normalize(choose(bank["explosion"],rng))
        at=int(rng.uniform(.02,min(n/RATE-.12,1.1))*RATE)
        count=int(rng.choice([1,1,1,2,3]))
        for _ in range(count):
            if at>=n:break
            add(explosive,sample,at,rng.uniform(.65,1.1))
            at+=int(RATE*rng.uniform(.18,.8))
        if kind.endswith("pure"):bed.fill(0)
        explosive*=10**(rng.uniform(-5,18)/20)/rms(explosive)
        bed+=explosive
        gain=10**(rng.uniform(-24,-1)/20)/max(np.max(abs(bed)),1e-6)
        return body,fragments,boom,(bed*gain).astype(np.float32)
    active=kind in ("compound","gunfire")
    # Both linked and independent scenes draw from exactly this tail distribution.
    # A tail's spectrum alone is therefore not a valid target cue.
    if active or kind=="independent":
        shot=firearm(bank,rng) if active else None
        low,high=tail_pair(rng)
        if rng.random()<.60:
            raw=choose(bank["explosion"],rng)
            shift=rng.uniform(.85,1.15)
            raw=np.interp(np.arange(0,len(raw),shift),np.arange(len(raw)),raw)
            low=normalize(spectral_eq(raw,rng)).astype(np.float32)
        at=int(rng.uniform(.025,1.1)*RATE)
        gap=rng.uniform(.065,.23)*RATE
        count=int(rng.choice([1,2,4,8,15],p=[.18,.13,.23,.26,.20]))
        # Independent explosions also occur alone, in runs, and over speech.
        body_level=rng.uniform(.65,1.25)
        low_level=rng.uniform(.10,.65)
        high_level=rng.uniform(.13,.8)
        for _ in range(count):
            if at>=n: break
            amp=rng.uniform(.75,1.15)
            if active: add(body,shot,at,amp*body_level)
            if kind!="gunfire":
                add(boom,low,at+int(RATE*rng.uniform(.005,.04)),amp*low_level)
                add(fragments,high,at+int(RATE*rng.uniform(.004,.055)),amp*high_level)
            at+=int(gap*rng.uniform(.86,1.14))
        parts=body+fragments+boom
        level=10**(rng.uniform(-5,15)/20)/rms(parts[abs(parts)>max(abs(parts))*.01])
        body*=level;fragments*=level;boom*=level
        if not active:
            bed+=fragments+boom
            fragments.fill(0);boom.fill(0)
    # Also train a distinct unrelated explosion during otherwise valid gunfire.
    if active and rng.random()<.22:
        explosion=normalize(choose(bank["explosion"],rng))
        at=int(rng.uniform(.1,1.3)*RATE)
        add(bed,explosion,at,rng.uniform(.4,3.0))
    if active and rng.random()<(.15 if refine else .035): bed*=0
    gain=10**(rng.uniform(-24,-1)/20)/max(np.max(abs(body+fragments+boom+bed)),1e-6)
    return tuple((a*gain).astype(np.float32) for a in (body,fragments,boom,bed))


def grid(values,rate=RATE,n=FFT):
    positions=np.minimum(values.shape[-1]-1,FREQUENCIES*n/rate)
    left=positions.astype(int); right=np.minimum(left+1,values.shape[-1]-1)
    result=values[...,left]+(positions-left)*(values[...,right]-values[...,left])
    result[...,FREQUENCIES>rate/2]=0
    return result


def inputs(m):
    # Equal-Hz weighting avoids making the dense upper grid set the low-band scale.
    mean=m[...,:129].mean(axis=-1,keepdims=True)
    return np.concatenate((np.log1p(1400*m),np.log1p(3*m/(.00003+mean))),axis=-1)


def feature_batch(bank,rng,count,refine=False,paired=False,auxiliary=False,percussion=False,broad=False):
    nfft=int(rng.choice([768,1024,1024,1114])) if refine else FFT
    sample_count=(FRAMES+1)*(nfft//2)
    if paired:
        assert count==(24 if percussion else 16)
        parts=[]
        for _ in range(4 if percussion else 6):
            body,fragments,boom,bed=scene(bank,rng,n=sample_count,kind="compound",refine=True)
            parts.append((body,fragments,boom,bed))
            zero=np.zeros_like(body)
            # An exact counterfactual: only the report is removed. The same
            # fragments, explosion recording, timing, gain and bed now remain.
            parts.append((zero,zero,zero,fragments+boom+bed))
        for _ in range(2 if percussion else 1):
            pure=scene(bank,rng,n=sample_count,kind="gunfire",refine=True)
            parts.append((pure[0],pure[1],pure[2],np.zeros_like(pure[3])))
        additional=(["gunfire"]*3+["compound"]*3+["real-explosion-pure","real-explosion-mixed"]+["percussion"]*6
                    if percussion else ["gunfire","real-explosion-pure","real-explosion-mixed"])
        parts.extend(scene(bank,rng,n=sample_count,kind=kind,refine=True,
                           broad_percussion_negative=broad and kind=="percussion" and index%2==0)
                     for index,kind in enumerate(additional))
        assert len(parts)==count
    else:
        parts=[scene(bank,rng,n=sample_count,refine=refine) for _ in range(count)]
    target=np.stack([a+b+c for a,b,c,d in parts]); bed=np.stack([d for a,b,c,d in parts])
    taper=np.sin(np.pi*(np.arange(nfft)+.5)/nfft)
    def spectra(x):
        frames=np.lib.stride_tricks.sliding_window_view(x,nfft,axis=1)[:,::nfft//2][:,:FRAMES]
        return np.fft.rfft(frames*taper,axis=-1)/nfft
    s,b=spectra(target),spectra(bed)
    m=grid(abs(s+b),n=nfft);sp=grid(abs(s)**2,n=nfft);bp=grid(abs(b)**2,n=nfft)
    if auxiliary:
        body=spectra(np.stack([a for a,b,c,d in parts]))
        body_power=grid(abs(body)**2,n=nfft)
        remainder_power=grid(abs(s+b-body)**2,n=nfft)
        body_truth=body_power/(body_power+remainder_power+1e-13)
    if refine and nfft!=1024:
        unavailable=FREQUENCIES>(8000 if nfft==768 else 22050)
        for values in (m,sp,bp):values[...,unavailable]=0
        if auxiliary:body_truth[...,unavailable]=0
    truth=sp/(sp+bp+1e-13)
    energy=(sp+bp+1e-12)**.50
    weights=np.minimum(12,energy/(.000001+energy.mean(axis=(1,2),keepdims=True)))+.05
    # Upper bins each summarize four times the physical bandwidth. A bounded
    # factor of two restores pressure on sharp fragments without letting those
    # sparse bins dominate the speech-preservation objective.
    weights[...,129:]*=2
    values=(inputs(m),truth,weights,body_truth) if auxiliary else (inputs(m),truth,weights)
    return tuple(torch.from_numpy(v.astype(np.float16)) for v in values)


class Separator(nn.Module):
    def __init__(self,widths=(64,96,80)):
        super().__init__()
        e,c,h=widths
        self.embedding=nn.Linear(2*BINS,e)
        self.near=nn.Linear(e*len(NEAR),c)
        self.far=nn.Linear(c*len(FAR),h)
        self.out=nn.Linear(e+c+h,BINS)
    def enable_auxiliary(self):
        self.report=nn.Linear(self.embedding.out_features+self.near.out_features,BINS)
    def forward(self,x,return_auxiliary=False):
        z=F.relu(self.embedding(x))
        c=F.relu(self.near(torch.cat([old.shift(z,k) for k in NEAR],-1)))
        h=F.relu(self.far(torch.cat([old.shift(c,k) for k in FAR],-1)))
        logits=self.out(torch.cat((z,c,h),-1))
        return (logits,self.report(torch.cat((z,c),-1))) if return_auxiliary else logits


def loss(logits,truth,weight):
    # A full 56-frame history and all four future frames match live inference.
    logits,truth,weight=(v[:,56:-4] for v in (logits,truth,weight))
    probability=torch.sigmoid(logits)
    penalty=weight*(1+1.25*(1-truth))
    return ((probability-truth).square()*penalty).mean()+.10*(F.binary_cross_entropy_with_logits(logits,truth,reduction="none")*penalty).mean()


def load_weights(packed):
    net=Separator(tuple(layer["output"] for layer in packed["layers"][:3]))
    for name,layer in zip(GROUPS,packed["layers"]):
        mod=net.get_submodule(name)
        weights=np.frombuffer(base64.b64decode(layer["weight"]),np.int8).reshape(layer["output"],layer["input"])
        mod.weight.data.copy_(torch.tensor(weights*np.asarray(layer["scale"])[:,None]))
        mod.bias.data.copy_(torch.tensor(layer["bias"]))
    return net.eval()


def widen(net,widths=(96,128,128)):
    """Function-preserving expansion; added features initially have zero output weight."""
    expanded=Separator(widths)
    old_widths=tuple(net.get_submodule(k).out_features for k in GROUPS[:3])
    with torch.no_grad():
        expanded.embedding.weight[:old_widths[0]]=net.embedding.weight
        expanded.embedding.bias[:old_widths[0]]=net.embedding.bias
        for name,slots,old_in,new_in,old_out in [("near",len(NEAR),old_widths[0],widths[0],old_widths[1]),
                                                ("far",len(FAR),old_widths[1],widths[1],old_widths[2])]:
            src=net.get_submodule(name);dst=expanded.get_submodule(name)
            dst.weight[:old_out].zero_();dst.bias[:old_out]=src.bias
            for j in range(slots):
                dst.weight[:old_out,j*new_in:j*new_in+old_in]=src.weight[:,j*old_in:(j+1)*old_in]
        expanded.out.weight.zero_();expanded.out.bias[:]=net.out.bias
        old_at=new_at=0
        for old_width,new_width in zip(old_widths,widths):
            expanded.out.weight[:,new_at:new_at+old_width]=net.out.weight[:,old_at:old_at+old_width]
            old_at+=old_width;new_at+=new_width
    return expanded


def train(args):
    start=time.monotonic();torch.set_num_threads(2);torch.manual_seed(SEED)
    device=torch.device("cuda" if torch.cuda.is_available() else "cpu")
    banks,rows=load_banks(args.manifest)
    def data(split,count,seed):
        rng=np.random.default_rng(seed)
        chunks=[]
        batch_size=24 if args.percussion else 16
        for i in range(count//batch_size):
            chunks.append(feature_batch(banks[split],rng,batch_size,args.refine,args.paired,args.auxiliary,args.percussion,args.broad))
            if i%64==0: print("features",split,i*batch_size,flush=True)
        return tuple(torch.cat(parts).to(device) for parts in zip(*chunks))
    seed=SEED+(48109 if args.broad else 37507 if args.percussion else 27101 if args.auxiliary else 18003 if args.paired else 9901 if args.refine else 0)
    train=data("train",args.examples,seed)
    valid=data("validation",672 if args.percussion else 640,seed+1)
    print("features ready",time.monotonic()-start,flush=True)
    net=load_weights(json.loads(MODEL.read_bytes())) if args.refine else Separator()
    if args.paired and net.embedding.out_features<96:net=widen(net)
    if args.auxiliary:net.enable_auxiliary()
    net=net.to(device)
    opt=torch.optim.AdamW(net.parameters(),lr=.00035 if args.percussion else .00065 if args.auxiliary else .0008 if args.paired else .00065 if args.refine else .0015)
    best=math.inf;history=[]
    for epoch in range(args.epochs):
        if epoch in ((10,15) if args.percussion else (15,22) if args.paired else (10,15) if args.refine else (20,28)): opt.param_groups[0]["lr"]*=.4
        for idx in torch.randperm(len(train[0]),device=device).split(48):
            batch=tuple(a[idx].float() for a in train)
            x,y,w=batch[:3]
            opt.zero_grad(set_to_none=True)
            if args.auxiliary:
                combined,body=net(x,True)
                value=loss(combined,y,w)+.4*loss(body,batch[3],w)
            else:value=loss(net(x),y,w)
            value.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),5);opt.step()
        with torch.no_grad():
            values=[]
            for batch in zip(*(v.split(48) for v in valid)):
                x,y,w=(v.float() for v in batch[:3])
                if args.auxiliary:
                    combined,body=net(x,True)
                    value=loss(combined,y,w)+.4*loss(body,batch[3].float(),w)
                else:value=loss(net(x),y,w)
                values.append(float(value))
            value=float(np.mean(values))
        history.append(value)
        if value<best:
            best=value;selected=epoch+1
            state={n:p.detach().cpu().numpy().copy() for n,p in net.named_parameters()}
        print(epoch+1,value,flush=True)
    layers=[]
    for name in GROUPS:
        w=state[name+".weight"];scale=np.maximum(abs(w).max(axis=1)/127,1e-12)
        signed=np.rint(w/scale[:,None]).astype(np.int8)
        layers.append(dict(input=w.shape[1],output=w.shape[0],scale=scale.tolist(),bias=state[name+".bias"].tolist(),weight=base64.b64encode(signed.tobytes()).decode("ascii")))
    packed=dict(format=4,bins=BINS,sampleRate=RATE,frequencyHz=FREQUENCIES.tolist(),normalizationBins=129,near=NEAR,far=FAR,layers=layers,logitOffset=0.)
    save(MODEL,packed,True)
    save(EVIDENCE/"training.json",dict(seed=seed,refinement=args.refine,pairedCounterfactual=args.paired,auxiliaryReportLossWeight=.4 if args.auxiliary else 0,percussionFraction=.25 if args.percussion else None,broadPercussionFraction=.125 if args.broad else 0,positiveExampleFraction=.5 if args.paired else None,training=len(train[0]),validation=len(valid[0]),epochs=len(history),validationLoss=history,selectedEpoch=selected,device=str(device),seconds=time.monotonic()-start,manifest=str(args.manifest),manifestSha256=hashlib.sha256(Path(args.manifest).read_bytes()).hexdigest(),modelSha256=hashlib.sha256(MODEL.read_bytes()).hexdigest(),groupSizes={p:{k:len(v) for k,v in bank.items()} for p,bank in banks.items()}))
    print("training done",time.monotonic()-start,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,default=MANIFEST)
    parser.add_argument("--examples",type=int,default=9600)
    parser.add_argument("--epochs",type=int,default=34)
    parser.add_argument("--refine",action="store_true",help="Refine on pure and mixed real explosions plus native-window bandwidth variants.")
    parser.add_argument("--paired",action="store_true",help="Expand capacity and refine with exact report-present/report-absent counterfactuals.")
    parser.add_argument("--auxiliary",action="store_true",help="Add training-only report-mask supervision to the shared near-context encoder.")
    parser.add_argument("--percussion",action="store_true",help="Retain a 25% percussion floor with balanced target-present/absent examples; no auxiliary head.")
    parser.add_argument("--broad",action="store_true",help="Use colored Gaussian/uniform/filtered/resonant percussion families for half the percussion examples.")
    args=parser.parse_args()
    if args.broad:args.percussion=True
    if args.percussion:
        args.paired=True
        args.auxiliary=False
    if args.auxiliary:args.paired=True
    if args.paired:args.refine=True
    train(args)
