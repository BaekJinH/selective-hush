"""Offline Waveformer gunshot remix benchmark on previously registered r5 development mixtures."""
import ast
import hashlib
import json
import math
import os
import platform
import time
from collections import OrderedDict
from pathlib import Path
from typing import Optional

import numpy as np
import torch
from scipy.io import wavfile
from scipy.signal import correlate, resample_poly


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "work/selective-neural"
HASHES = {
    "default_ckpt.pt": "e21e7db0f5667f6f8d7e6492500f11930ac53702248765ed428c33334c39bba6",
    "default_config.json": "709884970814541886d91a0a0cbdf02b7dbcbac33b91ce246b2bb505db36d06f",
    "src/training/dcc_tf.py": "83c70affc64904327633e9ae175d1fb1172a7f1826bba8045ee483d4784e1083",
    "Waveformer.py": "34cc7fb3e98ce6988bb764c9405566be718148eaa3640ba1f0530df7aea4eb9a",
    "speechbrain-transformer.py": "d2ac72bf3681180129efd475ecfcfc9315cb2787aee4716040742f9fa59a974b",
}
GAIN = {"mute": 0.0, "reduce15": 0.15, "unity": 1.0, "boost150": 1.5, "boost200": 2.0}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_model():
    for name, expected in HASHES.items():
        assert digest(ASSETS / name) == expected, name
    # Load the unmodified upstream inference definitions only. The other imports
    # in that research file belong to training, scoring and dataset utilities.
    env = dict(torch=torch, nn=torch.nn, F=torch.nn.functional, Tensor=torch.Tensor,
               math=math, OrderedDict=OrderedDict, Optional=Optional)
    for name, want in [
        ("speechbrain-transformer.py", lambda n: n.name == "PositionalEncoding"),
        ("src/training/dcc_tf.py", lambda n: isinstance(n, ast.ClassDef) or n.name == "mod_pad"),
    ]:
        path = ASSETS / name
        tree = ast.parse(path.read_bytes(), filename=str(path))
        selected = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and want(n)]
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), env)
    params = json.loads((ASSETS / "default_config.json").read_bytes())["model_params"]
    model = env["Net"](**params).cpu().eval()
    # These legacy NumPy scalar objects occur in the checkpoint's training log.
    checkpoint = ASSETS / "default_ckpt.pt"
    assert set(torch.serialization.get_unsafe_globals_in_checkpoint(checkpoint)) <= {
        "numpy.core.multiarray.scalar", "numpy.dtype"}
    with torch.serialization.safe_globals([(np._core.multiarray.scalar, "numpy.core.multiarray.scalar"),
                                           np.dtype, type(np.dtype("float64")), type(np.dtype("float32")),
                                           type(np.dtype("int64"))]):
        weights = torch.load(checkpoint, weights_only=True, map_location="cpu")["model_state_dict"]
    model.load_state_dict(weights, strict=True)
    caller = ast.parse((ASSETS / "Waveformer.py").read_bytes())
    targets = next(ast.literal_eval(n.value) for n in caller.body if isinstance(n, ast.Assign)
                   and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "TARGETS")
    query = torch.zeros(1, len(targets), device="cpu")
    query[0, targets.index("Gunshot_or_gunfire")] = 1
    return model, query


def load_wav(path, expected):
    assert digest(path) == expected, path
    rate, pcm = wavfile.read(path)
    assert rate == 16000 and pcm.dtype == np.int16 and pcm.ndim == 1
    return pcm.astype(np.float64) / 32768


def amplitude_db(ratio):
    return float(20 * np.log10(max(abs(ratio), 1e-12)))


def estimate_stem(mixed, model, query):
    inp = resample_poly(mixed, 441, 160).astype(np.float32)
    started = time.perf_counter()
    with torch.inference_mode():
        estimate = model(torch.from_numpy(inp).reshape(1, 1, -1), query).flatten().numpy()
    seconds = time.perf_counter() - started
    assert len(estimate) == len(inp) and np.isfinite(estimate).all()
    stem = resample_poly(estimate.astype(np.float64), 160, 441)[:len(mixed)]
    return stem, seconds


def mixture_phase_stem(mixed, estimate):
    size, hop = 512, 128
    window = np.sqrt(np.hanning(size + 1)[:-1])
    x, e = (np.pad(signal, (size, size)) for signal in (mixed, estimate))
    output, weight = np.zeros_like(x), np.zeros_like(x)
    pe, pr = None, None
    for i in range(0, len(x) - size + 1, hop):
        sl = slice(i, i + size)
        xf = np.fft.rfft(x[sl] * window)
        ef = np.fft.rfft(e[sl] * window)
        et, er = abs(ef) ** 2, abs(xf - ef) ** 2
        pe = et if pe is None else .5 * (pe + et)
        pr = er if pr is None else .5 * (pr + er)
        mask = pe / (pe + pr + 1e-12)
        output[sl] += np.fft.irfft(mask * xf) * window
        weight[sl] += window * window
    output = output[size:size + len(x) - 2 * size]
    return output / weight[size:size + len(output)]


def lag_diagnostic(estimate, target, active):
    radius = 512
    a, b = active.start, active.stop
    assert a >= radius and b + radius <= len(estimate)
    segment = estimate[a - radius:b + radius]
    target = target[active]
    power = np.r_[0., np.cumsum(segment ** 2)]
    norms = np.linalg.norm(target) * np.sqrt(np.maximum(power[len(target):] - power[:-len(target)], 0))
    cc = correlate(segment, target, mode="valid", method="fft") / np.maximum(norms, 1e-15)
    best = int(np.argmax(cc))
    return dict(lagMs=(best - radius) / 16., atZero=float(cc[radius]), atBestLag=float(cc[best]))


def evaluate(source, model, query):
    mixed = load_wav(ROOT / "work/r5-supplement-mix" / source["file"], source["sha256"])
    target = load_wav(ROOT / "fixtures/r5-dev/positives" / source["positiveFile"], source["positiveSha256"])
    bed = load_wav(ROOT / "fixtures/r5-supplement" / source["bedFile"], source["bedSha256"])
    factor = (32767 / 32768) / source["peakDivisor"]
    target *= factor
    bed_start = round(source["bedStartMs"] * 16)
    bed = bed[bed_start:bed_start + len(mixed)] * (factor * source["bedMultiplier"])
    assert len(bed) == len(target) == len(mixed)
    assert np.max(np.abs(target + bed - mixed)) <= 0.501 / 32768

    stem, seconds = estimate_stem(mixed, model, query)
    active = slice(round(source["onsetMs"] * 16), round(source["offsetMs"] * 16))
    methods = {"direct": stem, "residualMask": mixture_phase_stem(mixed, stem)}
    actions = {name: score(mixed, target, bed, active, estimate) for name, estimate in methods.items()}
    return dict(file=source["file"], pcmSha256=source["sha256"], bed=source["bedFile"],
                seconds=len(mixed) / 16000, forwardSeconds=seconds, actions=actions["direct"],
                maskedActions=actions["residualMask"], lag=lag_diagnostic(stem, target, active))


def score(mixed, target, bed, active, stem):
    refs = np.column_stack((target[active], bed[active]))
    inactive = np.ones(len(mixed), dtype=bool)
    inactive[active] = False
    results = {}
    for name, gain in GAIN.items():
        y = mixed + (gain - 1) * stem
        coeff, _, rank, _ = np.linalg.lstsq(refs, y[active], rcond=None)
        assert rank == 2
        error = y[active] - (gain * target[active] + bed[active])
        residual = y[active] - refs @ coeff
        results[name] = {
            "targetCoefficient": float(coeff[0]), "targetDb": amplitude_db(coeff[0]),
            "speechCoefficient": float(coeff[1]), "speechDb": amplitude_db(coeff[1]),
            "errorRelativeToBedDb": amplitude_db(np.linalg.norm(error) / np.linalg.norm(bed[active])),
            "errorRelativeToUnprocessedDb": None if gain == 1 else amplitude_db(np.linalg.norm(error)
                / np.linalg.norm((mixed - (gain * target + bed))[active])),
            "unexplainedRelativeToBedDb": amplitude_db(np.linalg.norm(residual) / np.linalg.norm(bed[active])),
            "outsideEventErrorRelativeToBedDb": amplitude_db(np.linalg.norm((y - mixed)[inactive])
                                                              / np.linalg.norm(mixed[inactive])),
            "overFullScaleSamples": int((np.abs(y) > 1).sum()),
        }
    return results


def summarize(rows, method):
    metrics = {}
    for action in GAIN:
        values = [r[method][action] for r in rows]
        metrics[action] = {k: float(np.median([v[k] for v in values])) if values[0][k] is not None else None
                           for k in values[0]}
        metrics[action]["speechWithin1dBCount"] = sum(abs(v["speechDb"]) <= 1 for v in values)
        metrics[action]["targetAtLeast6dBQuieterCount"] = sum(v["targetDb"] <= -6 for v in values)
        metrics[action]["totalOverFullScaleSamples"] = sum(v["overFullScaleSamples"] for v in values)
        metrics[action]["targetWithin3DbOfRequest"] = (None if GAIN[action] == 0 else
            sum(abs(v["targetDb"] - amplitude_db(GAIN[action])) <= 3 for v in values))
    return metrics


def render_rapid_example(model, query):
    folder = ROOT / "work/selective-validation"
    case = next(r for r in json.loads((folder / "manifest.json").read_bytes()) if r["group"] == "constructed rapid-fire")
    dry = load_wav(folder / case["file"], case["sha256"])
    references = np.load(folder / "rapid-fire.npz")
    shot, bed = references["shot"], references["bed"]
    assert np.max(abs(shot + bed - dry)) <= 2 / 32768
    active = slice(round(case["onsetMs"] * 16), round(case["offsetMs"] * 16))
    direct, _ = estimate_stem(dry, model, query)
    masked = mixture_phase_stem(dry, direct)
    files = {"original": dry}
    for action in ("reduce15", "mute", "boost200"):
        gain = GAIN[action]
        files[action] = dry + (gain - 1) * direct
        files["masked-" + action] = dry + (gain - 1) * masked
        files["ideal-" + action] = bed + gain * shot
    gain = min(1., .95 / max(np.max(abs(x)) for x in files.values()))
    out = ASSETS / "rapid-fire"
    out.mkdir(exist_ok=True)
    for name, x in files.items():
        wavfile.write(out / (name + ".wav"), 16000, np.rint(x * 32767 * gain).astype(np.int16))
    return dict(exampleSha256=case["sha256"], commonListeningGain=gain,
                actions=score(dry, shot, bed, active, direct), maskedActions=score(dry, shot, bed, active, masked))


def main():
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    os.environ["OMP_NUM_THREADS"] = "1"
    model, query = load_model()
    manifest = ROOT / "fixtures/r5-supplement-mix/sources.json"
    sources = [r for r in json.loads(manifest.read_bytes()) if r["group"] == "gunshot"]
    assert len(sources) == 16
    rows = []
    for s in sources:
        row = evaluate(s, model, query)
        rows.append(row)
        print(row["file"], round(row["forwardSeconds"], 3), flush=True)
    metrics = summarize(rows, "actions")
    length = sum(r["seconds"] for r in rows)
    duration = sum(r["forwardSeconds"] for r in rows)
    result = dict(inputs="all feasible preregistered r5 supplemental gunshots over conversation, development only",
                  sha256=HASHES, manifestSha256=hashlib.sha256(manifest.read_text("utf8").encode()).hexdigest(),
                  backend=f"PyTorch {torch.__version__} CPU, 1 intra/inter-op thread", platform=platform.platform(),
                  secondsAudio=length, secondsForward=duration, forwardRTF=duration / length,
                  stats="unweighted per-file median unless field states Count or total",
                  computed=metrics, masked=summarize(rows, "maskedActions"), files=rows,
                  rapidFire=render_rapid_example(model, query))
    out = ROOT / "eval/selective/neural-reference.json"
    out.parent.mkdir(exist_ok=True, parents=True)
    out.write_text(json.dumps(result, indent=2) + "\n", "utf8")
    print(json.dumps(metrics, indent=2), flush=True)


if __name__ == "__main__":
    main()
