"""Train one causal supervised gunshot mask using only two earlier development rosters.

Run from the repository root. Validation works are held back by source before synthesis.
No natural-scene release roster, detector score, private recording or holdout is an input.
"""
import hashlib
import json
import time
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter
import torch
from torch import nn

RATE = 16000
LENGTH = 16384
BINS = 129
LAGS = [0, 1, 3, 8]
SEED = 17047
OUT = Path("packages/engine/src/gunshot-mask-v2.json")
EVIDENCE = Path("eval/selective")
NOTICE = Path("packages/engine/assets/GUNSHOT-MASK-NOTICE.txt")


def read(p):
    return json.loads(Path(p).read_bytes())


def save(p, obj, compact=False):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False,
                            separators=(",", ":") if compact else None,
                            indent=None if compact else 2)+"\n", encoding="utf8", newline="\n")


def inventory():
    # Identity vetoes include the R5 evaluation beds and positives, evaluated
    # mixture sources and the separate 9mm demonstration. No evaluation PCM is read.
    veto = {"https://freesound.org/s/233318/"}
    for p in ["fixtures/r5-dev/positives/sources.json","fixtures/r5-dev/scenes/sources.json",
              "fixtures/r5-supplement/all-sources.json","fixtures/r5-supplement-mix/sources.json"]:
        for r in read(p):
            veto.update(r.get(k) for k in ["source","bedSource","sha256","originalSha1",
                                          "originalSha256","decodedAudioSha256","bedSha256","positiveSha256"]
                        if r.get(k))
    rows = []
    for split in ("dev","r4-dev"):
        for r in read(f"fixtures/{split}/sources.json"):
            if "/by/" not in r["license"] and "/zero/" not in r["license"]:
                continue
            if any(r.get(k) in veto for k in ["source","sha256","originalSha1","originalSha256","decodedAudioSha256"]):
                continue
            if r["label"] == "gunshot":
                kind = "shot"
            elif r["label"] == "negative" and r["group"] in ["conversation","lecture","music","korean-talk","vlog"]:
                kind = "bed"
            elif r["label"] in ("scream","dog_bark","baby_cry","siren","glass_break","chewing"):
                kind = "distractor"
            else:
                continue
            rows.append(dict(kind=kind, file=f"fixtures/{split}/{r['file']}", sha256=r["sha256"],
                             source=r["source"], author=r["author"], title=r["title"],license=r["license"],
                             start=r["onsetMs"], end=r["offsetMs"]))
    for kind in ("shot","bed","distractor"):
        # Partition *authors*, so two excerpts/recordings by one contributor stay together.
        authors = sorted({r["author"] for r in rows if r["kind"] == kind},
                         key=lambda s:hashlib.sha256(("sg1."+s).encode()).digest())
        valid = set(authors[:max(1,round(len(authors)*.20))])
        for r in rows:
            if r["kind"] == kind:
                r["partition"] = "validation" if r["author"] in valid else "train"
    # Enforce artist separation across roles as well.
    held = {r["author"] for r in rows if r["partition"] == "validation"}
    for r in rows:
        if r["author"] in held:
            r["partition"] = "validation"
    assert not ({r["source"] for r in rows if r["partition"] == "train"} &
                {r["source"] for r in rows if r["partition"] == "validation"})
    return rows


def load_audio(rows, partition):
    bank = {k:[] for k in ("bed","shot","distractor")}
    for r in rows:
        if r["partition"] != partition:
            continue
        p=Path(r["file"])
        assert hashlib.sha256(p.read_bytes()).hexdigest()==r["sha256"]
        with wave.open(str(p)) as f:
            assert (f.getnchannels(),f.getframerate(),f.getsampwidth())==(1,RATE,2)
            x=np.frombuffer(f.readframes(f.getnframes()),"<i2").astype(np.float32)/32768
        x=x[round(16*r["start"]):round(16*r["end"])]
        if r["kind"]=="shot":
            # The records include single reports and sequences. Excise a local
            # attack and its tail to synthesise fresh rapid-fire timings.
            width = min(128,len(x)); power=np.convolve(x*x,np.ones(width)/width,"valid")
            peak=int(np.argmax(power))
            x=x[max(0,peak-384):min(len(x),peak+11200)]
        if np.max(np.abs(x),initial=0) > 1e-5:
            bank[r["kind"]].append(x)
    assert all(bank.values())
    return bank


def notices(rows, digest):
    lines = ["Selective Hush experimental gunshot mask v2", "Model JSON SHA-256: "+digest, "",
             "This model was trained locally from new artificial mixtures. These audio credits",
             "identify the recordings used during training and model selection. The extension",
             "contains the model parameters. Audio recordings are not included.", "",
             "Edits for training and validation: cropped/resampled 16 kHz excerpts, combinations",
             "with other recordings, randomized gain and tone, shot timing, pitch and echo.", ""]
    for part,title in [("train","Training recordings"),("validation","Validation recordings")]:
        lines.extend([title,""])
        distinct={r["source"]:r for r in rows if r["partition"]==part}
        for src,r in sorted(distinct.items()):
            lines.extend([r["title"]+" — "+r["author"],src+"  |  "+r["license"],""])
    NOTICE.parent.mkdir(parents=True,exist_ok=True)
    NOTICE.write_text("\n".join(lines),encoding="utf8",newline="\n")


def parity_vectors():
    import base64
    packed=read(OUT)
    net=MaskNet()
    for name,layer in zip(("embed","context","out"),packed["layers"]):
        matrix=np.frombuffer(base64.b64decode(layer["weight"]),np.int8).reshape(layer["output"],layer["input"])
        mod=net.get_submodule(name)
        mod.weight.data.copy_(torch.from_numpy((matrix*np.asarray(layer["scale"])[:,None]).astype(np.float32)))
        mod.bias.data.copy_(torch.tensor(layer["bias"],dtype=torch.float32))
    cases=[]
    for rate,n in [(16000,256),(48000,1024)]:
        kr=np.arange(n//2+1,dtype=np.float64); hz=kr*rate/n
        frames=np.stack([.002*n*(1+np.sin(kr*.17+t*.4))**2 +
                         .016*n*(1+np.cos(t*.2))*np.exp(-((hz-600-50*t)/190)**2)
                         for t in range(12)])
        grid=np.arange(BINS)*62.5
        inputs=np.stack([np.log1p(np.interp(grid,hz,row)*packed["logScale"]/n) for row in frames])
        with torch.no_grad():
            prediction=net(torch.from_numpy(inputs.astype(np.float32))[None])[0,-1].numpy()
        gate=packed["gate"]
        w=np.clip((prediction[-1]-gate["lower"])/gate["width"],0,1)
        learned=np.maximum(0,(prediction[:-1]-gate["maskFloor"])/(1-gate["maskFloor"]))*w*w*(3-2*w)
        indices=[1,6,16,37,60,90,n//2-1]
        expected=np.interp(hz[indices],grid,learned)
        # Also preserve the confidence before the gate. A zero mask on a known
        # negative should still detect any mismatch in the learned network path.
        cases.append(dict(sampleRate=rate,fftSize=n,indices=indices,confidence=float(prediction[-1]),
                          expected=expected.tolist()))
    path=Path("packages/engine/test/selective/mask-parity.json")
    save(path,dict(modelSha256=hashlib.sha256(OUT.read_bytes()).hexdigest(),cases=cases))


def choose(bank,rng):
    return bank[rng.integers(len(bank))]


def crop(x,n,rng):
    if len(x)<n:
        y=np.zeros(n,dtype=np.float32); at=rng.integers(n-len(x)+1);y[at:at+len(x)]=x;return y
    at=rng.integers(len(x)-n+1)
    return x[at:at+n].copy()


def eq(x,rng):
    # One shelving filter and pitch shift vary microphone, game asset and distance.
    a=rng.uniform(-.75,.80)
    return lfilter([1-abs(a)],[1,-a],x).astype(np.float32)


def mixture(bank,rng):
    n=LENGTH
    bed=eq(crop(choose(bank["bed"],rng),n,rng),rng)
    if rng.random()<.35:
        # Unrelated overlapping speech and presentation recordings.
        bed+=rng.uniform(.2,1.0)*eq(crop(choose(bank["bed"],rng),n,rng),rng)
    if rng.random()<.30:
        # Short, repeated consonant-like intervals from the same real background;
        # their wide-band attacks must remain on the background side of the mask.
        width=int(rng.uniform(.025,.180)*RATE)
        sample=crop(choose(bank["bed"],rng),width,rng)
        sample*=np.minimum(1,np.minimum(np.arange(width),np.arange(width)[::-1])/40)
        for at in range(rng.integers(0,1200),n,rng.integers(800,3500)):
            take=min(width,n-at);bed[at:at+take]+=sample[:take]*rng.uniform(.35,1)
    if rng.random()<.18:
        # Synthetic kick/snare percussion controls, with random pitches, filters
        # and spacings. They contain no labelled firearm component.
        dt=np.arange(round(.15*RATE))/RATE
        for i,at in enumerate(range(rng.integers(0,4000),n,rng.integers(1400,6000))):
            tone=np.sin(2*np.pi*(rng.uniform(38,90)*dt + rng.uniform(.3,3)*(1-np.exp(-dt/.018))))
            tone+=rng.uniform(.3,1.0)*rng.normal(size=len(dt))
            pulse=tone*np.exp(-dt/rng.uniform(.012,.07))*rng.uniform(.015,.12)
            take=min(len(dt),n-at);bed[at:at+take]+=pulse[:take]
    if rng.random()<.30:
        extra=crop(choose(bank["distractor"],rng),n,rng)
        bed+=rng.uniform(.15,.9)*extra
    if rng.random()<.15:
        t=np.arange(n)/RATE
        for _ in range(rng.integers(1,6)):
            bed+=rng.uniform(.01,.10)*np.sin(2*np.pi*rng.uniform(100,1700)*t+rng.uniform(-3,3))
    shot=np.zeros(n,dtype=np.float32)
    if rng.random()<.57:
        base=choose(bank["shot"],rng)
        step=rng.uniform(.70,1.40)
        s=eq(np.interp(np.arange(0,len(base),step),np.arange(len(base)),base).astype(np.float32),rng)
        # Rapid repeats may overlap weak tails or occur in shorter bursts.
        at=rng.integers(0,n//2)
        gap=rng.uniform(.055,.235)*RATE
        repeats=rng.choice([1,2,3,5,9,16])
        for _ in range(repeats):
            if at>=n: break
            take=min(len(s),n-at)
            shot[at:at+take]+=rng.uniform(.75,1.1)*s[:take]
            at+=int(gap*rng.uniform(.88,1.12))
        if rng.random()<.3:
            delay=int(rng.uniform(.012,.085)*RATE)
            shot[delay:]+=rng.uniform(.1,.50)*shot[:-delay].copy()
    rms=lambda x:max(1e-6,np.sqrt(np.mean(x*x)))
    if rng.random()<.09 and np.any(shot):
        bed*=0
    shot*=10**(rng.uniform(-7,17)/20)/rms(shot)
    bed/=rms(bed)
    scale=10**(rng.uniform(-34,-.4)/20)/max(1e-6,np.max(np.abs(shot+bed)))
    return (shot*scale).astype(np.float32),(bed*scale).astype(np.float32)


def features(bank,rng,batch):
    # Match native time windows at both 16 kHz (256) and 44.1/48 kHz
    # (1024). Bins are interpolated by physical frequency to 0..8 kHz.
    n=int(rng.choice([256,342,372]))
    shots,beds=zip(*(mixture(bank,rng) for _ in range(batch)))
    win=np.sin(np.pi*(np.arange(n)+.5)/n)
    def spectrum(parts):
        fram=np.lib.stride_tricks.sliding_window_view(np.stack(parts),n,axis=1)[:,::n//2]
        return np.fft.rfft(fram*win,axis=-1)/n
    s,b=spectrum(shots),spectrum(beds)
    ix=np.arange(BINS)*n/256
    lo=np.floor(ix).astype(int);hi=np.minimum(lo+1,n//2);frac=ix-lo
    interp=lambda v:v[...,lo]*(1-frac)+v[...,hi]*frac
    m=interp(np.abs(s+b))
    sp=interp(np.abs(s)**2); bp=interp(np.abs(b)**2)
    mask=sp/(sp+bp+1e-12)
    level=np.log1p(750*m)
    weight=np.sqrt(sp+bp+1e-10)
    weight=np.sqrt(weight/(np.mean(weight,axis=-1,keepdims=True)+1e-6)+.015)
    presence=sp.sum(-1)/(sp.sum(-1)+bp.sum(-1)+1e-10)
    expected=np.concatenate([mask,presence[...,None]],axis=-1)
    return [torch.from_numpy(v.astype(np.float32)) for v in (level,expected,weight)]


class MaskNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.embed=nn.Linear(BINS,80)
        self.context=nn.Linear(80*len(LAGS),128)
        self.out=nn.Linear(128,BINS+1)

    def forward(self,x):
        z=torch.relu(self.embed(x))
        lagged=[z if not lag else nn.functional.pad(z,(0,0,lag,0))[:,:z.shape[1]] for lag in LAGS]
        return torch.sigmoid(self.out(torch.relu(self.context(torch.cat(lagged,dim=-1)))))


def loss_fn(pred,truth,weight):
    local,target=pred[...,:BINS],truth[...,:BINS]
    presence=truth[...,-1]
    mask_loss=((local-target).square()*weight*(1.0+1.7*(1-target).square())).mean()
    confidence_loss=nn.functional.binary_cross_entropy(pred[...,-1].clamp(1e-6,1-1e-6),presence,
                                                       weight=1+3*(1-presence).square())
    return mask_loss+.20*confidence_loss


def main():
    start=time.monotonic()
    torch.manual_seed(SEED);torch.set_num_threads(2)
    device=torch.device("cuda" if torch.cuda.is_available() else "cpu")
    rows=inventory(); banks={p:load_audio(rows,p) for p in ("train","validation")}
    counts={p:{k:len(v) for k,v in bank.items()} for p,bank in banks.items()}
    print(counts,device,flush=True)
    # Precompute scenes with independent seeds, then draw batches on GPU.
    def dataset(partition, batches, seed):
        rng=np.random.default_rng(seed)
        xs,ys,ws=[],[],[]
        for i in range(batches):
            x,y,w=features(banks[partition],rng,16)
            # Crop to 80 frames for a consistent tensor when window sizes change.
            xs.append(x[:,:80]);ys.append(y[:,:80]);ws.append(w[:,:80])
        return tuple(torch.cat(v).to(device) for v in (xs,ys,ws))
    train=dataset("train",450,SEED)
    valid=dataset("validation",32,SEED+1)
    net=MaskNet().to(device);optim=torch.optim.AdamW(net.parameters(),lr=.002)
    best=float("inf"); history=[]
    for epoch in range(24):
        if epoch==15: optim.param_groups[0]["lr"]=.0007
        for idx in torch.randperm(len(train[0]),device=device).split(32):
            x,y,w=(v[idx] for v in train)
            optim.zero_grad();loss=loss_fn(net(x),y,w);loss.backward();optim.step()
        with torch.no_grad():
            vloss=float(np.mean([float(loss_fn(net(x),y,w)) for x,y,w in
                zip(*(v.split(32) for v in valid))]))
        history.append(vloss)
        if vloss<best:
            best=vloss
            chosen={n:p.detach().cpu().numpy().copy() for n,p in net.named_parameters()}
            best_epoch=epoch+1
        print(f"epoch {epoch+1} validation {vloss:.5f}",flush=True)
    # Per-output symmetric int8 rows; JSON remains native to the offline build.
    import base64
    layers=[]
    for key in ("embed","context","out"):
        w=chosen[key+".weight"];scale=np.maximum(np.max(np.abs(w),axis=1)/127,1e-12)
        signed=np.rint(w/scale[:,None]).astype(np.int8)
        layers.append(dict(input=w.shape[1],output=w.shape[0],
            scale=[float(f"{v:.8g}") for v in scale], bias=[float(f"{v:.8g}") for v in chosen[key+".bias"]],
            weight=base64.b64encode(signed.tobytes()).decode("ascii")))
        state=net.get_submodule(key);state.weight.data.copy_(torch.from_numpy(signed*scale[:,None]).to(device))
        state.bias.data.copy_(torch.from_numpy(chosen[key+".bias"]).to(device))
    with torch.no_grad():
        vloss=float(np.mean([float(loss_fn(net(x),y,w)) for x,y,w in zip(*(v.split(32) for v in valid))]))
    save(OUT,dict(format=2, sampleRate=RATE, bins=BINS, lags=LAGS, logScale=750, layers=layers),compact=True)
    report=dict(seed=SEED, trainingMixes=len(train[0]),validationMixes=len(valid[0]),epochs=len(history),
                bestEpoch=best_epoch,validationLossByEpoch=history,quantizedValidationLoss=vloss,
                trainingCorpus=counts,elapsedSeconds=time.monotonic()-start,device=str(device),
                modelSha256=hashlib.sha256(OUT.read_bytes()).hexdigest(),sources=rows)
    save(EVIDENCE/"gunshot-training.json",report)
    # Calibration on waveform/distortion metrics must precede packaging.
    print("saved",report["modelSha256"],report["elapsedSeconds"],flush=True)


if __name__=="__main__":
    import argparse
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument("--verify-weights",action="store_true",help="Skip training. Check published weights, credits and independent PyTorch output.")
    if args.parse_args().verify_weights:
        evidence=read(EVIDENCE/"gunshot-training.json")
        assert hashlib.sha256(OUT.read_bytes()).hexdigest()==evidence["modelSha256"]
        notices(evidence["sources"],evidence["modelSha256"])
        parity_vectors()
        print("Verified",evidence["modelSha256"])
    else:
        main()
