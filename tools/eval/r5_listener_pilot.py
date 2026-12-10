"""Feasibility only: can an independent audio-language model follow blind interval annotation?

`python tools/eval/r5_listener_pilot.py prepare|listen|grade`. The listener
reads only anonymous WAVs. It cannot access source filenames, control keys or
any target detector output via the prompt. It only connects to a local server.
An exact pilot pass requires >=2/3 interval hits per class and >=7/8 clear blank
controls. This is a screen, not the independent 10/class natural-bed QC.
"""
import argparse
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import time
from urllib.request import ProxyHandler, Request, build_opener
import wave

import numpy as np

ROOT = Path("work/r5-listener-pilot")
MODEL = Path("work/r5-listener")
OUT = Path("eval/r5")
CLASSES = ("scream","gunshot","explosion","chewing","dog_bark","siren","baby_cry","glass_break")
PROMPT = """Listen carefully to the supplied five-second audio and review all eight possible events, as if transcribing sounds. Mark only audible foreground or incidental sounds:
scream = actual human scream or yell; gunshot = firearm-like shot or gunfire; explosion = explosive blast, burst or boom (not ordinary claps); chewing = mouth chewing or biting; dog_bark = dog barking; siren = alarm/emergency vehicle siren; baby_cry = audible infant crying or human sobbing; glass_break = actual glass breaking/shattering.
Any of these may or may not occur, including in games. A bang alone may be ambiguous. Never infer an event just because its name appears here. Give start and end in seconds from the beginning, 0 through 5. Do not transcribe speech. Return precisely one JSON object {"events":[["class_id",start,end]],"uncertain":[[start,end]]}. If no target is audible and none is ambiguous, return {"events":[],"uncertain":[]}."""
PORT = 18453
local = build_opener(ProxyHandler({})).open


def write(file, obj):
    file.parent.mkdir(exist_ok=True,parents=True)
    file.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


def load(file):
    return json.loads(file.read_text("utf8"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def blank(index):
    rng = np.random.default_rng(38591+index)
    t = np.arange(80000)/16000
    if index==0: return np.zeros(len(t))
    if index<3:
        smoothed=np.convolve(rng.normal(size=len(t)), np.ones(41)/41, mode="same")
        return .06*smoothed
    if index<5:
        return .012*(np.sin(2*np.pi*196*t)+np.sin(2*np.pi*246.94*t)+np.sin(2*np.pi*293.66*t))*(.6+.15*np.cos(3*t))
    phrase=["Today the train arrives at twelve and the room is ready for our meeting",
            "The paper rests on a quiet table beside a book and a pencil",
            "We came here to talk about what we saw in the garden yesterday"][index-5]
    result=subprocess.check_output(["ffmpeg","-v","error","-f","lavfi","-i","flite=text="+phrase,
                                    "-t","5","-ar","16000","-ac","1","-f","s16le","pipe:1"])
    return np.pad(np.frombuffer(result,dtype="<i2")/32768,(0,(80000-len(result)//2)))[:80000]


def prepare():
    rng=np.random.default_rng(7091)
    data=Path("fixtures/r4-dev")
    rows=load(data/"sources.json")
    (ROOT/"audio").mkdir(exist_ok=True,parents=True)
    truth=[]
    def store(samples,events,source):
        bio=io.BytesIO()
        with wave.open(bio,"wb") as out:
            out.setparams((1,2,16000,0,"NONE","not compressed"))
            pcm=np.rint(np.clip(samples,-.999,.999)*32767).astype("<i2")
            out.writeframes(pcm.tobytes())
        payload=bio.getvalue()
        name=digest(b"listener-pilot-1"+payload)[:24]+".wav"
        (ROOT/"audio"/name).write_bytes(payload)
        truth.append(dict(file=name,events=events,source=source,sha256=digest(payload)))
    for id in CLASSES:
        candidates=sorted((r for r in rows if r["label"]==id),
                          key=lambda r:digest(("r5-control-A:"+r["sha256"]).encode()))
        for n,r in enumerate(candidates[:3]):
            with wave.open(str(data/r["file"]),"rb") as w:
                chunk=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2")/32768
            begin=int(round(r["onsetMs"]*16)); end=int(round(r["offsetMs"]*16))
            # At most three seconds of the designated original event.
            event=chunk[begin:min(end,begin+48000)]
            at=int(rng.integers(4000,76000-len(event)))
            samples=blank(1+n%2)
            gain=.45/(np.max(np.abs(event))+1e-8)
            samples[at:at+len(event)] += event*gain
            store(samples,[[id,at/16000,(at+len(event))/16000]],r["source"])
    for n in range(8): store(blank(n),[],f"generated control {n}")
    write(ROOT/"truth-restricted.json",truth)
    write(ROOT/"queue.json",sorted([r["file"] for r in truth]))
    print(len(truth),"blind controls")


def listen():
    if (ROOT/"responses.json").exists():
        raise ValueError("Pilot already completed")
    exe=MODEL/"llama/llama-server.exe"
    flags=[str(exe),"-m",str(MODEL/"Qwen2.5-Omni-7B-Q4_K_M.gguf"),"--mmproj",str(MODEL/"mmproj-Qwen2.5-Omni-7B-Q8_0.gguf"),
           "--host","127.0.0.1","--port",str(PORT),"-c","4096","-ngl","99","--parallel","1","--jinja","--no-webui"]
    with (ROOT/"server.log").open("w",encoding="utf8") as log:
        p=subprocess.Popen(flags,stdout=log,stderr=log,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        try:
            for _ in range(180):
                if p.poll() is not None: raise RuntimeError("Local listener exited: see server.log")
                try:
                    with local(f"http://127.0.0.1:{PORT}/health",timeout=2) as r:
                        if r.status==200:break
                except OSError: pass
                time.sleep(1)
            else: raise RuntimeError("Listener startup timed out")
            results=[]
            for name in load(ROOT/"queue.json"):
                payload=(ROOT/"audio"/name).read_bytes()
                content=[{"type":"input_audio","input_audio":{"data":base64.b64encode(payload).decode(),"format":"wav"}},
                         {"type":"text","text":PROMPT}]
                req=Request(f"http://127.0.0.1:{PORT}/v1/chat/completions",method="POST",
                            headers={"Content-Type":"application/json"},data=json.dumps(dict(
                            messages=[dict(role="user",content=content)],temperature=0,seed=1,max_tokens=160)).encode())
                start=time.monotonic()
                with local(req,timeout=150) as resp:
                    answer=json.load(resp)["choices"][0]["message"]["content"]
                results.append(dict(file=name,sha256=digest(payload),raw=answer,seconds=round(time.monotonic()-start,3)))
                print("listener completed",len(results),flush=True)
                write(ROOT/"responses.partial.json",results)
            write(ROOT/"responses.json",results)
        finally:
            p.terminate();p.wait(timeout=30)


def grade():
    answers=load(ROOT/"responses.json")
    expected={r["file"]:r for r in load(ROOT/"truth-restricted.json")}
    detail=[]
    for a in answers:
        known=expected[a["file"]]; assert known["sha256"]==a["sha256"]
        try:
            msg=a["raw"]; obj=json.loads(msg[msg.index("{"):msg.rindex("}")+1])
            observed=obj["events"]; unknown=obj["uncertain"]
            if any(id not in CLASSES or not 0<=start<end<=5 for id,start,end in observed): raise ValueError("range")
            hit=any(id==eid and min(end,eend)>max(start,estart) for id,start,end in observed for eid,estart,eend in known["events"])
            clear=not observed and not unknown; valid=True
        except (ValueError,KeyError,TypeError):
            observed=[];unknown=[];valid=False;hit=clear=False
        detail.append(dict(**a,expected=known["events"],controlSource=known["source"],
                           valid=valid,observed=observed,uncertain=unknown,intervalHit=hit,clear=clear))
    per={id:sum(r["intervalHit"] for r in detail if r["expected"] and r["expected"][0][0]==id) for id in CLASSES}
    blanks=sum(r["clear"] for r in detail if not r["expected"])
    result=dict(model="Qwen2.5-Omni-7B, ggml-org Q4_K_M + Q8 audio projector",prompt=PROMPT,
                source="Previously designated development-only controls; eight generated controls",positiveHitsOf3=per,
                negativeClearOf8=blanks,validOutputs=sum(r["valid"] for r in detail),
                spuriousClassOccurrences={id:sum(any(o[0]==id for o in r["observed"]) for r in detail
                     if not any(e[0]==id for e in r["expected"])) for id in CLASSES},
                passedPilot=min(per.values())>=2 and blanks>=7,detail=detail)
    write(OUT/"listener-pilot.json",result); print(per,blanks,result["passedPilot"])


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage",choices=["prepare","listen","grade"])
    globals()[p.parse_args().stage]()
