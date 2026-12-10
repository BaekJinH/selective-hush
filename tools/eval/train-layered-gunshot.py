"""Train the contextual gunfire stem estimator from the frozen earlier-development roster.

The 16 kHz source recordings and all augmentation are local. Future frames in the
first context layer are explicit; the renderer delays its dry branch by four hops.
"""
import base64
import argparse
import hashlib
import importlib.util
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
from scipy.signal import lfilter
from torch import nn
from torch.nn import functional as F

spec = importlib.util.spec_from_file_location("earlier", Path(__file__).with_name("train-selective-gunshot.py"))
earlier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(earlier)
RATE = 16000
BINS = 129
SAMPLES = 22528
FRAMES = 112
SEED = 612170
NEAR = [-8, -4, -2, -1, 0, 1, 2, 4]
FAR = [-32, -16, -8, -4, -2, 0]
EVIDENCE = Path("eval/selective-layered")
MODEL = Path("packages/engine/src/gunshot-mask-v3.json")
ROSTER = Path("eval/selective/gunshot-training.json")
TRAIN_GROUPS = ("embedding", "near", "far", "out")


def normalize(x):
    return x / max(1e-5, np.max(np.abs(x)))


def rms(x):
    return max(1e-6, np.sqrt(np.mean(x*x)))


def choose(bank, rng):
    return bank[int(rng.integers(len(bank)))]


def add(wave, sample, at, gain=1):
    count = min(len(sample), len(wave) - at)
    if count > 0:
        wave[at:at+count] += gain * sample[:count]


def synthetic_music(rng, n):
    """Procedural harmony, changing pitched notes, optional kick, snare and hat."""
    wave = np.zeros(n, dtype=np.float32)
    beat = rng.uniform(.21, .57)
    tonic = 440 * 2 ** ((rng.integers(36, 58) - 69) / 12)
    for j, start in enumerate(np.arange(-beat, n/RATE, beat/2)):
        at = int(max(0, start*RATE))
        note = tonic * 2**(rng.choice([0, 3, 5, 7, 10, 12, 15, 19])/12)
        t = np.arange(int(RATE * rng.uniform(.13, .6))) / RATE
        tone = sum(np.sin(2*np.pi*note*h*t + rng.uniform(-3, 3))/h for h in (1, 2, 3, 4))
        env = np.minimum(1, t/rng.uniform(.002, .032))*np.exp(-t/rng.uniform(.07, .42))
        add(wave, tone*env, at, rng.uniform(.12, .5))
        if rng.random() < .72:
            dt = t[:int(.14*RATE)]
            noise = rng.standard_normal(len(dt))
            if j % 4 == 0:
                hit = np.sin(2*np.pi*(rng.uniform(40,85)*dt + 2*(1-np.exp(-dt/.02))))
            elif j % 4 == 2:
                hit = .85*noise + .15*np.sin(2*np.pi*210*dt)
            else:
                hit = np.diff(noise, prepend=0)
            add(wave, hit*np.exp(-dt/rng.uniform(.012, .055)), at, rng.uniform(.09, .45))
    return wave


def effects(rng):
    """Independent layers include blast decay, short metallic impacts and echoes."""
    t = np.arange(int(RATE*rng.uniform(.20, .69))) / RATE
    noise = rng.standard_normal(len(t))
    low = lfilter([1], [1, -rng.uniform(.94, .985)], noise)
    decay = np.minimum(1,t/.002)*np.exp(-t/rng.uniform(.035,.17))
    boom = normalize(low)*decay
    freq = rng.uniform(38, 100)
    boom += rng.uniform(.12,.5)*np.sin(2*np.pi*(freq*t + 2.5*(1-np.exp(-t/.032))))*decay
    impacts = np.zeros_like(t)
    for _ in range(int(rng.integers(1, 7))):
        at = int(RATE*rng.uniform(.002,.19))
        st = np.arange(int(RATE*rng.uniform(.015,.13))) / RATE
        ring = np.sin(2*np.pi*rng.uniform(900,6500)*st)
        ring += .6*np.sin(2*np.pi*rng.uniform(1100,7200)*st)
        ring += rng.uniform(.08,.65)*rng.standard_normal(len(st))
        add(impacts, ring*np.exp(-st/rng.uniform(.0016,.023)), at, rng.uniform(.1,.65))
    return normalize(boom).astype(np.float32), normalize(impacts).astype(np.float32)


def report(bank, rng):
    if rng.random() < .75:
        src = choose(bank["shot"],rng)
        shift = rng.uniform(.72,1.43)
        src = np.interp(np.arange(0,len(src),shift),np.arange(len(src)),src)
        # Trim long unrelated lead-in around the loudest measured 8 ms attack.
        power = np.convolve(src*src,np.ones(min(128,len(src)))/128,"valid")
        start = max(0, int(np.argmax(power))-int(rng.uniform(.003,.020)*RATE))
        src = src[start:start+int(RATE*rng.uniform(.105,.55))]
        return normalize(earlier.eq(src,rng))
    t = np.arange(int(rng.uniform(.07,.37)*RATE))/RATE
    noise = rng.standard_normal(len(t))
    shock = np.sin(2*np.pi*(rng.uniform(68,240)*t + 2*(1-np.exp(-t/.003))))
    noise = lfilter([1, rng.uniform(-.95,.8)], [1], noise)
    s = rng.uniform(.25,1.1)*shock*np.exp(-t/rng.uniform(.011,.075))
    s += noise*np.exp(-t/rng.uniform(.003,.035))
    if rng.random()<.65:
        s[0:3] += rng.uniform(-2.3,2.3)
    return normalize(s).astype(np.float32)


def bed_wave(bank, rng, n):
    bed = earlier.eq(earlier.crop(choose(bank["bed"],rng),n,rng),rng)
    if rng.random()<.45:
        secondary = earlier.eq(earlier.crop(choose(bank["bed"],rng),n,rng),rng)
        bed += rng.uniform(.18,1.1)*rms(bed)/rms(secondary)*secondary
    if rng.random()<.32:
        tones = synthetic_music(rng,n)
        if rng.random()<.35:
            bed = tones
        else:
            bed += rng.uniform(.18,1.45)*rms(bed)/rms(tones)*tones
    if rng.random()<.25:
        distractor = earlier.crop(choose(bank["distractor"],rng),n,rng)
        bed += rng.uniform(.15,.9)*rms(bed)/rms(distractor)*distractor
    if rng.random()<.12:
        # Standalone impact/blast controls are part of the background.
        boom, impacts = effects(rng)
        add(bed, choose([boom,impacts],rng), int(rng.integers(n)), rng.uniform(.15,1)*max(abs(bed)))
    return bed


def noise_percussion(rng,n):
    """Unpitched drum and hat runs over pitched material, with independently struck hits."""
    bed=np.zeros(n,dtype=np.float32)
    timebase=np.arange(n)/RATE
    for _ in range(int(rng.integers(1,5))):
        bed+=rng.uniform(.055,.23)*np.sin(2*np.pi*rng.uniform(95,1400)*timebase+rng.uniform(-3,3))
    gap=rng.uniform(.06,.24)*RATE
    start=int(rng.uniform(0,.42)*RATE)
    decay=rng.uniform(.006,.038)
    width=int(min(.14,decay*rng.uniform(2.5,5.5))*RATE)
    t=np.arange(width)/RATE
    tilt=rng.choice([0.,0.,rng.uniform(-.68,.45)])
    level=rng.uniform(.19,.98)
    while start<n:
        hit=lfilter([1,tilt],[1],rng.uniform(-1,1,width))*np.exp(-t/decay)
        add(bed,hit,start,level*rng.uniform(.8,1.2))
        start+=int(gap*rng.uniform(.94,1.06))
    return bed


def scene(bank,rng,n=SAMPLES,active=None,layered=None,hard=False):
    bed = bed_wave(bank,rng,n)
    shot = np.zeros(n,np.float32)
    if hard and rng.random()<.58:
        pulse=noise_percussion(rng,n)
        if rng.random()<.66: bed=pulse
        else: bed+=pulse*rms(bed)/rms(pulse)
        if active is None: active=rng.random()<.18
    active = rng.random()<.72 if active is None else active
    layered = rng.random()<.68 if layered is None else layered
    if active:
        src = report(bank,rng)
        tail = np.zeros(int(.76*RATE),np.float32)
        add(tail,src,0)
        if layered:
            boom,impacts=effects(rng)
            add(tail,boom,int(RATE*rng.uniform(.004,.047)),rng.uniform(.12,.94))
            add(tail,impacts,int(RATE*rng.uniform(.003,.095)),rng.uniform(.12,.9))
        if rng.random()<.58:
            echo=tail.copy()
            for dt in sorted(rng.uniform(.012,.14,int(rng.integers(1,4)))):
                add(tail,echo,int(RATE*dt),rng.uniform(.05,.32))
        at=int(rng.uniform(.015,.43)*min(n,RATE))
        gap=rng.uniform(.055,.215)*RATE
        repeats=int(rng.choice([1,2,4,7,12,20], p=[.17,.08,.16,.20,.21,.18]))
        for _ in range(repeats):
            if at>=n: break
            add(shot,tail,at,rng.uniform(.70,1.15))
            at+=int(gap*rng.uniform(.82,1.18))
        shot_rms=rms(shot[abs(shot)>max(abs(shot))*.012])
        shot *= (10**(rng.uniform(-7,16)/20))/shot_rms
    bed /= rms(bed)
    if active and rng.random()<.045:
        bed*=0
    scale=10**(rng.uniform(-24,-.6)/20)/max(np.max(abs(bed+shot)),1e-6)
    return (shot*scale).astype(np.float32),(bed*scale).astype(np.float32)


def melgrid(mag):
    # 129 linear bins including Nyquist, represented at the training 16 kHz rate.
    n = (mag.shape[-1]-1)*2
    ix = np.arange(BINS)*n/256
    lo=ix.astype(int); high=np.minimum(lo+1,n//2)
    return mag[...,lo]+(ix-lo)*(mag[...,high]-mag[...,lo])


def inputs(m):
    level=np.log1p(1400*m)
    shape=np.log1p(3*m/(.00003+np.mean(m,axis=-1,keepdims=True)))
    return np.concatenate((level,shape),axis=-1)


def feature_batch(bank,rng,batch,hard):
    # 342/372 samples at 16k approximate 1024 sample native windows at 48/44.1k.
    n=int(rng.choice([256,342,372]))
    s,b=zip(*(scene(bank,rng,hard=hard) for _ in range(batch)))
    taper=np.sin(np.pi*(np.arange(n)+.5)/n)
    def bins(parts):
        frames=np.lib.stride_tricks.sliding_window_view(np.stack(parts),n,axis=1)[:,::n//2][:,:FRAMES]
        return np.fft.rfft(frames*taper,axis=-1)/n
    s,b=bins(s),bins(b)
    m=melgrid(np.abs(s+b))
    sp=melgrid(abs(s)**2);bp=melgrid(abs(b)**2)
    target=sp/(sp+bp+1e-13)
    # Emphasise audibly energetic bins and retain pressure against hallucinations on quiet backgrounds.
    power=(sp+bp+1e-12)**.55
    w=np.minimum(16,power/(.000001+power.mean(axis=(1,2),keepdims=True)))+.04
    return [torch.from_numpy(v.astype(np.float16)) for v in (inputs(m),target,w)]


def shift(x,offset):
    if offset==0: return x
    return F.pad(x,(0,0,max(0,-offset),max(0,offset)))[:,max(0,offset):max(0,offset)+x.shape[1]]


class Separator(nn.Module):
    def __init__(self):
        super().__init__()
        self.embedding=nn.Linear(2*BINS,80)
        self.near=nn.Linear(80*len(NEAR),112)
        self.far=nn.Linear(112*len(FAR),96)
        self.out=nn.Linear(80+112+96,BINS)

    def forward(self,x):
        z=F.relu(self.embedding(x))
        c=F.relu(self.near(torch.cat([shift(z,k) for k in NEAR],-1)))
        h=F.relu(self.far(torch.cat([shift(c,k) for k in FAR],-1)))
        return self.out(torch.cat((z,c,h),-1))


def masked_loss(logits,target,w):
    # Interior frames have the same history and future in training and live inference.
    logits,target,w=(v[:,18:-4] for v in (logits,target,w))
    p=torch.sigmoid(logits)
    weighted=w*(1 + .75*(1-target))
    return ((p-target).square()*weighted).mean() + .08*(F.binary_cross_entropy_with_logits(logits,target,reduction="none")*weighted).mean()


def load_weights(packed):
    net=Separator()
    for name,layer in zip(TRAIN_GROUPS,packed["layers"]):
        mod=net.get_submodule(name)
        signed=np.frombuffer(base64.b64decode(layer["weight"]),np.int8).reshape(layer["output"],layer["input"])
        mod.weight.data.copy_(torch.tensor(signed*np.asarray(layer["scale"])[:,None]))
        mod.bias.data.copy_(torch.tensor(layer["bias"]))
    return net.eval()


def train(refine):
    start=time.monotonic()
    torch.set_num_threads(2)
    torch.manual_seed(SEED)
    dev=torch.device("cuda" if torch.cuda.is_available() else "cpu")
    rows=earlier.read(ROSTER)["sources"]
    banks={p:earlier.load_audio(rows,p) for p in ("train","validation")}
    def data(split,count,seed):
        rng=np.random.default_rng(seed)
        chunks=[feature_batch(banks[split],rng,16,refine) for _ in range(count//16)]
        return tuple(torch.cat(v).to(dev) for v in zip(*chunks))
    seed=SEED+(9901 if refine else 0)
    train=data("train",5760 if refine else 9600,seed)
    valid=data("validation",640,seed+1)
    print("features ready",time.monotonic()-start,flush=True)
    net=(load_weights(earlier.read(MODEL)) if refine else Separator()).to(dev)
    opt=torch.optim.AdamW(net.parameters(),lr=.00065 if refine else .0015)
    best=math.inf
    history=[]
    for epoch in range(18 if refine else 30):
        if epoch in ((10,15) if refine else (18,25)):
            opt.param_groups[0]["lr"]*=.4
        for index in torch.randperm(len(train[0]),device=dev).split(48):
            x,y,w=(a[index].float() for a in train)
            opt.zero_grad(set_to_none=True)
            loss=masked_loss(net(x),y,w)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(),5)
            opt.step()
        with torch.no_grad():
            value=float(np.mean([float(masked_loss(net(x.float()),y.float(),w.float())) for x,y,w in zip(*(v.split(48) for v in valid))]))
        history.append(value)
        if value<best:
            best=value
            epoch_best=epoch+1
            state={n:p.detach().cpu().numpy().copy() for n,p in net.named_parameters()}
        print(epoch+1,value,flush=True)
    layers=[]
    for name in TRAIN_GROUPS:
        w=state[name+".weight"]
        scale=np.maximum(abs(w).max(axis=1)/127,1e-12)
        signed=np.rint(w/scale[:,None]).astype(np.int8)
        layers.append(dict(input=w.shape[1],output=w.shape[0],scale=scale.tolist(),bias=state[name+".bias"].tolist(),
                           weight=base64.b64encode(signed.tobytes()).decode("ascii")))
    model=dict(format=3,bins=BINS,sampleRate=RATE,near=NEAR,far=FAR,layers=layers,logitOffset=0.)
    earlier.save(MODEL,model,compact=True)
    earlier.save(EVIDENCE/("training-refinement.json" if refine else "training.json"),
                dict(seed=seed,training=len(train[0]),validation=len(valid[0]),epochs=len(history),
                validationLoss=history,selectedEpoch=epoch_best,device=str(dev),seconds=time.monotonic()-start,
                roster=str(ROSTER),rosterSha256=hashlib.sha256(ROSTER.read_bytes()).hexdigest(),
                groupSizes={p:{k:len(v) for k,v in bank.items()} for p,bank in banks.items()}))
    print("training done",time.monotonic()-start,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refine-percussion",action="store_true",help="Continue from the first quantized network with hard percussion controls.")
    train(parser.parse_args().refine_percussion)
