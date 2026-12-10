"""Screen two extra causal guard families on dev, without changing the production engine."""
import itertools
import json
from pathlib import Path
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

TRANSIENT = ["scream", "gunshot", "explosion", "glass_break"]
# Family veto adds six dB when the previous top label was Speech/Music.
ACOUSTIC = dict(bandFloor=[-28,-24,-20,-16], contrast=[6,9,12,15,18], crest=[0,4,6,8],
                minHighShare=[0,.3,.6], peakFloor=[-18,-12,-8], familyVeto=[False,True])
ASSISTED = dict(broadbandFloor=[-36,-30,-24,-18], contrast=[3,6,9,12], crest=[0,3,6],
                scoreFraction=[.0625,.125,.25,.5], maxAgeMs=[80,160], familyVeto=[False,True])


def causal_max(values, width, gap=0):
    padded=np.pad(values,(width-1+gap,0),mode="edge")
    return sliding_window_view(padded,width)[:len(values)].max(1)


class Row:
    def __init__(self, r, med, baseline):
        self.kind,self.sound,self.on,self.off=r["kind"],r["id"],r["on"],r["off"]
        self.negative=self.sound=="negative"
        self.baseline=baseline.get((r["file"],self.kind),np.inf)
        feature=np.array([f[:7] for f in r["features"]])
        self.ends,self.db,_,self.high,self.band,self.bandRise,self.crest=feature.T
        self.talkMusic=np.array([f[7]!="other" for f in r["features"]])
        self.rise=self.db-causal_max(np.maximum(self.db,-60),10,3)
        self.peak=self.db+self.crest
        ids=TRANSIENT if self.negative else [self.sound]
        ds=r["det"]
        self.windows=np.array([d[0] for d in ds])
        self.delivered=np.array([d[1] for d in ds])
        self.indices=(np.searchsorted(self.ends,self.windows,side="right")-1).clip(0)
        self.score=np.array([max(d[2][c]/med[c] for c in ids) for d in ds])
        self.commands=np.array([c[0] for c in r["cmd"] if c[1]<1])

    def extra(self, kind, p):
        if kind=="assisted":
            floor,contrast,crest,fraction,age,veto=p
            physical=(self.db>=floor)&(np.maximum(self.rise,self.bandRise)>=contrast+6*veto*self.talkMusic)&(self.crest>=crest)
            eligible=causal_max(physical.astype("uint8"),age//10)[self.indices].astype(bool)
            return self.delivered[(self.score>=fraction)&eligible]
        if not self.negative and self.sound not in ("gunshot","explosion"):
            return np.empty(0)
        floor,contrast,crest,hf,peak,veto=p
        physical=(self.band>=floor)&(self.bandRise>=contrast+6*veto*self.talkMusic)&(self.crest>=crest)&(self.high>=hf)&(self.peak>=peak)
        return self.ends[physical]

    def evaluate(self, when):
        if self.negative:
            if not len(when):return 0
            standalone=when
            if len(self.commands):
                standalone=when[np.min(abs(self.commands[:,None]-when[None,:]),axis=0)>80]
            return int(1+np.sum(np.diff(standalone)>1100)) if len(standalone) else 0
        audible=when[(when>=self.on)&(when+20<=self.off)]
        return min(self.baseline,audible[0]+20-self.on) if len(audible) else self.baseline


def screen(kind, grid, rows):
    accepted=[]
    for p in itertools.product(*grid.values()):
        added=0
        leaks={"dev":[],"mix":[]}
        for r in rows:
            result=r.evaluate(r.extra(kind,p))
            if r.negative:
                added+=result
                if added>1:break
            else:leaks[r.kind].append(result)
        else:
            stats={k:dict(within150=int(np.sum(np.array(v)<=150)),medianMs=float(np.median(v))) for k,v in leaks.items()}
            accepted.append(dict(parameters=dict(zip(grid,p)),addedNegativeIncidents=added,**stats))
    report={"grid":grid,"candidateCount":int(np.prod([len(v) for v in grid.values()])),"bestByIncidentBudget":{}}
    for budget in (0,1):
        eligible=[r for r in accepted if r["addedNegativeIncidents"]<=budget]
        best=min(eligible,key=lambda r:(r["mix"]["medianMs"],-r["dev"]["within150"],-r["mix"]["within150"]))
        report["bestByIncidentBudget"][budget]={"eligible":len(eligible),"fastestMixedMedian":best,
            "maxMixedWithin150":max(r["mix"]["within150"] for r in eligible)}
    return report


if __name__=="__main__":
    dev=json.loads(Path("eval/r3/dev-results.json").read_text("utf8"))
    base={(r["file"],k):r["leakMs"] if r["leakMs"] is not None else np.inf
          for k,records in [("dev",dev["files"]),("mix",dev["mixedFiles"])] for r in records}
    rows=[Row(r,dev["config"]["med"],base) for r in json.loads(Path("work/r3-sweep-input.json").read_text("utf8"))]
    rows.sort(key=lambda r:not r.negative)
    report={"method":"Development-only optimistic screen for adding a second guard to the incumbent. Candidate commands take 20 ms to reach 0.20. Merge extra negative opportunities within 1100 ms, ignoring opportunities within 80 ms of existing down commands. This is a screening proxy; full production A3 is reported separately. No extra branch shipped.",
            "acoustic":screen("acoustic",ACOUSTIC,rows),"assisted":screen("assisted",ASSISTED,rows)}
    Path("eval/r3/dev-alternatives.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf8")
