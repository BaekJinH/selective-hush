"""Compare the observed Chrome signal to a source-aligned, ideal user-requested mix."""
import argparse
import json

import numpy as np

from component_chrome import LEVELS
from component_score import power_ratio
from layered_p90 import shifted_reference
from layered_stems import ROOT, RATE, digest, json_write


def measure(revision):
    folder=ROOT / "eval" / ("components-"+revision)
    work=ROOT / "work" / ("components-"+revision+"-qa")
    scenes={s["name"]:s for s in json.loads((folder/"inputs.json").read_bytes())["cases"]}
    rows=[]
    for release in ("baseline","candidate"):
        receipts=json.loads((folder/f"{release}-captures.json").read_bytes())
        accepted={(r["scene"],r["mode"]):r.get("accepted",False) for r in
                  json.loads((folder/f"{release}-mask-audit.json").read_bytes())["rows"]}
        for take in receipts["captures"]:
            scene,mode=take["scene"],take["mode"]
            if mode not in ("reduce","mute","gun-only") or len(scenes[scene]["events"])<1:
                continue
            row=dict(build=release,scene=scene,mode=mode,sourceRegistrationAccepted=accepted.get((scene,mode),False))
            rows.append(row)
            if not row["sourceRegistrationAccepted"]:
                continue
            t=take["takes"][-1]
            path=work/"capture"/release/t["file"]
            assert digest(path)==t["sha256"]
            with np.load(path) as data:
                dry=data["dry"].astype(float); wet=data["wet"].astype(float)
            reg=t["registration"]; levels=LEVELS[mode]
            with np.load(work/(scene+".npz")) as inp:
                removed=np.zeros_like(dry)
                for k,level in levels.items():
                    if k in inp:
                        removed+=(1-level)*shifted_reference(inp[k],reg["centers"],reg["offsets"])
            ideal=dry-removed
            first=np.zeros(len(dry),dtype=bool);active=first.copy()
            events=sorted((e for e in scenes[scene]["events"] if e["class"] in levels),key=lambda x:x["start"])
            if not events:continue
            start=round(events[0]["start"]*RATE)
            first[start:start+round(.020*RATE)]=True
            for e in events:
                active[round(e["start"]*RATE):round(e["end"]*RATE)]=True
            for tag,segment in (("first20",first),("active",active)):
                row[tag+"IdealErrorVsUntreatedErrorDb"]=power_ratio((wet-ideal)[segment],removed[segment])
    json_write(folder/"ideal-output.json",dict(method=(
        "Use the same frozen native takes and stem-registration exclusion as the Chrome comparison. "
        "Ideal output is the actual dry capture minus (1 - selected level) times each aligned known target. "
        "Compare total output error to the error of leaving the recording untouched. Negative indicates "
        "closer to the desired output. Includes surviving target, time/phase errors and collateral changes."
    ),rows=rows))


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("revision",choices=("r2","r3"))
    measure(ap.parse_args().revision)
