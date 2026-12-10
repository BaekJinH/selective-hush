"""Blind auxiliary listener feasibility. Never load Hush, release fixtures or scene scores."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import wave

import numpy as np
import onnxruntime as ort

ROOT = Path("work/r5-listener-pilot")
MODEL = Path("work/r5-sed")
OUT = Path("eval/r5")
MODEL_SHA = "109c26bab55dc45779250b0e2a02610d3c9cf6aad2e0a3791faad5eaa27b11f3"
LABEL_SHA = "c52b619fa6181103e20f2751af1d5c63861a1433f8e303a5ff4b04bf2df30f85"
MAPPING = {
    "scream": ["Screaming", "Yell"],
    "gunshot": ["Gunshot, gunfire", "Machine gun", "Cap gun", "Fusillade", "Artillery fire"],
    "explosion": ["Explosion", "Boom"],
    "chewing": ["Chewing, mastication", "Biting"],
    "dog_bark": ["Bark", "Bow-wow"],
    "siren": ["Siren", "Ambulance (siren)", "Police car (siren)", "Civil defense siren", "Fire engine, fire truck (siren)"],
    "baby_cry": ["Baby cry, infant cry"], "glass_break": ["Glass shatter"],
}


def read(f):
    return json.loads(f.read_text(encoding="utf8"))


def write_new(f, data):
    f.parent.mkdir(exist_ok=True, parents=True)
    with f.open("x", encoding="utf8", newline="\n") as w:
        json.dump(data, w, indent=2)
        w.write("\n")


def listen():
    model = MODEL / "efficientsed_fmn10_tf256.onnx"
    names = MODEL / "labels.json"
    assert sha256(model.read_bytes()).hexdigest() == MODEL_SHA and sha256(names.read_bytes()).hexdigest() == LABEL_SHA
    names = read(names)
    indices = {key: [names.index(v) for v in values if v in names] for key, values in MAPPING.items()}
    assert all(indices.values())
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(model), options, providers=["CPUExecutionProvider"])
    results = []
    for name in read(ROOT / "queue.json"):
        assert Path(name).name == name
        file = ROOT / "audio" / name
        with wave.open(str(file), "rb") as w:
            assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (16000, 1, 2)
            samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype("float32") / 32768
        assert 0 < len(samples) <= 160000
        buf = np.zeros((1,160000), dtype="float32")
        buf[0, :len(samples)] = samples
        scores = session.run(["scores"], {"waveform": buf})[0][0, :int(np.ceil(len(samples)/640))]
        events = []
        for key, columns in indices.items():
            active = scores[:, columns].max(axis=1) >= 0.5
            change = np.diff(np.r_[False, active, False].astype(int))
            for start, end in zip(np.flatnonzero(change == 1), np.flatnonzero(change == -1)):
                events.append([key, round(start*0.04,2), min(round(end*0.04,2), len(samples)/16000)])
        results.append(dict(file=name, sha256=sha256(file.read_bytes()).hexdigest(), events=events))
    write_new(ROOT / "sed-responses.json", results)
    print("Frozen blind predictions", len(results))


def grade():
    response = ROOT / "sed-responses.json"
    answers = read(response)
    key = {r["file"]: r for r in read(ROOT / "truth-restricted.json")}
    assert set(key) == {r["file"] for r in answers}
    hits = dict.fromkeys(MAPPING, 0)
    clear = 0
    for r in answers:
        t = key[r["file"]]
        assert r["sha256"] == t["sha256"]
        if not t["events"]:
            clear += not r["events"]
        for expected, start, end in t["events"]:
            hits[expected] += any(actual == expected and b > start and a < end for actual, a, b in r["events"])
    result = dict(model="EfficientSED fmn10+tf256, ONNX CPU", modelSha256=MODEL_SHA, labelsSha256=LABEL_SHA,
                  revision="9f91b4e82dfef2e9908a433e8c2cefb77d95c363", threshold=0.5, mapping=MAPPING,
                  positivesHitOf3=hits, negativesClearOf8=clear, passedPilot=min(hits.values()) >= 2 and clear >= 7,
                  predictionsSha256=sha256(response.read_bytes()).hexdigest())
    write_new(OUT / "sed-listener-pilot.json", result)
    print(result)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["listen", "grade"])
    {"listen": listen, "grade": grade}[p.parse_args().stage]()
