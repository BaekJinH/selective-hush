"""Post-freeze, non-inference analysis of dip timing relative to original PCM."""
import json
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
EVIDENCE=ROOT/"eval/components-r3"
WORK=ROOT/"work/components-r3-clean"
LABELS=("boundary","quiet","ongoing","mixed")


def describe(original,starts):
    frames=original.reshape(-1,960,2)
    energy=np.empty(len(frames))
    for i in range(0,len(frames),1000):
        batch=frames[i:i+1000]
        energy[i:i+len(batch)]=np.mean(batch*batch,axis=(1,2),dtype=np.float64)
    active=energy>=10**-4.5
    quiet=energy<10**-5.5
    eligible=active & np.r_[active[1:],False]
    previous=np.pad(energy,(10,0),constant_values=np.nan)
    win=np.lib.stride_tricks.sliding_window_view(previous,10)[:-1]
    boundary=np.arange(len(energy))<10
    labels=np.full(len(energy),3)
    labels[(win>=10**-4.5).sum(1)>=8]=2
    labels[(win<10**-5.5).all(1)]=1
    labels[boundary]=0
    # Count original program restarts even if a dip starts some frames after
    # the new sound. A complete 200-ms silent run must end within the last 500ms.
    had_silence=np.zeros(len(energy),dtype=bool)
    complete=(np.convolve(quiet.astype(int),np.ones(10,dtype=int),"valid")==10).nonzero()[0]
    for a in complete:
        end=a+10
        # Require the whole 200ms silent run to lie within the prior 500ms.
        had_silence[end:min(len(energy),end+16)]=True
    if not np.all(eligible[starts]):raise ValueError("Stored event at impossible dry time")
    counts=np.bincount(labels[starts],minlength=4)
    places=np.bincount(labels[eligible],minlength=4)
    return {"events":dict(zip(LABELS,counts.tolist())),
            "eligible20msStarts":dict(zip(LABELS,places.tolist())),
            "afterCompleteSilenceInPrevious500ms":int(np.sum(had_silence[starts])),
            "eligibleAfterCompleteSilenceInPrevious500ms":int(np.sum(had_silence&eligible)),
            "withinFirst500ms":int(np.sum(starts<25)),"eligibleWithinFirst500ms":int(np.sum(eligible[:25]))}


def combine(rows):
    info={}
    for key in rows[0]:
        if isinstance(rows[0][key],dict):
            info[key]={k:sum(row[key][k] for row in rows) for k in LABELS}
        else:info[key]=sum(row[key] for row in rows)
    info["eligibleMinutesByHistory"]={k:n/3000 for k,n in info["eligible20msStarts"].items()}
    return info


def main():
    results=json.loads((EVIDENCE/"negative-results.json").read_bytes())
    source=json.loads((EVIDENCE/"negative-sources.json").read_bytes())
    ids={s["id"]:s for s in source["sources"]}
    by={}
    for row in results["builds"]["candidate"]["recordings"]:
        id=row["id"]
        if id not in ids:raise ValueError(id)
        raw=np.memmap(WORK/(id+".f32"),dtype="<f4",mode="r")
        starts=np.array([round(ev["startSec"]*50) for ev in row["events"]],dtype=int)
        by[id]=describe(raw,starts)
    result={"method":"Post-freeze, stored dip start timestamps and ORIGINAL dry PCM only. Immediately preceding 200ms is ten complete frames. Boundary = fewer than ten observed frames at the start of the recording; quiet = all ten <-55 dBFS; ongoing = at least 8/10 >=-45 dBFS; mixed = remainder. Eligible onset positions require current and next original frames active (>=-45 dBFS); times overlap and represent 20ms candidate positions, not independent events. Additional metric checks any complete 200ms quiet run in the preceding 500ms, and reports starts before 500ms of the file separately. No parameter has been changed.",
            "all":combine(list(by.values())),
            "byKind":{kind:combine([v for id,v in by.items() if ids[id]["kind"]==kind]) for kind in ("speech","music")},
            "bySource":by}
    (EVIDENCE/"negative-context.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")


if __name__=="__main__": main()
