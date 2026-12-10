"""Build auxiliary source-disjoint conversation controls from FSD50K's human-refined evaluation labels."""
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import runpy
import wave

from prepare_fixtures import BASE,CACHE,RATE,REV,decode,fetch
from prepare_r3 import digest,read_json
from prepare_r4_positives import pin,source_objects

ROOT=Path("fixtures/r5-supplement")
# A broad dog, glass, cry or crowd label cannot establish an audible bark, break, baby or scream.
# Unknown also catches every raw co-label outside this conservative conversation whitelist.
SAFE={"Conversation","Male_speech_and_man_speaking","Female_speech_and_woman_speaking",
      "Child_speech_and_kid_speaking","Speech","Chatter","Walk_and_footsteps","Chirp_and_tweet","Cough"}
EXPLICIT={"Screaming":"scream","Yell":"scream","Gunshot_and_gunfire":"gunshot","Machine_gun":"gunshot",
    "Cap_gun":"gunshot","Explosion":"explosion","Boom":"explosion","Burst_and_pop":"explosion",
    "Chewing_and_mastication":"chewing","Biting":"chewing","Bark":"dog_bark","Bow-wow":"dog_bark",
    "Siren":"siren","Police_car_(siren)":"siren","Ambulance_(siren)":"siren","Civil_defense_siren":"siren",
    "Fire_engine_and_fire_truck_(siren)":"siren","Baby_cry_and_infant_cry":"baby_cry","Shatter":"glass_break"}
SEED="hush-r5-unscored-supplement-1"


def main():
    root=ROOT
    (root/"audio").mkdir(parents=True,exist_ok=True)
    history=runpy.run_path("tools/eval/r5-positives.py")["history"]()
    selected=[r for side in ("dev","holdout") for r in read_json(Path(f"fixtures/r5-{side}/positives/selection.json"))]
    history["ids"].update(r["id"] for r in selected if r["corpus"]=="FSD50K")
    history["creators"].update(r["recordist"] for r in selected)
    history["originals"].update(r["lfsSha256"] for r in selected if r.get("lfsSha256"))
    # Only pilot-source identities are relevant here, never any pilot predictions.
    pilot=Path("work/r5-listener-pilot/truth-restricted.json")
    historical_pilot=sorted({m.group(1) for r in read_json(pilot)
        if (m:=re.search(r"freesound\.org/s/(\d+)",r.get("source","")))})
    history["ids"].update(historical_pilot)
    metadata=read_json(fetch(BASE+"metadata/eval_clips_info_FSD50K.json",CACHE/"eval_clips_info_FSD50K.json"))
    labels=fetch(BASE+"metadata/collection/collection_eval.csv",CACHE/"collection_eval.csv")
    inventory=[]
    for label in csv.DictReader(labels.read_text("utf8").splitlines()):
        fsid=label["fname"]
        tags=set(label["labels"].split(","))
        if "Conversation" not in tags:
            continue
        r=metadata[fsid]
        if fsid in history["ids"] or not any(x in r["license"] for x in ("/zero/","/by/","/by-sa/")):
            continue
        conflicts=sorted(tags-SAFE-EXPLICIT.keys())
        present=sorted({EXPLICIT[t] for t in tags if t in EXPLICIT})
        status="present" if present else "unknown" if conflicts else "clean"
        inventory.append(dict(id=fsid,rawTags=sorted(tags),status=status,positiveClasses=present,
            uncertainTags=conflicts,author=r["uploader"],title=r["title"],license=r["license"],
            source=f"https://freesound.org/s/{fsid}/",datasetPath=f"clips/eval/{fsid}.wav"))
    objects=source_objects([r["datasetPath"] for r in inventory])
    seen=set()
    for r in sorted(inventory,key=lambda r:digest(f"{SEED}:{r['id']}".encode())):
        who="fs:"+r["author"].casefold()
        r.update(objects[r["datasetPath"]])
        if who in history["creators"]:
            r["exclusion"]="prior uploader"
        elif who in seen:
            r["exclusion"]="one recording per uploader, fixed digest order"
        elif r.get("lfsSha256") in history["originals"]:
            r["exclusion"]="previous original SHA-256"
        else:
            r["exclusion"]=None
            seen.add(who)
    inventory.sort(key=lambda r:int(r["id"]))
    pin(root/"selection.json",inventory)
    out=[]
    for r in (r for r in inventory if not r["exclusion"]):
        src=fetch(BASE+r["datasetPath"],CACHE/"r5"/("supplement-"+r["id"]+".wav"))
        if digest(src.read_bytes())!=r["lfsSha256"]:
            raise ValueError("Unexpected original")
        pcm=decode(src)
        buffer=io.BytesIO()
        with wave.open(buffer,"wb") as w:
            w.setparams((1,2,RATE,0,"NONE","not compressed"));w.writeframes(pcm.astype("<i2").tobytes())
        data=buffer.getvalue()
        name=f"audio/conversation-{r['id']}.wav"
        path=root/name
        if path.exists() and data!=path.read_bytes():
            raise ValueError("Existing audio differs")
        if not path.exists():
            path.write_bytes(data)
        out.append({**r,"file":name,"sha256":digest(data),"durationMs":len(pcm)/16,
            "edits":"Whole original, resampled to 16 kHz mono PCM16, no padding or cropping"})
    assert len(out)==len({r["lfsSha256"] for r in out})==len({r["sha256"] for r in out})
    assert not history["hashes"]&{r["sha256"] for r in out}
    pin(root/"sources.json",out)
    pin(root/"lock.json",dict(selectionSeed=SEED,pinnedDataset=REV,priorPilotFreesoundIds=historical_pilot,
        eligibleBeforeCreatorAndOriginalExclusion=len(inventory),retained=len(out),outcomes=Counter(r['status'] for r in out),
        rawLabelsFileSha256=digest(labels.read_bytes()),
        selectionSha256LF=digest((root/"selection.json").read_text("utf8").encode()),
        sourcesSha256LF=digest((root/"sources.json").read_text("utf8").encode()),
        policySha256LF=digest((root/"policy.md").read_text("utf8").encode()),
        audioListSha256=digest("\n".join(r["sha256"] for r in out).encode())))
    print("Locked",len(out),"whole recordings,",Counter(r["status"] for r in out),flush=True)


if __name__=="__main__":
    main()
