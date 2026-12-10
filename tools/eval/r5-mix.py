"""Render paired r5 mixtures only from independently locked, reviewed clean intervals. Never infer."""
import argparse
from collections import Counter
import csv
import io
import math
from pathlib import Path
import wave

import numpy as np

from prepare_fixtures import RATE
from prepare_r3 import digest, read_json
from prepare_r4_positives import pin

SEED = "selective-hush-r5-background-1"
CLASSES = ("scream","gunshot","explosion","glass_break")
GENRES = ("conversation","game","vlog")


def rank(*parts):
    return digest(":".join((SEED,*map(str,parts))).encode())


def wav(path,expected):
    raw=path.read_bytes()
    if digest(raw)!=expected:
        raise ValueError("Audio hash differs "+str(path))
    with wave.open(io.BytesIO(raw)) as f:
        if (f.getsampwidth(),f.getframerate(),f.getnchannels())!=(2,RATE,1):
            raise ValueError("Expected mono 16 kHz PCM16")
        return np.frombuffer(f.readframes(f.getnframes()),"<i2")


def reviewed_scenes(root):
    method=read_json(root/"review-method.json")
    if (method.get("status")!="complete" or method.get("reviewerType") not in
            ("human","published-human","qualified-independent-model") or not method.get("evidence")):
        raise ValueError("A completed independent source review is required: "+str(root))
    for name,key in (("labels.json","labelsSha256"),("review-queue.json","queueSha256")):
        if digest((root/name).read_bytes())!=method.get(key):
            raise ValueError("Review lock hash disagrees: "+name)
    labels=read_json(root/"labels.json")
    sources=read_json(root/"sources.json")
    by_file={r["file"]:r for r in sources}
    if len(by_file)!=len(labels) or {r["file"] for r in labels}!=set(by_file):
        raise ValueError("Reviews must cover every source exactly once")
    result=[]
    for label in labels:
        if label.get("reviewed") is not True or not all(isinstance(label.get(k),list) for k in ("events","uncertain")):
            raise ValueError("Each natural background needs a locked blind review")
        s=by_file[label["file"]]
        pcm=wav(root/s["file"],s["sha256"])
        if label["durationMs"]!=len(pcm)/16 or label.get("sha256",s["sha256"])!=s["sha256"]:
            raise ValueError("Reviewed audio and supplied audio differ")
        spans=sorted((e["onsetMs"],e["offsetMs"]) for e in label["events"]+label["uncertain"])
        if any(not 0<=left<right<=len(pcm)/16 for left,right in spans):
            raise ValueError("Invalid review intervals")
        result.append(dict(source=s,pcm=pcm,excluded=spans))
    return result


def pick(split,pos,scenes,uses):
    candidates=[]
    duration=pos["samples"]/16
    for s in scenes:
        key=s["source"]["source"]
        for start in range(0,math.floor((len(s["pcm"])/16-duration)/1000)+1):
            t=1000*start
            if any(t<b and t+duration>a for a,b in s["excluded"]):
                continue
            order=rank(split,pos["file"],s["source"]["file"],start)
            candidates.append((uses[key],order,start,s))
    for _,_,start,s in sorted(candidates,key=lambda c:(c[0],c[1])):
        a=start*RATE
        piece=s["pcm"][a:a+pos["samples"]].astype(float)/32768
        onset=int(pos["onsetMs"]*16)
        rms=float(np.sqrt(np.mean(piece[onset-RATE:onset]**2)))
        if rms>=.004:
            uses[s["source"]["source"]]+=1
            return s["source"], start*1000, piece, rms
    raise ValueError("No reviewed active interval fits "+pos["file"])


def render_mixed(positive_dir,out,p,source,off,bed,ambient,genre):
    sample=wav(positive_dir/p["file"],p["sha256"]).astype(float)/32768
    onset,offset=int(p["onsetMs"]*16),int(p["offsetMs"]*16)
    start=sample[onset:min(onset+1600,offset)]
    if len(start)<160:
        raise ValueError("Insufficient foreground for fixed 10 ms reference: "+p["file"])
    blocks=start[:len(start)//160*160].reshape(-1,160)
    ref=float(np.percentile(np.sqrt(np.mean(blocks**2,axis=1)),90))
    if ref<=0:
        raise ValueError("Zero onset reference: "+p["file"])
    mult=ref/(ambient*10**(9/20))
    mixed=sample+bed*mult
    divisor=max(1.,float(np.max(np.abs(mixed)))/.999)
    pcm=np.round(mixed/divisor*32767).astype("<i2")
    buf=io.BytesIO()
    with wave.open(buf,"wb") as w:
        w.setparams((1,2,RATE,0,"NONE","not compressed"))
        w.writeframes(pcm.tobytes())
    path=out/p["file"]
    data=buf.getvalue()
    if path.exists() and path.read_bytes()!=data:
        raise ValueError("Refusing to overwrite a different locked mixture: "+str(path))
    if not path.exists():
        path.write_bytes(data)
    return dict(file=p["file"],label=p["group"],group=p["group"],onsetMs=p["onsetMs"],offsetMs=p["offsetMs"],
        samples=len(pcm),sha256=digest(data),positiveFile=p["file"],positiveSha256=p["sha256"],
        source=p["source"],author=p["author"],title=p["title"],license=p["license"],
        bedFile=source["file"],bedSha256=source["sha256"],bedSource=source["source"],
        bedTitle=source["title"],bedAuthor=source["author"],bedLicense=source["license"],genre=genre,
        bedStartMs=off,bedEndMs=off+len(pcm)/16,bedMultiplier=mult,peakDivisor=divisor,
        achievedReferenceDb=20*math.log10(ref/(ambient*mult)),preOnsetBedDbfs=20*math.log10(ambient*mult/divisor),
        edits="Sum isolated foreground and one reviewed clean scene excerpt at the registered onset SNR")


def main(split):
    root=Path("fixtures/r5-"+split)
    scenes=reviewed_scenes(root/"scenes")
    positives=read_json(root/"positives/sources.json")
    out=root/"mixed"
    (out/"audio").mkdir(parents=True,exist_ok=True)
    uses=Counter()
    rows=[]
    for group in CLASSES:
        members=sorted((p for p in positives if p["group"]==group),key=lambda p:rank(split,group,p["file"]))
        genres=sorted(GENRES,key=lambda g:rank(split,group,g))
        for i,p in enumerate(members):
            genre=genres[i%len(genres)]
            eligible=[s for s in scenes if s["source"]["genre"]==genre]
            source,off,bed,ambient=pick(split,p,eligible,uses)
            rows.append(render_mixed(root/"positives",out,p,source,off,bed,ambient,genre))
    pin(out/"sources.json",rows)
    buf=io.StringIO(newline="")
    writer=csv.writer(buf,lineterminator="\n")
    writer.writerow(["file","class","onsetMs","offsetMs"])
    writer.writerows([r[k] for k in ("file","label","onsetMs","offsetMs")] for r in rows)
    labels=buf.getvalue().encode()
    if (out/"labels.csv").exists() and (out/"labels.csv").read_bytes()!=labels:
        raise ValueError("Existing mixture labels differ")
    (out/"labels.csv").write_bytes(labels)
    pin(out/"audit.json",dict(split=split,seed=SEED,records=len(rows),classes=Counter(r["label"] for r in rows),
        genreCounts=Counter(r["genre"] for r in rows),usesByOriginal=uses,labelsSha256=digest(labels),
        positiveLabelsSha256=digest((root/"positives/labels.csv").read_bytes()),
        sceneLabelsSha256LF=digest((root/"scenes/labels.json").read_text("utf8").encode()),
        policySha256LF=digest(Path("tools/eval/r5-mix-policy.md").read_text("utf8").encode())))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("split",choices=["dev","holdout"])
    main(p.parse_args().split)
