"""Predeclare offline Chrome playback scenes using existing development audio."""
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly

from layered_stems import RATE, ROOT, digest, json_write, music, put, taper, foremost_peak_excerpt

WORK = ROOT / "work/fast-qa"
EVIDENCE = ROOT / "eval/fast-preview"
INPUTS = EVIDENCE / "inputs.json"


def peak_scale(samples, peak):
    return samples * (peak / np.max(abs(samples)))


def prepare():
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    sources, cases = {}, []
    def entries(folder, name="sources.json"):
        return json.loads((ROOT / folder / name).read_bytes())
    def fetch(folder, row):
        path = ROOT / folder / row["file"]
        assert digest(path) == row["sha256"], path
        source = path.relative_to(ROOT).as_posix()
        sources[source] = {k: row[k] for k in ("title", "license", "author", "source", "sha256")}
        if "databaseLicense" in row:
            sources[source]["databaseLicense"] = row["databaseLicense"]
        rate, data = wavfile.read(path)
        assert rate == 16000 and data.dtype == np.int16 and data.ndim == 1
        return source, resample_poly(data.astype(float) / 32768, 3, 1)
    def save(name, stems, uses, start, end, modes):
        track = sum(stems.values())
        assert np.max(abs(track)) < 1
        path = WORK / (name + ".wav")
        wavfile.write(path, RATE, np.rint(32767 * track).astype("<i2"))
        np.savez(WORK / (name + ".npz"), **stems)
        cases.append({"name": name, "sources": uses, "inputSha256": digest(path),
                      "durationSec": len(track)/RATE, "eventSec": [start,end], "modes": modes})
    dev = "fixtures/r5-dev/positives"
    pool = entries(dev)
    first = {r["label"]: r for r in reversed(pool)}
    gun_id, gun = fetch(dev, first["gunshot"])
    rubble_id, rubble = fetch(dev, next(r for r in pool if "132929" in r["file"]))
    cannon_id, cannon = fetch("fixtures/r4-dev", next(r for r in entries("fixtures/r4-dev") if "351963" in r["file"]))
    voice_id, voice = fetch("fixtures/r5-supplement", next(r for r in entries("fixtures/r5-supplement","all-sources.json") if r["id"] == "62333"))
    n = 6 * RATE
    talk = taper(voice[RATE:RATE+n].copy(), 10)
    score = music(0, n)
    effects = np.zeros(n)
    for sec in (1.4,1.55,1.72,1.89,2.05,3.2,3.38,3.56):
        put(effects, peak_scale(foremost_peak_excerpt(gun,.4),.88), sec)
    for sec in (1.56,3.39):
        put(effects, peak_scale(foremost_peak_excerpt(rubble,.85),.64), sec)
    stems = {"target": effects, "speech": peak_scale(talk,.12), "music": peak_scale(score,.08)}
    factor = .91/np.max(abs(sum(stems.values())))
    save("compound", {k:v*factor for k,v in stems.items()}, [gun_id,rubble_id,voice_id,"generated music"],1.4,4.25,["default","mute","bypass"])
    cannon_excerpt = foremost_peak_excerpt(cannon,1.1,.08)
    for name,peak,modes in [("cannon",.85,["default"]),("quiet-cannon",.12,["classifier"])]:
        fx = np.zeros(n)
        for sec in (1.0,2.3,3.55):
            put(fx, peak_scale(cannon_excerpt,peak),sec)
        save(name, {"target":fx}, [cannon_id],1.,4.65,modes)
    save("loud-speech",{"speech":peak_scale(talk,.86)},[voice_id],0,6,["default","no-rules","speech"])
    save("loud-music",{"music":peak_scale(score,.86)},["generated music"],0,6,["default"])
    for label,r in sorted(first.items()):
        src, recorded = fetch(dev,r)
        start = round(r["onsetMs"]*RATE/1000)
        stop = min(round(r["offsetMs"]*RATE/1000),start+2*RATE)
        excerpt = peak_scale(taper(recorded[start:stop].copy(),3),.12)
        track = np.zeros(RATE + len(excerpt) + RATE)
        put(track,excerpt,1.)
        save("quiet-"+label,{"target":track},[src],1,1+len(excerpt)/RATE,["classifier"])
    json_write(INPUTS, {"sampleRate": RATE, "cases":cases,"sources":sources,
        "generatedMusic":"Deterministic original score from layered_stems.music(0).",
        "set":"Development diagnostics. Previously used development source recordings, newly constructed mixes and gain levels. No r2-r5 holdout audio. Never use these measurements for tuning in this pass."})
    print(digest(INPUTS),len(cases),"registered development WAVs")


if __name__ == "__main__":
    prepare()
