"""Build a portable, offline listening comparison from native captures and credited stems."""

import base64
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import numpy as np

from components_r2_inputs import ROOT


def encode(signal):
    if len(signal) != 4 * 48000 or np.max(np.abs(signal)) >= 1 or not np.all(np.isfinite(signal)):
        raise ValueError("Invalid listening track duration, level or values")
    pcm = np.rint(signal * 32767).astype("<i2").tobytes()
    packed = subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-f", "s16le", "-ar", "48000",
        "-ac", "1", "-i", "-", "-map_metadata", "-1", "-f", "flac", "-",
    ], input=pcm)
    return base64.b64encode(packed).decode("ascii")


def load_captured(out, work, label, mode, case, stream):
    receipt = json.loads((out / f"{label}-captures.json").read_bytes())
    row = next(r for r in receipt["captures"] if r["mode"] == mode and r["scene"] == case)
    take = row["takes"][-1]
    path = work / "capture" / label / take["file"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != take["sha256"]:
        raise ValueError(f"Capture digest mismatch: {path}")
    if take["registration"]["correlation"] < .98:
        raise ValueError(f"Unregistered capture: {path}")
    with np.load(path) as audio:
        return audio[stream].copy()


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--revision",choices=("r2","r3"),default="r2")
    rev=ap.parse_args().revision
    out=ROOT/"eval"/("components-"+rev)
    work=ROOT/"work"/("components-"+rev+"-qa")
    definitions = {r["name"]: r for r in json.loads((out/"inputs.json").read_bytes())["cases"]}
    scenes = []
    for case, title, exact in (("burst", "연발 총성", "총성"), ("artillery", "원거리 포격", "포격"),
                               ("casings", "탄피·파편", None)):
        tracks = {}
        for key, label, mode, stream in (
            ("원본", "candidate", "reduce", "dry"),
            ("이전 15%", "baseline", "reduce", "wet"),
            ("새 버전 15%", "candidate", "reduce", "wet"),
            ("세 효과음 음소거", "candidate", "mute", "wet"),
        ):
            tracks[key] = encode(load_captured(out, work, label, mode, case, stream))
        if exact:
            tracks[f"등록한 {exact}만 음소거"] = encode(load_captured(out, work, "reference-" + case, "unselected", case, "wet"))
        with np.load(work / f"{case}.npz") as original:
            target = original["gunshot"] + original["fragment"] + original["explosion"]
            tracks["효과음만"] = encode(target)
            tracks["대사·음악만"] = encode(original["speech"] + original["music"])
        bins = np.max(np.abs(target.reshape(300, -1)), axis=1)
        scenes.append(dict(title=title, tracks=tracks, effectsEnvelope=np.rint(bins/max(bins)*95).astype(int).tolist(),
                           first=min(e["start"] for e in definitions[case]["events"])))
    template = Path(__file__).with_name("components_r2_listen.html").read_text(encoding="utf8")
    (out / "listen.html").write_text(template.replace("__AUDIO_DATA__",
        json.dumps(scenes, ensure_ascii=False, separators=(",", ":"))), encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
