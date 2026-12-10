"""Prepare known dry foreground/bed pairs for the selective-gunfire development probe."""
import hashlib
import json
import wave
from pathlib import Path

import numpy as np

RATE = 16000
WORK = Path("work/selective-validation")
OUT = WORK / "audio"
DEV = Path("fixtures/r5-dev/positives")
BEDS = Path("fixtures/r5-supplement")
MIX = Path("work/r5-supplement-mix")
EXAMPLES = Path("fixtures/r5-listening-examples")


def read_wave(path, expected=None):
    if expected and hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Unexpected source bytes in {path}")
    with wave.open(str(path)) as wav:
        assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (RATE, 1, 2)
        return np.frombuffer(wav.readframes(wav.getnframes()), "<i2").astype(float) / 32768


def store_wave(path, data):
    assert np.max(np.abs(data)) < 1
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        wav.writeframes(np.rint(data * 32767).astype("<i2").tobytes())


def item(name, signal, bed, onset, offset, kind, existing=None):
    # Float references retain both sources separately for unbiased reconstruction.
    np.savez(WORK / (name+".npz"), shot=signal, bed=bed)
    if existing:
        path, digest = existing
        mix = read_wave(path, digest)
        assert np.max(np.abs(mix - (signal + bed))) < 2 / 32768
        (OUT / (name+".wav")).write_bytes(path.read_bytes())
    else:
        store_wave(OUT / (name+".wav"), signal + bed)
    return dict(file="audio/"+name+".wav", id="gunshot", onsetMs=onset, offsetMs=offset,
                group=kind, sha256=hashlib.sha256((OUT/(name+".wav")).read_bytes()).hexdigest())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    sources = json.loads(Path("fixtures/r5-supplement-mix/sources.json").read_bytes())
    rows = []
    for r in sources:
        if r["group"] != "gunshot":
            continue
        shot = read_wave(DEV / r["positiveFile"], r["positiveSha256"]) / r["peakDivisor"]
        start = round(r["bedStartMs"] * RATE / 1000)
        bed = read_wave(BEDS / r["bedFile"], r["bedSha256"])[start:start+len(shot)]
        bed *= r["bedMultiplier"] / r["peakDivisor"]
        rows.append(item(Path(r["file"]).stem, shot, bed, r["onsetMs"], r["offsetMs"],
                         "paired", (MIX/r["file"], r["sha256"])))
    assert len(rows) == 16
    # An audible diagnostic for the user's repeated-fire scenario. Same real CC0
    # shot and synthetic speech as the existing credited guide. No private media.
    voice = read_wave(EXAMPLES / "speech-only.wav")
    shot = (read_wave(EXAMPLES / "speech-and-gunshot.wav") - voice)[35040:]
    peak = np.argmax(abs(shot))
    first = max(0, peak - round(.006 * RATE))
    shot = shot[first:first+round(.17 * RATE)].copy()
    shot *= np.minimum(1, np.arange(len(shot))[::-1] / (RATE * .02))
    shot *= .36 / np.max(abs(shot))
    bed = np.tile(voice, 3)
    bed *= .17 / np.max(abs(bed))
    shots = np.zeros_like(bed)
    intervals = [(1.4, 3.0), (4.2, 5.25), (7.1, 8.5)]
    for a, b in intervals:
        for t in np.arange(a, b, .111):
            i = round(t * RATE)
            shots[i:i+len(shot)] += shot
    rows.append(item("rapid-fire", shots, bed, intervals[0][0]*1000,
                     (intervals[-1][1]+.17)*1000, "constructed rapid-fire"))
    # A listening reference for the requested behavior. Both halves contain the
    # identical speech samples; only the known gunshot stem changes in level.
    excerpt = slice(0, 4 * RATE)
    ideal_comparison = np.concatenate(((bed + shots)[excerpt], np.zeros(RATE // 2),
                                       (bed + 0.15 * shots)[excerpt]))
    reference_dir = Path("eval/selective")
    reference_dir.mkdir(parents=True, exist_ok=True)
    store_wave(reference_dir / "compare-ideal-reference.wav", ideal_comparison)
    rows.append(item("speech-only", np.zeros_like(bed), bed, 0, len(bed)/RATE*1000, "control"))
    for source in json.loads((BEDS/"all-sources.json").read_bytes()):
        if source["status"] == "clean":
            voice = read_wave(BEDS/source["file"],source["sha256"])
            rows.append(item("clean-"+Path(source["file"]).stem, np.zeros_like(voice), voice,
                             0, len(voice)/RATE*1000, "clean conversation",
                             (BEDS/source["file"],source["sha256"])))
    # A repeatable percussion stress control with no gunshot. It covers a confound
    # that an impulse-only algorithm could mistake for automatic fire.
    rng = np.random.default_rng(20261106)
    music = np.zeros(6*RATE)
    t = np.arange(len(music))/RATE
    for note in (146.83,174.61,220.0,293.66):
        music += .026*np.sin(2*np.pi*note*t) * (.6+.4*np.cos(2*np.pi*t/2))
    dt = np.arange(round(.2*RATE))/RATE
    for i, start in enumerate(np.arange(0,5.8,.25)):
        kick=.18*np.sin(2*np.pi*(47*dt+2.5*(1-np.exp(-dt/.018))))*np.exp(-dt/.075)
        snare=.09*rng.standard_normal(len(dt))*np.exp(-dt/.037)
        pulse = snare if i%4==2 else kick if i%2==0 else .20*snare
        j=round(start*RATE)
        music[j:j+len(dt)] += pulse
    rows.append(item("drum-control", np.zeros_like(music), music, 0, 6000, "control"))
    (WORK/"manifest.json").write_text(json.dumps(rows, indent=2)+"\n", encoding="utf8")
    print(f"{len(rows)} local mixes and controls")


if __name__ == "__main__":
    main()
