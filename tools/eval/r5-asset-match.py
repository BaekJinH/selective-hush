"""Detect exact Red Eclipse firing/explosion asset waveforms in anonymous dev PCM."""
import argparse
import hashlib
import json
import re
import subprocess
import wave
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from scipy.signal import find_peaks, oaconvolve, resample, resample_poly


REV = "3b1f0288623111172b86ea7bf58a77d969b7c920"
BASE = "4baf830914020fa2e72b8a52cded29d81b9f2de0"
SCENES = Path("fixtures/r5-dev/scenes")
LIB = Path("work/r5-asset")
OUT = Path("eval/r5")
RATE = 8000
RATES = (0.96, 0.98, 1.0, 1.02, 1.04)
SHA = lambda b: hashlib.sha256(b).hexdigest()


def read(path):
    return json.loads(path.read_text("utf8"))


def save(path, body):
    with path.open("x", encoding="utf8", newline="\n") as out:
        json.dump(body,out,indent=2,ensure_ascii=False,allow_nan=False)
        out.write("\n")


def prepare():
    LIB.mkdir(exist_ok=True,parents=True)
    tree = json.load(urlopen("https://api.github.com/repos/redeclipse/sounds/git/trees/"+REV+"?recursive=1"))
    src = f"https://raw.githubusercontent.com/redeclipse/sounds/{REV}/"
    files=[]
    for obj in tree["tree"]:
        path=obj["path"]
        shot = re.fullmatch(r"weapons/(?:pistol|rifle|shotgun|smg)/(?:primary|secondary)\d*\.ogg",path)
        boom = re.fullmatch(r"weapons/(?:[^/]+/)?explode[23]?\.ogg",path)
        if not shot and not boom:
            continue
        dest = LIB/path
        dest.parent.mkdir(exist_ok=True,parents=True)
        if not dest.exists():
            dest.write_bytes(urlopen(src+path,timeout=25).read())
        data=dest.read_bytes()
        git_hash=hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()
        assert git_hash==obj["sha"] and len(data)==obj["size"]
        files.append(dict(path=path,label="gunshot" if shot else "explosion",
            source=src+path,gitBlob=git_hash,bytes=len(data),sha256=SHA(data)))
    save(OUT/"asset-library.json",dict(revision=REV,files=files,credit="Red Eclipse Team, 2009–2015",
        license="CC BY-SA 3.0 or later",terms=src+"readme.txt",
        inventory=f"https://github.com/redeclipse/base/blob/{BASE}/doc/all-licenses.txt",
        usage=f"https://github.com/redeclipse/base/blob/{BASE}/config/sounds/weapons.cfg"))
    print("Verified",len(files),"assets")


def emphasis(pcm):
    return np.r_[pcm[0], pcm[1:]-.90*pcm[:-1]].astype("float32")


def make_bank(meta):
    kernels=[]
    for record in meta["files"]:
        file=LIB/record["path"]
        assert SHA(file.read_bytes())==record["sha256"]
        raw=subprocess.check_output(["ffmpeg","-v","error","-nostdin","-i",str(file),
            "-ar",str(RATE),"-ac","1","-f","f32le","pipe:1"])
        pcm=emphasis(np.frombuffer(raw,dtype="<f4"))
        size=min(len(pcm),round(RATE*.192))
        if size<round(RATE*.120):
            continue
        energy=np.r_[0.,np.cumsum(pcm.astype("float64")**2)]
        start=int(np.argmax(energy[size:]-energy[:-size]))
        template=pcm[start:start+size]
        seed=int(record["sha256"][:16],16)
        rng=np.random.default_rng(seed)
        noise=rng.normal(0,np.sqrt(np.mean(template**2)),len(template)*5).astype("float32")
        noise[2*size:3*size]+=template
        peaks,_=locate(noise,template)
        if not any(abs(p[0]-2*size)<=2 for p in peaks):
            continue
        info=dict(path=record["path"],label=record["label"],assetStartS=start/RATE)
        for speed in RATES:
            y=resample(template,round(size/speed)).astype("float32") if speed!=1 else template
            kernels.append((dict(**info,kind="forward",speed=speed),y))
        kernels.append((dict(**info,kind="reversed",speed=1),template[::-1].copy()))
        fft=np.fft.rfft(template)
        rotations=rng.uniform(0,2*np.pi,len(fft))
        rotations[0]=0
        if size%2==0:
            rotations[-1]=0
        surrogate=np.fft.irfft(fft*np.exp(1j*rotations),n=size).astype("float32")
        kernels.append((dict(**info,kind="randomPhase",speed=1),surrogate))
    return kernels


def locate(audio,template,sums=None):
    n=len(template)
    if sums is None:
        sums = rolling_sums(audio)
    c,e=sums
    square=np.maximum(e[n:]-e[:-n]-(c[n:]-c[:-n])**2/n,1e-14)
    y=template-template.mean()
    rho=oaconvolve(audio,y[::-1],mode="valid")/np.sqrt(square*np.dot(y,y))
    rho[square<n*(1/32768)**2]=0  # unsigned FFT roundoff on sub-quantization silence
    peaks,_=find_peaks(np.r_[-2.,rho,-2.],height=.65,distance=max(1,int(RATE*.04)))
    accepted=[]
    for a in peaks-1:
        x=audio[a:a+n]
        half=n//2
        h=[float(np.corrcoef(i,j)[0,1]) for i,j in ((x[:half],y[:half]),(x[half:],y[half:]))]
        if all(v>=.45 for v in h):
            accepted.append((int(a),float(rho[a]),h))
    return accepted,float(np.max(rho))


def rolling_sums(audio):
    x=audio.astype("float64")
    return np.r_[0.,np.cumsum(x)],np.r_[0.,np.cumsum(x*x)]


def scan():
    policy=Path(__file__).with_name("r5-asset-match-policy.md")
    library=OUT/"asset-library.json"
    meta=read(library)
    bank=make_bank(meta)
    queue=SCENES/"review-queue.json"
    bound=SHA(queue.read_bytes())
    assert bound=="ac2f21fb0cd09c86c2bfd3c7d99448e91b80c3d43f41fbaebee3a85c7d3c28b4"
    measured=[]
    for r in read(queue):
        assert re.fullmatch(r"audio/[0-9a-f]{24}\.wav",r["file"])
        file=SCENES/r["file"]
        assert SHA(file.read_bytes())==r["sha256"]
        with wave.open(str(file),"rb") as w:
            assert (w.getframerate(),w.getnchannels(),w.getsampwidth())==(16000,1,2)
            y=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2").astype("float32")/32768
        x=emphasis(resample_poly(y,1,2))
        sums=rolling_sums(x)
        maxima=dict.fromkeys(("forward","reversed","randomPhase"),0.)
        hits=[]
        for info,template in bank:
            peaks,top=locate(x,template,sums)
            maxima[info["kind"]]=max(maxima[info["kind"]],top)
            for a,rho,halves in peaks:
                hits.append(dict(**info,startMs=a*1000/RATE,endMs=(a+len(template))*1000/RATE,
                                 correlation=rho,halfCorrelations=halves))
        measured.append(dict(**r,peaks=hits,maxCorrelation=maxima))
    save(OUT/"asset-scan-anonymous.json",dict(queueSha256=bound,librarySha256=SHA(library.read_bytes()),
       preregistrationSha256=SHA(policy.read_bytes()),scriptSha256=SHA(Path(__file__).read_bytes()),
       templates={a["path"]:a["assetStartS"] for a,_ in bank},totalKernels=len(bank),files=measured))


def join():
    path=OUT/"asset-scan-anonymous.json"
    scan=read(path)
    sources={r["file"]:r for r in read(SCENES/"sources.json")}
    events=[]; ambiguous=[]; negatives=[]; maxima=[]
    for r in scan["files"]:
        s=sources[r["file"]]
        assert r["sha256"]==s["sha256"]
        maxima.append(r["maxCorrelation"])
        peaks=[]
        for peak in r["peaks"]:
            if peak["kind"]=="forward":
                peaks.append(peak)
            else:
                negatives.append(dict(file=r["file"],**peak))
        # Greedy amplitude-ordered suppression prevents a long burst chaining together.
        while peaks:
            top=max(peaks,key=lambda e:e["correlation"])
            nearby=[e for e in peaks if abs(e["startMs"]-top["startMs"])<=120]
            peaks=[e for e in peaks if abs(e["startMs"]-top["startMs"])>120]
            different=[e for e in nearby if e["label"]!=top["label"]]
            row=dict(file=r["file"],source=s["source"],genre=s["genre"],work=s["title"],
                     sourceMatchedFromSec=s["sourceStartSec"]+top["startMs"]/1000,**top)
            if different and top["correlation"]-max(e["correlation"] for e in different)<.12:
                ambiguous.append(row)
            else:
                events.append(row)
    save(OUT/"asset-match-results.json",dict(anonymousScanSha256=SHA(path.read_bytes()),scenes=len(maxima),
       maxima={k:max(m[k] for m in maxima) for k in maxima[0]},negativeControlHits=negatives,
       claims=events if not negatives else [],ambiguous=ambiguous,withheld=len(events) if negatives else 0,
       confirmedCleanMs=0,reviewStatus="partial positive-only asset evidence; review pending"))
    print("control hits",len(negatives),"positive matches",len(events),"ambiguous",len(ambiguous))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("step",choices=("prepare","scan","join"))
    globals()[p.parse_args().step]()
