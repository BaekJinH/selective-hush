"""Score the actual rendered waveforms against both known stems, at their original gain."""
import argparse
import json
from pathlib import Path
from statistics import median

import numpy as np

WORK = Path("work/selective-validation")
NAMES = {"r5":.15, "mute":0, "reduce":.15, "original":1, "boost":2}


def db(ratio):
    return float(20*np.log10(max(1e-12, abs(ratio))))


def projection(wet, shot, bed, mask):
    # Simultaneous least squares on the same samples. A nonlinear estimate can
    # also create residual distortion, so both fitted levels and error are reported.
    refs = np.column_stack([shot[mask], bed[mask]])
    coeff, *_ = np.linalg.lstsq(refs, wet[mask], rcond=None)
    residual = wet[mask] - refs @ coeff
    return dict(shotDb=db(coeff[0]), bedDb=db(coeff[1]),
                residualVsBedDb=db(np.linalg.norm(residual)/np.linalg.norm(bed[mask])))


def main(output):
    manifest = json.loads((WORK/"manifest.json").read_bytes())
    trace = json.loads((WORK/"trace.json").read_bytes())
    cases = []
    for case, events in zip(manifest, trace, strict=True):
        name = Path(case["file"]).stem
        assert name == events["id"]
        stems = np.load(WORK/(name+".npz"))
        shot, bed = stems["shot"], stems["bed"]
        t = np.arange(len(shot))/16
        mask = (t>=case["onsetMs"]) & (t<case["offsetMs"])
        modes = {}
        for key, gain in NAMES.items():
            wet = np.fromfile(WORK/"render"/(name+"-"+key+".f32"), dtype="<f4")
            assert len(wet) == len(shot)
            dry = np.fromfile(WORK/"render"/(name+"-original.f32"), dtype="<f4")
            m = {"peak":float(np.max(abs(wet))), "changedSamples":int(np.sum(abs(wet-dry)>1e-6))}
            if not np.any(shot):
                n = len(dry)//160*160
                rms = lambda x: np.sqrt(np.mean(x[:n].reshape(-1,160)**2,axis=1))
                d,w = rms(dry),rms(wet)
                audible = d>=10**(-60/20)
                relative = np.abs(20*np.log10(np.maximum(w,1e-10)/np.maximum(d,1e-10)))
                m.update(active10ms=int(np.sum(audible)), movedOver3Db=int(np.sum(audible & (relative>3))),
                         errorVsDryDb=db(np.linalg.norm(wet-dry)/np.linalg.norm(dry)))
            if np.any(shot):
                m.update(projection(wet,shot,bed,mask))
                ideal = bed+gain*shot
                m["errorVsUnprocessedDb"] = (db(np.linalg.norm((wet-ideal)[mask]) /
                    np.linalg.norm((dry-ideal)[mask])) if gain != 1 else None)
            modes[key]=m
        cases.append(dict(**events,group=case["group"],modes=modes))
    paired = [r for r in cases if r["group"]=="paired"]
    summary = {}
    for name in NAMES:
        xs = [r["modes"][name] for r in paired]
        summary[name] = dict(clips=len(xs), medianShotDb=median(x["shotDb"] for x in xs),
            medianBedDb=median(x["bedDb"] for x in xs), medianAbsBedDb=median(abs(x["bedDb"]) for x in xs),
            bedWithin1Db=sum(abs(x["bedDb"])<=1 for x in xs),
            shotAtLeast6DbQuieter=sum(x["shotDb"]<=-6 for x in xs),
            shotAtLeast3DbLouder=sum(x["shotDb"]>=3 for x in xs),
            changedClips=sum(x["changedSamples"]>0 for x in xs),
            medianResidualVsBedDb=median(x["residualVsBedDb"] for x in xs))
        if name!="original":
            summary[name]["medianErrorVsUnprocessedDb"]=median(x["errorVsUnprocessedDb"] for x in xs)
    clean = [r for r in cases if r["group"]=="clean conversation"]
    clean_dry = [r["modes"]["reduce"] for r in clean]
    clean_summary=dict(clips=len(clean),seconds=sum(r["samples"]/r["rate"] for r in clean),
        activeFrames=sum(r["active10ms"] for r in clean_dry),changedFramesOver3Db=sum(r["movedOver3Db"] for r in clean_dry),
        medianErrorVsDryDb=median(r["errorVsDryDb"] for r in clean_dry))
    output.mkdir(parents=True, exist_ok=True)
    report=dict(method="16 previously assigned r5 development pairs. Native YAMNet on the r5 comparison. Continuous portable worklet DSP on the selective preview, from sample zero. Fixed delay removed for alignment. Joint least squares on active source-label intervals. Negative errorVsUnprocessedDb is closer to the ideal than the unprocessed mix.", summary=summary, cases=cases)
    report["cleanConversationAt15Percent"] = clean_summary
    (output/"stem-metrics.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf8")
    print(json.dumps(summary,indent=2));print("Clean speech:",clean_summary)
    print("Rapid fire:",next(r for r in cases if r["id"]=="rapid-fire")["modes"]["reduce"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("eval/selective-layered"))
    main(parser.parse_args().output_dir)
