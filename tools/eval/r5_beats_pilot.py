"""PretrainedSED BEATs (independent control-only listener). Never opens natural scenes.

Use upstream git revision and BEATs_strong_1 from release v0.0.1. The operating
point was predeclared: use the middle demonstration threshold 0.2 and median
window 9 for every output class, before seeing any responses from this model.
"""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import subprocess
import sys
import wave
import numpy as np
from scipy.ndimage import median_filter

BASE=Path("work/r5-pretrained-sed").resolve()
CONTROLS=Path("work/r5-listener-pilot")
EVIDENCE=Path("eval/r5/beats-listener-pilot.json")
REV="1aa47e482f7e89904cba2338999345025d8b4e36"
WEIGHT_SHA="db13a79ae90a0cfd0f9911a6a1d8cdb89324322bee642dcfe32de022123b8b54"
common=runpy.run_path(str(Path(__file__).with_name("r5-sed-pilot.py")))
MAPPING,read,new=common["MAPPING"],common["read"],common["write_new"]
sha=lambda data: hashlib.sha256(data).hexdigest()


def listen():
    sys.path[:0]=[str(Path("work/r5-pretrained-py").resolve()),str(BASE)]
    import torch, torchaudio
    import config
    config.RESOURCES_FOLDER=str(BASE/"resources")
    from models.beats.BEATs_wrapper import BEATsWrapper
    from models.prediction_wrapper import PredictionsWrapper
    from data_util.audioset_classes import as_strong_train_classes
    assert subprocess.check_output(["git","-C",str(BASE),"rev-parse","HEAD"],text=True).strip()==REV
    assert subprocess.check_output(["git","-C",str(BASE),"diff","--name-only"],text=True).strip()==""
    weight=BASE/"resources/BEATs_strong_1.pt"
    assert weight.is_file()
    fingerprint=sha(weight.read_bytes())
    if fingerprint!=WEIGHT_SHA: raise ValueError("Unexpected BEATs weights")
    device="cuda" if torch.cuda.is_available() else "cpu"
    torch.set_num_threads(4)
    model=PredictionsWrapper(BEATsWrapper(),checkpoint="BEATs_strong_1").eval().to(device)
    names=as_strong_train_classes
    indices={id:[names.index(n) for n in classes if n in names] for id,classes in MAPPING.items()}
    assert len(names)==447 and all(indices.values())
    rows=[]
    for name in read(CONTROLS/"queue.json"):
        assert Path(name).name==name
        file=CONTROLS/"audio"/name
        with wave.open(str(file),"rb") as wav:
            assert (wav.getframerate(),wav.getnchannels(),wav.getsampwidth(),wav.getnframes())==(16000,1,2,80000)
            pcm=np.frombuffer(wav.readframes(80000),dtype="<i2").astype(np.float32)/32768
        batch=torch.from_numpy(np.pad(pcm,(0,80000))).unsqueeze(0).to(device)
        with torch.inference_mode():
            logits,_=model(model.mel_forward(batch))
            assert tuple(logits.shape)==(1,447,250)
            probs=torch.sigmoid(logits[0]).T.cpu().numpy()
        smooth=median_filter(probs,size=(9,1))[:125]
        events=[]
        for id,cols in indices.items():
            active=np.any(smooth[:,cols]>.2,axis=1)
            edges=np.diff(np.r_[False,active,False].astype(int))
            for a,b in zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)):
                events.append([id,round(a*.04,2),round(b*.04,2)])
        rows.append(dict(file=name,sha256=sha(file.read_bytes()),events=events))
    new(CONTROLS/"beats-responses.json",dict(rows=rows,device=device,torch=torch.__version__,
        torchaudio=torchaudio.__version__,modelSha256=fingerprint,upstreamRevision=REV))
    print("Sealed",len(rows),"blind responses")


def grade():
    response=CONTROLS/"beats-responses.json"
    run=read(response)
    truth={r["file"]:r for r in read(CONTROLS/"truth-restricted.json")}
    assert set(truth)=={row["file"] for row in run["rows"]}
    hits=dict.fromkeys(MAPPING,0); spurious=dict.fromkeys(MAPPING,0); clear=0
    for r in run["rows"]:
        t=truth[r["file"]]
        assert r["sha256"]==t["sha256"]
        if not t["events"]: clear+=not r["events"]
        for id,a,b in t["events"]:
            hits[id]+=any(k==id and min(b,y)>max(a,x) for k,x,y in r["events"])
        for id in MAPPING:
            if not any(k==id for k,_,_ in t["events"]):
                spurious[id]+=any(k==id for k,_,_ in r["events"])
    output={k:v for k,v in run.items() if k!="rows"}
    output.update(model="BEATs_strong_1 from PretrainedSED v0.0.1",operatingPoint=.2,medianFrames=9,
                  frameMs=40,mapping=MAPPING,positiveHitsOf3=hits,negativeClearOf8=clear,spuriousClassOccurrences=spurious,
                  predictionsSha256=sha(response.read_bytes()),passedPilot=min(hits.values())>=2 and clear>=7,
                  detail=[dict(**r,expected=truth[r["file"]]["events"]) for r in run["rows"]])
    new(EVIDENCE,output);print(hits,clear,output["passedPilot"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=["listen","grade"])
    globals()[p.parse_args().stage]()
