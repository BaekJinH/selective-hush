"""Generate the registered native-rate compound gunfire scenes and separate controls."""
import hashlib
import json
import subprocess
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "work/layered-chrome"
EVIDENCE = ROOT / "eval/selective-layered"
RATE = 48000
STEMS = ("body", "debris", "blast", "speech", "music")
SCENES = (
    ("smg", "weapons/smg/primary.ogg", "weapons/rifle/explode.ogg", "62333",
     [.67, .773, .873, .981, 1.081, 1.190, 1.295, 1.412, 2.88, 3.014, 3.151, 3.271, 3.404]),
    ("pistol", "weapons/pistol/primary.ogg", "weapons/explode2.ogg", "233514",
     [.73, .873, 1.004, 1.151, 1.299, 1.442, 1.590, 2.95, 3.086, 3.250, 3.408, 3.533]),
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def json_write(path, data):
    # Hash-linked input manifests were first registered on Windows. Preserve
    # those exact bytes when reconstructing either fixture on another platform.
    newline = "\r\n" if path.name in {"chrome-inputs.json", "p90-input.json"} else "\n"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf8", newline=newline)


def decode(path, sha256):
    assert digest(path) == sha256, path
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path),
                                   "-ar", str(RATE), "-ac", "1", "-f", "f32le", "-"])
    return np.frombuffer(raw, "<f4").astype(np.float64)


def taper(values, fade_ms):
    edge = min(round(RATE * fade_ms / 1000), len(values) // 2)
    values[:edge] *= np.linspace(0, 1, edge)
    values[-edge:] *= np.linspace(1, 0, edge)
    return values


def foremost_peak_excerpt(values, duration, lead=.006):
    # Preserve the recorded attack and natural decay of each digital asset.
    n = min(len(values), round(RATE * duration))
    start = int(np.clip(np.argmax(abs(values)) - round(lead * RATE), 0, len(values) - n))
    return taper(values[start:start+n].copy(), 1.5)


def put(track, sound, sec, amplitude=1):
    i = round(sec * RATE)
    assert 0 <= i and i + len(sound) <= len(track)
    track[i:i+len(sound)] += amplitude * sound


def rms(x):
    return np.sqrt(np.mean(np.square(x, dtype=np.float64)))


def music(scene_index, n):
    rng = np.random.default_rng(193871 + scene_index)
    track = np.zeros(n)
    tempo = [.43, .37][scene_index]
    for beat, start in enumerate(np.arange(0, n/RATE, tempo)):
        idx = round(start * RATE)
        t = np.arange(min(n - idx, round(.60 * RATE))) / RATE
        if not len(t):
            continue
        hz = [196, 220][scene_index] * 2**([0, 7, 3, 5, 0, 10, 7, 3][beat % 8] / 12)
        envelope = np.minimum(1, t / .008) * np.exp(-5*t)
        piece = envelope * (.55*np.sin(2*np.pi*hz*t) + .21*np.sin(2*np.pi*hz*1.25*t)
                            + .08*np.sin(2*np.pi*hz*2*t))
        if beat % 4 in (0, 2):
            piece += .35*np.exp(-29*t)*np.sin(2*np.pi*(52*t + 1.2*(1-np.exp(-50*t))))
        else:
            piece += .20*np.exp(-41*t)*sosfilt(butter(2, .16, btype="highpass", output="sos"),
                                                 rng.normal(size=len(t)))
        track[idx:idx+len(t)] += piece
    return taper(track, 10)


def fragments(rng, duration=.165):
    z = np.zeros(round(duration * RATE))
    filtered = butter(2, 2600, fs=RATE, btype="highpass", output="sos")
    for delay in (.004, .034, .068):
        count = min(round(.085 * RATE), len(z) - round(delay * RATE))
        t = np.arange(count) / RATE
        modes = rng.uniform(3000, 14000, 3)
        ringing = sum(np.sin(2*np.pi*f*t + phase) for f, phase in zip(modes, rng.uniform(0, 2*np.pi, 3)))
        burst = .38*ringing*np.exp(-t/.020) + .65*sosfilt(filtered, rng.normal(size=count))*np.exp(-t/.009)
        put(z, taper(burst, .5), delay, rng.uniform(.65, 1))
    return z


def save_case(name, sources, onsets, group, manifest):
    y = sum(sources.values())
    assert np.max(abs(y)) < .9 and len(y) % 480 == 0
    path = WORK / (name + ".wav")
    wavfile.write(path, RATE, np.rint(y*32767).astype("<i2"))
    np.savez(WORK / (name + ".npz"), **sources)
    manifest.append(dict(name=name, group=group, onsets=onsets, durationSeconds=len(y)/RATE,
                         peak=float(np.max(abs(y))), inputSha256=digest(path)))


def prepare():
    WORK.mkdir(exist_ok=True, parents=True)
    EVIDENCE.mkdir(exist_ok=True, parents=True)
    library = json.loads((ROOT / "eval/r5/asset-library.json").read_bytes())
    assets = {s["path"]: s for s in library["files"]}
    voices = {s["id"]: s for s in json.loads((ROOT / "fixtures/r5-supplement/all-sources.json").read_bytes())}
    previously_used = json.loads((ROOT / "eval/selective/gunshot-training.json").read_bytes())["sources"]
    excluded = {v for s in previously_used for k in ("source", "sha256") if (v := s.get(k))}
    selected = {}
    manifests = []

    def asset(filename, seconds):
        s = assets[filename]
        assert not {s["source"], s["sha256"]} & excluded
        selected[filename] = dict(source=s["source"], sha256=s["sha256"], author=library["credit"],
                                  license=library["license"], terms=library["terms"])
        return foremost_peak_excerpt(decode(ROOT / "work/r5-asset" / filename, s["sha256"]), seconds)

    for index, (name, gun_path, blast_path, voice_id, onsets) in enumerate(SCENES):
        rng = np.random.default_rng(781311 + index)
        n = RATE * 6
        s = {tag: np.zeros(n) for tag in STEMS}
        v = voices[voice_id]
        assert v["status"] == "clean" and not {v["sha256"], v["source"]} & excluded
        selected[v["file"]] = {k: v[k] for k in ("title", "author", "license", "source", "sha256")}
        voice = decode(ROOT / "fixtures/r5-supplement" / v["file"], v["sha256"])
        s["speech"] = taper(voice[RATE:RATE+n].copy(), 5)
        assert len(s["speech"]) == n
        s["music"] = music(index, n)
        gun, blast = asset(gun_path, .23), asset(blast_path, .65)
        blast = sosfilt(butter(2, 1600, fs=RATE, output="sos"), blast)
        for onset in onsets:
            put(s["body"], gun, onset, rng.uniform(.80, 1.0))
            put(s["debris"], fragments(rng), onset + rng.uniform(.019, .047))
        for onset in (onsets[4], onsets[-2]):
            put(s["blast"], blast, onset + .072)
        active = abs(s["body"]) + abs(s["debris"]) + abs(s["blast"]) > .000001
        s["speech"] *= .046/rms(s["speech"][active])
        s["music"] *= .032/rms(s["music"][active])
        for tag, level in (("body", 1), ("debris", .33), ("blast", .52)):
            s[tag] *= level/rms(s[tag][active])
        fg = s["body"] + s["debris"] + s["blast"]
        fgscale = rms((s["speech"]+s["music"])[active]) * 10**(.2) / rms(fg[active])
        for tag in ("body", "debris", "blast"):
            s[tag] *= fgscale
        # One scene gain on *all* stems, holding headroom for Chrome capture and boost.
        factor = .355 / np.max(abs(sum(s.values())))
        for tag in STEMS:
            s[tag] *= factor
        save_case(name, s, onsets, "compound", manifests)
        if index == 0:
            for label in ("speech", "music", "body", "debris"):
                if label in ("speech", "music"):
                    raw = s[label][:2*RATE].copy()
                else:
                    raw = s[label][int(.5*RATE):int(2.5*RATE)].copy()
                save_case("only-" + label, {label: taper(raw, 5)}, [], "control", manifests)

    boom = asset("weapons/mine/explode2.ogg", .90)
    ctrl = np.zeros(2*RATE)
    put(ctrl, boom, .26, .28 / max(abs(boom)))
    save_case("only-independent-blast", {"independentBlast": ctrl}, [], "control", manifests)
    manifest = {"sampleRate": RATE, "sources": selected, "cases": manifests,
                "licenseForRedistributedComparisons": "CC BY-SA 3.0"}
    json_write(EVIDENCE / "chrome-inputs.json", manifest)
    print(len(manifests), "registered cases;", digest(EVIDENCE / "chrome-inputs.json"))


if __name__ == "__main__":
    prepare()
