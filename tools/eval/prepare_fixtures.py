"""Prepare evaluation-only WAVs independently of classifier scores. Run from repo root."""
import concurrent.futures
import csv
import hashlib
import io
import json
from pathlib import Path
import subprocess
import time
import urllib.parse
import urllib.request
import wave

import numpy as np

FIX = Path("fixtures")
CACHE = Path("tools/eval/.cache")
REV = "ccf1acaff12f3f4a4c10052dddafbb6d22152c9b"
BASE = f"https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/{REV}/"
RATE = 16000
LABELS = {
    "scream": {"Screaming"},
    "gunshot": {"Gunshot_and_gunfire"},
    "explosion": {"Explosion", "Boom"},
    "chewing": {"Chewing_and_mastication"},
    "dog_bark": {"Bark"},
    "siren": {"Siren", "Police_car_(siren)", "Ambulance_(siren)", "Civil_defense_siren"},
    "baby_cry": {"Baby_cry_and_infant_cry"},
    "glass_break": {"Shatter"},
}
WIKI = {
    # Four disjoint excerpts each. Times and licenses are fixed before inference.
    "vlog": ("Was ist ein Vlog.webm", "Julesboringlife", "by-sa/3.0", [30, 100, 175, 250], 48),
    "lecture": ("200908270938-Jimmy Wales-The State of the Wiki.ogv", "Jimmy Wales / Wikimania 2009", "by-sa/4.0", [110, 230, 350, 470], 55),
    "game-ambience": ("Glitch by Wuzzy (Minetest) glitch ambience visager plateau at night loop.ogg", "Wuzzy, Visager, ost1 (Glitch); The Plateau at Night by Visager", "by/4.0", [0, 46, 92, 138], 45),
}

def fetch(url, path):
    if path.exists():
        return path
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "SelectiveHush-local-evaluation/1.0"})
            with urllib.request.urlopen(req, timeout=75) as response:
                data = response.read()
            tmp = path.with_suffix(path.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(path)
            return path
        except OSError:
            if attempt == 3:
                raise
            time.sleep(1 + attempt)

def select():
    meta = json.loads(fetch(BASE+"metadata/eval_clips_info_FSD50K.json", CACHE/"eval_clips_info_FSD50K.json").read_text("utf8"))
    raw = csv.DictReader(fetch(BASE+"metadata/collection/collection_eval.csv", CACHE/"collection_eval.csv").read_text("utf8").splitlines())
    broad = csv.DictReader(fetch(BASE+"labels/eval.csv", CACHE/"eval.csv").read_text("utf8").splitlines())
    all_labels = {r["fname"]: set(r["labels"].split(",")) for r in broad}
    rows = [(r["fname"], set(r["labels"].split(","))) for r in raw]
    used = set()
    plan = []
    for group, names in list(LABELS.items()) + [("talk", {"Conversation"}), ("music", {"Music", "Acoustic_guitar", "Piano"})]:
        negative = group not in LABELS
        pool = []
        for id_, tags in rows:
            if id_ in used or not (tags & names):
                continue
            if negative and all_labels[id_] & set.union(*LABELS.values(), {"Dog", "Glass", "Yell", "Crying_and_sobbing"}):
                continue
            rec = meta[id_]
            license_url = rec["license"]
            if "/by/" not in license_url and "/zero/" not in license_url:
                continue
            # Prefer isolated raw-label clips and different recordists. Break ties by a fixed digest.
            key = hashlib.sha256(f"hush-v1:{group}:{id_}".encode()).hexdigest()
            pool.append((len(tags-names), key, id_, rec))
        seen = set()
        n = 0
        for repeats in (False, True):
            for _, _, id_, rec in sorted(pool):
                if id_ in used or (not repeats and rec["uploader"] in seen):
                    continue
                seen.add(rec["uploader"])
                used.add(id_)
                plan.append((group, id_, rec))
                n += 1
                if n == (4 if negative else 10):
                    break
            if n == (4 if negative else 10):
                break
        assert n == (4 if negative else 10), (group, n)
    return plan

def decode(path, start=0, duration=None):
    args = ["ffmpeg", "-nostdin", "-v", "error", "-threads", "1", "-ss", str(start), "-i", str(path), "-map", "0:a:0"]
    if duration:
        args.extend(["-t", str(duration)])
    args.extend(["-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"])
    return np.frombuffer(subprocess.check_output(args), dtype="<i2")

def save(group, tag, samples, onset, offset, title, author, source, lic, changes):
    filename = f"audio/{group}-{tag}.wav"
    with wave.open(str(FIX / filename), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        out.writeframes(samples.astype("<i2").tobytes())
    return dict(file=filename, label=group if group in LABELS else "negative", onsetMs=onset,
                offsetMs=offset, title=title, author=author, url=source, license=lic, details=changes,
                sha256=hashlib.sha256((FIX / filename).read_bytes()).hexdigest())

def fsd_clip(entry):
    group, id_, meta = entry
    samples = decode(fetch(BASE+f"clips/eval/{id_}.wav", CACHE/f"fsd-{id_}.wav"))
    positive = group in LABELS
    if positive:
        # Acoustic foreground support, estimated without using model predictions.
        # Retain the complete active span, including intervening gaps and background.
        a = np.pad(samples.astype("float64"), (0, (-len(samples)) % 160)).reshape(-1, 160)
        energy = np.sqrt(np.mean(a*a, axis=1))
        active = np.where(energy >= max(1, energy.max()*0.01))[0]
        assert len(active), id_
        left, right = int(active[0])*160, min(len(samples), (int(active[-1])+1)*160)
        lead = 1200 + int(id_) % 250
        samples = np.pad(samples[left:right], (lead*16, RATE*2))
        onset, offset = lead, lead + (right-left)/16
        changes = f"16 kHz mono PCM, crop {left/16:g}–{right/16:g} ms, place at {lead} ms, 2 s silent tail"
    else:
        onset, offset = 0, len(samples)/16
        changes = "16 kHz mono PCM, whole clip"
    return save(group, id_, samples, onset, offset, meta["title"], meta["uploader"],
                f"https://freesound.org/s/{id_}/", meta["license"], changes)

def wiki_clips(entry):
    group, (title, artist, lic, starts, dur) = entry
    key = title.replace(" ", "_")
    digest = hashlib.md5(key.encode()).hexdigest() # Wikimedia URL layout, not content integrity.
    url = "https://upload.wikimedia.org/wikipedia/commons/" + digest[0]+"/"+digest[:2]+"/"+urllib.parse.quote(key)
    page = "https://commons.wikimedia.org/wiki/File:"+urllib.parse.quote(key)
    path = fetch(url, CACHE/("wiki-"+group+Path(key).suffix))
    results = []
    track = decode(path, duration=max(starts)+dur+1)
    for start in starts:
        samples = track[start*RATE:(start+dur)*RATE]
        assert len(samples) == dur*RATE, (group, start, len(samples))
        results.append(save(group, str(start), samples, 0, dur*1000, title, artist, page,
                            "https://creativecommons.org/licenses/"+lic+"/", f"{start}–{start+dur} s, 16 kHz mono PCM; same license"))
    return results

def write_manifests(rows):
    with (FIX/"labels.csv").open("w",encoding="utf8",newline="") as f:
        w=csv.writer(f)
        w.writerow(["file","class","onsetMs","offsetMs"])
        for row in rows:
            w.writerow([row[k] for k in ("file","label","onsetMs","offsetMs")])
    source_file = FIX/"SOURCES.md"
    existing = source_file.read_text(encoding="utf8") if source_file.exists() else ""
    _, section, development = existing.partition("## Development split")
    with source_file.open("w",encoding="utf8") as f:
        f.write("# Evaluation audio credits\n\nFSD50K credit: Eduardo Fonseca, Xavier Favory, Jordi Pons, Frederic Font and Xavier Serra. ")
        f.write("[Official data release](https://zenodo.org/records/4060432) and [pinned WAV/metadata mirror](https://huggingface.co/datasets/Fhrozen/FSD50k/tree/"+REV+"). ")
        f.write("The collection metadata is CC BY 4.0. Each excerpt retains the individual license shown.\n\n")
        f.write("Positive labels come from the raw FSD50K evaluation collection. Boundaries mark placement of the entire recorded foreground after level-based edge trimming. These are reproducible placement labels, not human time annotations within each source. Repeated events and residual background may occur. Negatives comprise four excerpts each of conversation, music, a vlog, a presentation, and game ambience. Each of the last three categories draws four disjoint excerpts from one source. No personal recordings are included.\n\n")
        f.write("| WAV | Original / author | License | Modification | SHA-256 |\n|---|---|---|---|---|\n")
        for r in rows:
            title = r["title"].replace("|"," ").replace("[","(").replace("]",")").replace("\n"," ")
            f.write(f"| {r['file']} | [{title}]({r['url']}) · {r['author']} | [license]({r['license']}) | {r['details']} | {r['sha256']} |\n")

        if section:
            f.write("\n" + section + development)

if __name__ == "__main__":
    CACHE.mkdir(parents=True, exist_ok=True)
    (FIX/"audio").mkdir(parents=True, exist_ok=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        fsd = list(pool.map(fsd_clip, select()))
        wiki = list(pool.map(wiki_clips, WIKI.items()))
    write_manifests(fsd + [r for group in wiki for r in group])
    print("Prepared", len(fsd)+sum(map(len, wiki)), "licensed evaluation clips")

