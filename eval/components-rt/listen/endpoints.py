"""Measure post-freeze exact-reference endpoints on the preserved 0.8.2.4 native captures."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


HERE = Path(__file__).resolve().parent
CAPTURES = HERE.parents[2] / "work" / "components-rt-listen" / "capture"
ZIP_SHA = "0769c1083387800b366a1485144a44a266dc850db23c1e5f86017bf2a9c893ac"
PLAN_SHA = "c6b4816bf28a2be6e43fd23a6147a3ce2292cc09ff3fc3f739f56c439bbeacf4"
RATE = 48000
WINDOW = 480
DRY_FLOOR = 10 ** (-55 / 20)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def first_endpoint(dry, wet, start, end):
    """End of the second consecutive full 10 ms window satisfying both tests."""
    consecutive = 0
    for i in range(start, end - WINDOW + 1, WINDOW):
        a = dry[i:i+WINDOW].astype(float)
        b = wet[i:i+WINDOW].astype(float)
        dry_rms = np.sqrt(np.mean(a*a))
        wet_rms = np.sqrt(np.mean(b*b))
        if dry_rms >= DRY_FLOOR and wet_rms <= .20*dry_rms:
            consecutive += 1
            if consecutive == 2:
                return (i+WINDOW-start)*1000/RATE
        else:
            consecutive = 0
    return None


def summarize(capture_dir):
    plan = json.loads((HERE/"inputs.json").read_bytes())
    assert digest(HERE/"inputs.json") == PLAN_SHA and plan["rate"] == RATE
    scenes = {r["name"]: r for r in plan["cases"]}
    rows = []
    for profile in ("gun", "gun-metal"):
        selected, names, mode = plan["profiles"][profile]
        receipt = json.loads((HERE/(profile+"-captures.json")).read_bytes())
        assert receipt["sha256"] == ZIP_SHA and receipt["offlineDuringCapture"]
        assert receipt["inputManifestSha256"] == digest(HERE/(profile+"-inputs.json"))
        assert receipt["profileSetup"]["supported"]
        registered = receipt["profileSetup"]["references"]
        assert {s["name"] for s in registered} == set(selected)
        assert all(s["level"] == 0 and s["enabled"] and s["storedPcm16Sha256"] == s["expectedStoredPcm16Sha256"]
                   for s in registered)
        assert {r["scene"] for r in receipt["captures"]} == set(names) and len(receipt["captures"]) == len(names)
        for item in receipt["captures"]:
            name = item["scene"]
            take = item["takes"][-1]
            path = capture_dir / profile / take["file"]
            assert item["mode"] == mode and digest(path) == take["sha256"]
            registration = take["registration"]
            assert registration["correlation"] >= .98
            with np.load(path, allow_pickle=False) as pair:
                dry, wet = pair["dry"], pair["wet"]
            assert dry.ndim == 1 and dry.shape == wet.shape and len(dry) == 4*RATE
            assert np.isfinite(dry).all() and np.isfinite(wet).all()
            clock = np.arange(len(dry))
            source_position = clock - np.interp(clock, registration["centers"], registration["offsets"])
            assert np.all(np.diff(source_position) > 0)
            scene = scenes[name]
            eligible = len(scene["roles"]) == 1 and scene["roles"][0] in selected
            inside = np.zeros(len(dry), dtype=bool)
            endpoints = []
            for e in scene["events"]:
                if e["role"] not in selected:
                    continue
                start, end = np.searchsorted(source_position, [round(e[t]*RATE) for t in ("start", "end")])
                inside[start:end] = True
                if eligible:
                    endpoints.append(dict(role=e["role"], repeat=e["repeat"],
                        endpointMs=first_endpoint(dry, wet, start, end)))
            row = dict(profile=profile, scene=name, takeSha256=take["sha256"],
                outsideSelectedFrames=int(np.sum(~inside)),
                changedOutsideFrames=int(np.count_nonzero(wet[~inside] != dry[~inside])),
                maxAbsChangeOutside=float(np.max(abs(wet[~inside]-dry[~inside]))))
            if eligible:
                times = [x["endpointMs"] if x["endpointMs"] is not None else np.inf for x in endpoints]
                median = np.median(times)
                row.update(isolatedEvents=endpoints, reachedWithin150ms=int(np.count_nonzero(np.asarray(times) <= 150)),
                    medianMsIncludingMisses=float(median) if np.isfinite(median) else None)
            rows.append(row)
    return dict(zipSha256=ZIP_SHA, inputSha256=PLAN_SHA, sampleRate=RATE, windowSamples=WINDOW,
        minDryDbfs=-55, maxWetDryAmplitudeRatio=.20, consecutiveWindows=2, rows=rows,
        scope="Post-freeze diagnostic on stored native dry/wet pairs. Three repeats of one recorded gunshot and one metal example. "
              "Endpoint timing applies only to isolated registered targets. Outside-interval differences are counted over the annotated "
              "selected intervals' complement in the four-second capture. Each absent profile reuses the same four seconds.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path, default=CAPTURES)
    args = parser.parse_args()
    output = HERE/"endpoints.json"
    output.write_text(json.dumps(summarize(args.captures), indent=2, allow_nan=False)+"\n", encoding="utf-8", newline="\n")
    print(output)
