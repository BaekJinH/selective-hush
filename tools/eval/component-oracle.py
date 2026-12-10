"""Evaluate a known-stem spectral mask on licensed development mixtures."""

import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "eval/components-r2/oracle.json"
ROSTER = ROOT / "eval/component-preview/training-sources.json"
RATE, FFT, HOP = 48000, 512, 256
LENGTH = RATE
WINDOW = np.sin(np.pi * (np.arange(FFT) + 0.5) / FFT)
RNG_SEED = 18112931
SPEECH = ("Good Morning", "unknown language")
MUSIC = ("Organ -", "FALL APART")


def load(row):
    path = ROOT / row["path"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
        raise ValueError(f"Source hash mismatch for {path}")
    pcm = subprocess.check_output([
        "ffmpeg", "-v", "error", "-nostdin", "-i", str(path),
        "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-",
    ])
    return np.frombuffer(pcm, dtype="<f4")


def background_segment(x, rng):
    # Choose a non-silent one-second excerpt, including internal pauses.
    x = np.pad(x, (0, max(0, LENGTH - len(x))))
    starts = rng.integers(0, len(x) - LENGTH + 1, size=12)
    options = [x[i:i + LENGTH] for i in starts]
    for option in options:
        if np.mean(option ** 2) > np.mean(x ** 2) * 0.5:
            return option
    return max(options, key=lambda a: np.mean(a ** 2))


def transform(x):
    padded = np.pad(x, (FFT, FFT))
    frames = np.lib.stride_tricks.sliding_window_view(padded, FFT)[::HOP]
    return np.fft.rfft(frames * WINDOW)


def render(spectrum, mask):
    frames = np.fft.irfft(spectrum * mask) * WINDOW
    audio = np.zeros((len(frames) - 1) * HOP + FFT)
    for index, frame in enumerate(frames):
        start = index * HOP
        audio[start:start + FFT] += frame
    return audio[FFT:FFT + LENGTH]


def rms(x):
    return np.sqrt(np.mean(x ** 2))


def change(a, b):
    return float(20 * np.log10(max(rms(a), 1e-15) / max(rms(b), 1e-15)))


def evaluate(target_source, voice, music, snr):
    peak = np.argmax(np.abs(target_source))
    event = target_source[max(0, peak - int(.20 * RATE)):peak + int(.31 * RATE)].copy()
    # Trim quiet recording lead-in to a fixed relative threshold across source levels.
    first = np.flatnonzero(np.abs(event) >= .02 * np.max(np.abs(event)))[0]
    event = event[first:]
    onset = RATE // 4
    active = slice(onset, onset + len(event))
    early = slice(onset, onset + int(.020 * RATE))
    bed = voice + music
    event *= rms(bed[active]) / rms(event) * 10 ** (snr / 20)
    target = np.zeros(LENGTH)
    target[active] = event
    sources = [target, voice, music]
    spectra = [transform(src) for src in sources]
    if max(np.max(np.abs(render(s, 1) - x)) for s, x in zip(spectra, sources)) > 1e-6:
        raise RuntimeError("Unity overlap-add reconstruction failed")
    power = np.abs(spectra[0]) ** 2
    background = np.abs(spectra[1]) ** 2 + np.abs(spectra[2]) ** 2
    results = {}
    for level in (0, .15):
        candidates = []
        for offset in (-36, -30, -24, -18, -12, -6, 0, 6, 12, 18, 24, 30, 36):
            removal = power / (power + background * 10 ** (offset / 10) + 1e-18)
            kept = 1 - (1 - level) * removal
            wet, wet_voice, wet_music = [render(s, kept) for s in spectra]
            metrics = dict(offsetDb=offset, wholeDb=change(wet[active], target[active]),
                           first20Db=change(wet[early], target[early]),
                           speechDb=change(wet_voice[active], voice[active]),
                           musicDb=change(wet_music[active], music[active]))
            if max(abs(metrics[k]) for k in ("speechDb", "musicDb")) <= 1:
                candidates.append(metrics)
        # Zero removal is always feasible. Choose the best whole-event result
        # respecting the background constraint, independently for each mixture.
        candidates.append(dict(offsetDb=None, wholeDb=0, first20Db=0, speechDb=0, musicDb=0))
        results[str(level)] = min(candidates, key=lambda r: r["wholeDb"])
    return results


def main():
    rng = np.random.default_rng(RNG_SEED)
    rows = [r for r in json.loads(ROSTER.read_bytes())["roster"] if r["partition"] == "validation"]
    effects = [r for r in rows if r["group"] in ("gunshot", "explosion")]
    voices = [r for r in rows if r["group"] == "bed" and r["title"].startswith(SPEECH)]
    tracks = [r for r in rows if r["group"] == "bed" and r["title"].startswith(MUSIC)]
    inputs = {r["sha256"]: load(r) for r in effects + voices + tracks}
    records = []
    for effect in effects:
        for snr in (-12, 0):
            voice, music = rng.choice(voices), rng.choice(tracks)
            speech = background_segment(inputs[voice["sha256"]], rng)
            accompaniment = background_segment(inputs[music["sha256"]], rng)
            result = evaluate(inputs[effect["sha256"]], speech * .08 / rms(speech),
                              accompaniment * .055 / rms(accompaniment), snr)
            records.append(dict(kind=effect["group"], target=effect["source"], voice=voice["source"],
                                music=music["source"], activeSnrDb=snr, metrics=result))
    summary = {}
    for level, goal in (("0", -40), ("0.15", -6)):
        metrics = [r["metrics"][level] for r in records]
        summary[level] = dict(n=len(metrics), medianWholeDb=float(np.median([r["wholeDb"] for r in metrics])),
                              medianFirst20Db=float(np.median([r["first20Db"] for r in metrics])),
                              passEarlyAndWhole=sum(max(r["wholeDb"], r["first20Db"]) <= goal for r in metrics))
    data = dict(developmentOnly=True, seed=RNG_SEED, rate=RATE, fft=FFT, hop=HOP,
                estimator="Oracle requires clean target, voice and music, with per-mixture operating point.",
                scope="Attainable examples for one real-valued mask family, not a fundamental impossibility bound.",
                sourceLedger=str(ROSTER.relative_to(ROOT)), summary=summary, rows=records)
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
