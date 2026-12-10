"""Score the aligned dry/actual Chrome output and produce level-matched listening files."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from layered_stems import EVIDENCE, RATE, STEMS, WORK, digest, json_write, rms
from layered_chrome import shift_reference

FRAME = 480
BEARS_AUDIO = 10**(-60/20)
BANDS = {
    "below2k": butter(4, 2000, fs=RATE, btype="low", output="sos"),
    "2to8k": butter(4, [2000, 8000], fs=RATE, btype="bandpass", output="sos"),
    "above8k": butter(4, 8000, fs=RATE, btype="high", output="sos"),
}


def db(x):
    return float(20*np.log10(max(1e-12, abs(x))))


def frame_rms(values):
    return np.sqrt(np.mean(values.reshape(-1, FRAME)**2, axis=1))


def dip_counts(dry, wet):
    before, after = frame_rms(dry), frame_rms(wet)
    valid = before > BEARS_AUDIO
    changes = 20*np.log10(np.maximum(1e-12,after[valid])/before[valid])
    return {"audibleFrames": int(sum(valid)), "over3Db": int(sum(abs(changes)>3)), "dropOver20Db": int(sum(changes < -20))}


def compare_coefficients(dry, wet, tracks, active):
    candidates = {tag: y for tag, y in tracks.items() if rms(y[active]) > 1.e-5}
    names = list(candidates)
    result = {tag: None for tag in tracks}
    if not names:
        return result
    x = np.column_stack([y[active] for y in candidates.values()])
    if np.linalg.cond(x / np.linalg.norm(x, axis=0)) > 100:
        return result
    raw = np.linalg.lstsq(x, dry[active], rcond=None)[0]
    measured = np.linalg.lstsq(x, wet[active], rcond=None)[0]
    for name, a, b in zip(names, raw, measured):
        if a > .02:
            result[name] = db(b/a)
    return result


def regions(tracks, scene):
    target = sum(tracks[k] for k in ("body", "debris", "blast"))
    active = np.repeat(frame_rms(target) > 10**(-60/20), FRAME)
    attacks = np.zeros(target.size, dtype=bool)
    for onset in scene["onsets"]:
        start = round(onset*RATE)
        attacks[start:start+round(.035*RATE)] = True
    return target, {"all": active, "attack": active & attacks, "tail": active & ~attacks}


def compound(scene, tracks, dry, wet, gain):
    target, masks = regions(tracks, scene)
    bed = tracks["speech"] + tracks["music"]
    active, tail = masks["all"], masks["tail"]
    gains = {}
    for name, selected in masks.items():
        gains[name] = compare_coefficients(dry, wet, tracks, selected)
        gains[name]["combinedTarget"] = compare_coefficients(dry, wet, {"t": target, "s": tracks["speech"],
                                                                        "m": tracks["music"]}, selected)["t"]

    # Jointly fit the dry tap to the five known reference stems. Keep all capture
    # residual in the ideal. Only the matched target changes in the oracle mix.
    x = np.column_stack([tracks[k] for k in STEMS])
    before = np.linalg.lstsq(x[active], dry[active], rcond=None)[0]
    after = np.linalg.lstsq(x[active], wet[active], rcond=None)[0]
    dry_target = x[:, :3] @ before[:3]
    dry_bed = x[:, 3:] @ before[3:]
    ideal = dry + (gain-1)*dry_target
    dry_reference = dry_bed + dry_target
    errors = {}
    filtered = {}
    for name, sos in BANDS.items():
        y0, y1, yi = (sosfilt(sos, track) for track in (dry, wet, ideal))
        expected = sosfilt(sos, dry_reference)[active]
        band_dry = y0[active]
        filtered[name] = (y0, y1, yi)
        baseline_err, output_err = y0-yi, y1-yi
        # Report against a fixed reference, even when the ideal is silence.
        errors[name] = {"dryReferenceCorrelation": float(np.dot(band_dry,expected)/(np.linalg.norm(band_dry)*np.linalg.norm(expected))),
                        "wetErrorDbfs": db(rms(output_err[active])), "dryErrorDbfs": db(rms(baseline_err[active])),
                        "changeVsDryErrorDb": db(rms(output_err[active])/rms(baseline_err[active])) if gain != 1 else None}
    tilt = {}
    for high in ("2to8k", "above8k"):
        levels = [db(rms(hi[tail])/rms(lo[tail])) for hi, lo in zip(filtered[high], filtered["below2k"])]
        tilt[high] = {"wetMinusDryDb": levels[1]-levels[0], "idealMinusDryDb": levels[2]-levels[0],
                      "wetMinusIdealDb": levels[1]-levels[2]}
    error = rms((wet-ideal)[active])
    residual = wet[active] - x[active] @ after
    fields = {"projectionDb": gains, "fitResidualVsBedDb": db(rms(residual)/rms(dry_bed[active])),
              "outsideTarget": dip_counts(dry[~np.repeat(np.any(active.reshape(-1,FRAME),axis=1), FRAME)],
                                          wet[~np.repeat(np.any(active.reshape(-1,FRAME),axis=1), FRAME)]),
              "wetErrorVsIdealDbfs": db(error),
              "idealErrorChangeVsDryDb": db(error/rms((dry-ideal)[active])) if gain != 1 else None,
              "bandError": errors, "tailMixTilt": tilt}
    return fields, ideal


def comparison(path, a, b):
    # The exact same PCM16 playback gain is shared across modes, scenes and versions.
    end = round(4.50*RATE)
    joined = .8*np.concatenate([a[:end], np.zeros(RATE//2), b[:end]])
    assert np.max(abs(joined)) < 1
    wavfile.write(path, RATE, np.rint(joined*32767).astype("<i2"))


def finalize_pair():
    baseline, candidate = [json.loads((EVIDENCE / run / "chrome.json").read_bytes()) for run in ("v2", "v3")]
    assert baseline["caseManifestSha256"] == candidate["caseManifestSha256"]
    assert baseline["browser"]["product"] == candidate["browser"]["product"]
    def indexed(data):
        return {(r["scene"],r["mode"]):r for r in data["rows"]}
    earlier, later = indexed(baseline), indexed(candidate)
    assert set(earlier) == set(later) and len(earlier) == 28
    verdicts = []
    for name in ("smg", "pistol"):
        old = earlier[name,"reduce"]["projectionDb"]["all"]
        new = later[name,"reduce"]["projectionDb"]["all"]
        boost = later[name,"boost"]["projectionDb"]["all"]
        verdicts.append({"scene":name, "extraGunReductionDb":old["combinedTarget"]-new["combinedTarget"],
                         "gunAtLeast6DbQuieter":new["combinedTarget"]<=-6, "gunAtLeast3DbLouder":boost["combinedTarget"]>=3,
                         "speechAndMusicWithin1DbReduce":max(abs(new[k]) for k in ("speech","music"))<=1,
                         "speechAndMusicWithin1DbBoost":max(abs(boost[k]) for k in ("speech","music"))<=1})
    files = {}
    for path in sorted(EVIDENCE.rglob("*.wav")):
        if path.name.startswith(("compare-smg-", "compare-pistol-", "ideal-smg-", "ideal-pistol-")):
            rate, data = wavfile.read(path)
            assert rate == RATE and data.ndim == 1 and len(data) == round(9.5*RATE)
            assert not np.any(data[round(4.5*RATE):5*RATE])
            files[path.relative_to(EVIDENCE).as_posix()] = {"seconds":9.5, "sha256":digest(path)}
    assert len(files) == 10
    json_write(EVIDENCE / "chrome-pair.json", {"earlierZip":baseline["archiveSha256"],"laterZip":candidate["archiveSha256"],
               "inputManifest":baseline["caseManifestSha256"],"browser":baseline["browser"]["product"],
               "registeredCases":verdicts,"listeningExcerpts":files})


def score(label):
    root = WORK / "capture" / label
    out = EVIDENCE / label
    out.mkdir(parents=True, exist_ok=True)
    receipt = json.loads((root / "receipt.json").read_bytes())
    inputs = EVIDENCE / "chrome-inputs.json"
    assert digest(inputs) == receipt["caseManifestSha256"]
    scene_by_name = {s["name"]: s for s in json.loads(inputs.read_bytes())["cases"]}
    rows = []
    assert len(receipt["captures"]) == len(scene_by_name)*4
    for capture in receipt["captures"]:
        scene = scene_by_name[capture["scene"]]
        gain, mode = capture["targetGain"], capture["mode"]
        accepted = capture["attempts"][-1]
        tap = root / accepted["tapFile"]
        assert accepted["referenceCorrelation"] >= .98 and digest(tap) == accepted["tapSha256"]
        samples = np.load(tap)
        dry, wet = (samples[tag].astype(float) for tag in ("dry", "wet"))
        assert np.all(np.isfinite(wet))
        if gain == 1:
            assert np.array_equal(dry, wet)
        row = {**capture, "peak": float(max(abs(wet))), "fractionAtFullScale": float(np.mean(abs(wet) >= 1)),
               "samples": len(dry), "group": scene["group"]}
        tracks = {k:shift_reference(y, accepted["referenceDelaySamples"])
                  for k,y in np.load(WORK / (scene["name"] + ".npz")).items()}
        if scene["group"] == "compound":
            fields, ideal = compound(scene, tracks, dry, wet, gain)
            row.update(fields)
            if mode != "original" and (label != "v2" or mode == "reduce"):
                comparison(out / f"compare-{scene['name']}-{mode}.wav", dry, wet)
            if mode == "reduce" and label == "v2":
                comparison(EVIDENCE / f"ideal-{scene['name']}-reduce.wav", dry, ideal)
        else:
            active = np.repeat(frame_rms(dry) > BEARS_AUDIO, FRAME)
            row.update(dip_counts(dry, wet))
            row["projectionDb"] = db(wet[active] @ dry[active] / (dry[active] @ dry[active]))
        rows.append(row)
    json_write(out / "chrome.json", {**{k:v for k,v in receipt.items() if k!="captures"}, "rows":rows})
    for row in rows:
        if row["group"] == "compound" and row["mode"] != "original":
            g = row["projectionDb"]["all"]
            print(row["mode"], row["scene"], {k:round(g[k], 2) for k in ("combinedTarget", *STEMS)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label")
    label = parser.parse_args().label
    score(label)
    if label == "v3" and (EVIDENCE / "v2/chrome.json").exists():
        finalize_pair()
