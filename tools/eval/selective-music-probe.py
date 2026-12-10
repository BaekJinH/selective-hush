"""Prepare and score three procedurally generated rhythmic music beds and disjoint gunshots."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "work/selective-music-probe"
EVAL = ROOT / "eval/selective"
RATE = 16000
DURATION = 8
GAINS = {"mute": 0, "reduce": .15, "original": 1, "boost": 2}
SCHEDULE = {"rapid": [1.20 + i * .11 for i in range(9)], "single": [4.13, 5.07, 6.21]}


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pick_sources():
    def veto(manifest):
        return {v for r in manifest for k in ["source", "sha256", "positiveSha256"] if (v := r.get(k))}
    previous = veto(read(EVAL / "gunshot-training.json")["sources"])
    previous |= veto(read(ROOT / "fixtures/r5-supplement-mix/sources.json"))
    chosen = [s for s in read(ROOT / "fixtures/r5-dev/positives/sources.json")
              if s["group"] == "gunshot" and not ({s["sha256"], s["source"]} & previous)]
    assert len(chosen) == 1
    work = chosen[0]
    rows = [dict(id="field", source=work["source"], title=work["title"], author=work["author"],
                 license=work["license"], sha256=work["sha256"],
                 file=ROOT / "fixtures/r5-dev/positives" / work["file"])]
    lib = read(ROOT / "eval/r5/asset-library.json")
    families = set()
    for s in sorted(lib["files"], key=lambda r: r["sha256"]):
        family = Path(s["path"]).parent.name
        if s["label"] == "gunshot" and family not in families and not ({s["source"], s["sha256"]} & previous):
            families.add(family)
            rows.append(dict(id=family, source=s["source"], title=s["path"], author=lib["credit"],
                             license=lib["license"], terms=lib["terms"], sha256=s["sha256"],
                             file=ROOT / "work/r5-asset" / s["path"]))
            if len(rows) == 3:
                break
    assert len(rows) == 3
    return rows


def music(index):
    beat = 60. / [92, 115, 136][index]
    root = [146.83, 174.61, 196.00][index]
    rng = np.random.default_rng(41742 + index)
    out = np.zeros(RATE * DURATION)
    high = butter(2, .43, btype="highpass", output="sos")
    for eighth in range(int(DURATION / (beat / 2)) + 1):
        start = round(eighth * beat * RATE / 2)
        if start >= len(out):
            break
        n = min(round(.70 * RATE), len(out) - start)
        t = np.arange(n) / RATE
        note = [0, 7, 3, 10, 0, 5, 7, 3][(eighth + index) % 8]
        f = root * 2 ** (note / 12)
        keys = np.sin(2*np.pi*f*t) + .24*np.sin(4*np.pi*f*t)
        piece = .34 * keys * np.minimum(1, t/.008) * np.exp(-9*t)
        piece += .08 * sosfilt(high, rng.standard_normal(n)) * np.exp(-66*t)
        if eighth % 2 == 0:
            piece += .24 * np.sin(np.pi * root*t) * np.minimum(1, t/.014) * np.exp(-6*t)
        if eighth % 4 == 0:
            piece += .55 * np.sin(2*np.pi*(42*t + 1.25*(1-np.exp(-42*t)))) * np.exp(-22*t)
        if eighth % 4 == 2:
            piece += .23 * rng.standard_normal(n) * np.exp(-35*t)
        out[start:start+n] += piece
    out *= .3 / np.max(abs(out))
    return out


def excerpt(source):
    path = source["file"]
    assert digest(path) == source["sha256"]
    if path.suffix == ".wav":
        rate, values = wavfile.read(path)
        assert rate == RATE and values.dtype == np.int16 and values.ndim == 1
        y = values.astype(float) / 32768
    else:
        pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-nostdin", "-i", str(path),
                                       "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"])
        y = np.frombuffer(pcm, "<f4").astype(float)
    n = min(round(.256*RATE), len(y))
    begin = int(np.clip(np.argmax(abs(y)) - round(.010*RATE), 0, len(y)-n))
    hit = y[begin:begin+n].copy()
    edge = min(32, n//2)
    hit[:edge] *= np.linspace(0, 1, edge)
    hit[-edge:] *= np.linspace(1, 0, edge)
    return hit, begin


def regions(n, length):
    result = {}
    for group, times in SCHEDULE.items():
        mask = np.zeros(n, bool)
        for t in times:
            mask[round(t*RATE):round(t*RATE)+length] = True
        result[group] = mask
    result["all"] = result["single"] | result["rapid"]
    return result


def prepare():
    WORK.mkdir(exist_ok=True, parents=True)
    rows = []
    for i, src in enumerate(pick_sources()):
        shot, begin = excerpt(src)
        bed = music(i)
        fg = np.zeros_like(bed)
        for times in SCHEDULE.values():
            for t in times:
                start = round(t*RATE)
                fg[start:start+len(shot)] += shot
        active = regions(len(bed), len(shot))["all"]
        fg *= (10**(6/20) * np.linalg.norm(bed[active]) / np.linalg.norm(fg[active]))
        scale = min(1., .85 / np.max(abs(bed+fg)))
        fg, bed = fg*scale, bed*scale
        np.savez(WORK / (src["id"]+".npz"), fg=fg, bed=bed)
        record = {k:v for k,v in src.items() if k != "file"}
        for clean in (False, True):
            case = src["id"] + ("-clean" if clean else "")
            path = WORK / (case+".f32")
            np.asarray(bed if clean else fg + bed, dtype="<f4").tofile(path)
            rows.append(dict(case=case, clean=clean, bed=src["id"], shotSamples=len(shot),
                             sourceStartSample=begin, source=record, sha256=digest(path)))
    write(WORK/"cases.json", rows)
    print("Prepared", len(rows), "cases, PCM and reference stems only")


def db(x):
    return float(20*np.log10(max(1e-12, abs(x))))


def score():
    rows = read(WORK/"cases.json")
    trace = read(WORK/"render.json")
    assert digest(WORK/"cases.json") == trace["casesSha256"]
    results = []
    for case in rows:
        name = case["case"]
        refs = np.load(WORK / (case["bed"]+".npz"))
        fg, bed = refs["fg"], refs["bed"]
        dry = np.fromfile(WORK / (name+".f32"), "<f4").astype(float)
        assert len(dry) == len(bed) == RATE*DURATION
        actions = {}
        for name_mode, gain in GAINS.items():
            wet = np.fromfile(WORK/(name+"-"+name_mode+".f32"), "<f4").astype(float)
            assert len(wet) == len(dry) and np.all(np.isfinite(wet))
            if name_mode == "original":
                assert np.array_equal(wet, dry)
            if case["clean"]:
                err = wet-bed
                block = lambda x: np.sqrt(np.mean(x.reshape(-1, 160)**2, axis=1))
                d, w = block(dry), block(wet)
                use = d > .001
                deltas = 20*np.log10(np.maximum(w[use], 1e-12)/d[use])
                actions[name_mode] = dict(musicDb=db(np.dot(wet,bed)/np.dot(bed,bed)),
                    errorRelativeToMusicDb=db(np.linalg.norm(err)/np.linalg.norm(bed)),
                    active10ms=int(sum(use)), framesOver3dB=int(sum(abs(deltas)>3)))
                continue
            parts = {}
            for group, active in regions(len(dry), case["shotSamples"]).items():
                m = np.column_stack((fg[active], bed[active]))
                c, _, rank, _ = np.linalg.lstsq(m, wet[active], rcond=None)
                assert rank == 2
                ideal = gain*fg[active]+bed[active]
                parts[group] = dict(gunshotDb=db(c[0]), musicDb=db(c[1]),
                    residualRelativeToMusicDb=db(np.linalg.norm(wet[active]-m@c)/np.linalg.norm(bed[active])),
                    errorRelativeToUnprocessedDb=None if gain == 1 else db(
                        np.linalg.norm(wet[active]-ideal)/np.linalg.norm(dry[active]-ideal)))
            actions[name_mode] = parts
        results.append(dict(**case, modes=actions))
    summary = {}
    for mode in GAINS:
        paired = [r["modes"][mode]["all"] for r in results if not r["clean"]]
        clean = [r["modes"][mode] for r in results if r["clean"]]
        summary[mode] = {
            "medianGunshotDb": float(np.median([v["gunshotDb"] for v in paired])),
            "medianMusicDb": float(np.median([v["musicDb"] for v in paired])),
            "musicWithin1dB": sum(abs(v["musicDb"]) <= 1 for v in paired),
            "musicOnlyActive10ms": sum(v["active10ms"] for v in clean),
            "musicOnlyOver3dB": sum(v["framesOver3dB"] for v in clean),
        }
    write(EVAL/"music-probe.json", dict(render=trace, sampleRate=RATE, caseSeconds=DURATION,
          placementSeconds=SCHEDULE, mixedActiveTargetToMusicDb=6, results=results, summary=summary))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "score"])
    {"prepare":prepare, "score":score}[parser.parse_args().action]()
