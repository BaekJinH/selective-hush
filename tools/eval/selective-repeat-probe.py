"""Prepare or score earlier-development-only tests of sample-matched repeated effects."""
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

spec=importlib.util.spec_from_file_location("training",Path(__file__).with_name("train-selective-gunshot.py"))
training=importlib.util.module_from_spec(spec)
spec.loader.exec_module(training)
ROOT=Path("work/selective-repeat-validation")
R=16000


def main():
    rows=training.read("eval/selective/gunshot-training.json")["sources"]
    bank=training.load_audio(rows,"validation")
    rng=np.random.default_rng(70992)
    items=[]
    def put(code,kind,s,b):
        # Keep all generated input waveforms available only in the local work directory.
        scale=.84/max(np.max(abs(s+b)),1e-6)
        a=(s*scale).astype("<f4");bg=(b*scale).astype("<f4")
        (a+bg).astype("<f4").tofile(ROOT/(code+".f32"))
        np.savez(ROOT/(code+".npz"),s=a,b=bg)
        items.append(dict(id=code,kind=kind,samples=len(bg)))
    ROOT.mkdir(parents=True,exist_ok=True)
    for i,w in enumerate(bank["shot"]):
        for variant in ["fixed","jitter","single"]:
            b=training.crop(bank["bed"][i%len(bank["bed"])],4*R,rng)
            s=np.zeros(len(b),np.float32)
            # Preserve recording phase; overlap naturally with the preceding tail.
            at=R//2
            for pulse in range(1 if variant=="single" else 24):
                if at>=len(s):break
                n=min(len(s)-at,len(w))
                s[at:at+n]+=w[:n]*(rng.uniform(.75,1.18) if variant=="jitter" else 1)
                at+=int((.080+i*.009)*R*(rng.uniform(.75,1.25) if variant=="jitter" else 1))
            for snr in [0,9]:
                g=np.sqrt(np.mean(s*s))/max(np.sqrt(np.mean(b*b)),1e-6)*10**(-snr/20)
                put(f"{variant}-{i}-{snr}",variant,s,b*g)
    for i,raw in enumerate(bank["bed"]):
        put(f"natural-{i}","natural",np.zeros_like(raw),raw)
        rep=training.crop(raw,round(.145*R),rng)
        for kind in ["voice","drums","notes"]:
            dt=np.arange(len(rep))/R
            if kind=="drums":
                shape=(.4*rng.normal(size=len(dt))+np.sin(2*np.pi*(52*dt+1-np.exp(-dt/.012))))*np.exp(-dt/.021)
            elif kind=="notes":
                shape=(np.sin(2*np.pi*195*dt)+.3*np.sin(2*np.pi*390*dt))*np.exp(-dt/.047)
            else:shape=rep
            s=np.zeros(4*R,np.float32)
            for at in range(R//2,len(s)-len(shape),int((.092+.011*i)*R)):
                s[at:at+len(shape)]+=shape
            put(f"{kind}-{i}",kind,np.zeros_like(s),s+training.crop(raw,len(s),rng)*.08)
    training.save(ROOT/"manifest.json",items)


def score():
    metadata=training.read(ROOT/"render.json")
    ds=[]
    for row in metadata:
        id=row["id"]; stems=np.load(ROOT/(id+".npz"));s,b=stems["s"],stems["b"]
        arm=[np.fromfile(ROOT/(id+"."+k+".f32"),"<f4") for k in ["base","repeat"]]
        x=s+b
        if np.any(s):
            active=np.abs(s)>np.max(np.abs(s))*.01
            refs=np.stack([s[active],b[active]],axis=0).astype("float64")
            proj=np.linalg.solve(refs@refs.T,refs)
            for k,y in zip(["base","repeat"],arm):
                a,v=20*np.log10(np.maximum(1e-12,np.abs(proj@y[active])));row[k]=dict(shotDb=a,bedDb=v)
        else:
            def energy(v):
                n=(len(x)//160)*160
                return np.mean(v[:n].reshape(-1,160)**2,axis=-1)
            e=energy(x)
            active=e>=1e-6
            row["active"]=int(active.sum())
            for k,y in zip(["base","repeat"],arm):
                diff=np.abs(10*np.log10(np.maximum(1e-16,energy(y))/np.maximum(e,1e-16)))
                row[k]=dict(change=int(np.sum((diff>3)&active)))
        row["changedSamples"]=int(np.sum(np.abs(arm[0]-arm[1])>1e-5))
        ds.append(row)
    rep=[r for r in ds if r["kind"] in ["fixed","jitter"]]
    neg=[r for r in ds if "active" in r]
    add=float(np.median([r["base"]["shotDb"]-r["repeat"]["shotDb"] for r in rep]))
    bed=float(np.median([abs(r["repeat"]["bedDb"]) for r in rep]))
    negp=100*sum(r["repeat"]["change"]-r["base"]["change"] for r in neg)/sum(r["active"] for r in neg)
    report=dict(rate=R,addedShotAttenuationMedianDb=add,medianAbsBedDb=bed,extraControlPercentagePoints=negp,
        decision="GO" if add>=3 and bed<=1 and negp<=.25 else "NO-GO",cases=ds)
    training.save(Path("eval/selective/repeat-earlier-dev.json"),report)
    print(report["decision"],add,bed,negp)


if __name__=="__main__":
    if sys.argv[1:] == ["prepare"]:main()
    elif sys.argv[1:] == ["score"]:score()
    else:raise ValueError("Use prepare or score")
