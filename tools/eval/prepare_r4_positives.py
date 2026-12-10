"""Plan source-disjoint positives before scoring, then render only the saved selections."""
import argparse
import concurrent.futures
import csv
import hashlib
import io
import json
import re
import urllib.request
import wave
from pathlib import Path

import numpy as np

from prepare_fixtures import BASE, CACHE, LABELS, RATE, REV, decode, fetch
from prepare_r3 import digest, read_json, write_json

FIX = Path("fixtures")
STORAGE = CACHE / "r4"
SEED = "selective-hush-r4-source-allocation-1"
DONATE_REV = "6baf5aca0460964ad072653585837f968a87c2af"
DONATE = "https://github.com/gveres/donateacry-corpus"
DONATE_RAW = f"https://raw.githubusercontent.com/gveres/donateacry-corpus/{DONATE_REV}/"
LICENSE = "https://opendatacommons.org/licenses/dbcl/1-0/"
DB_LICENSE = "https://opendatacommons.org/licenses/odbl/1-0/"
SPLITS = ("dev", "holdout")
HEADING = "## R4 source-disjoint development and holdout"


def rank(*parts):
    return digest(":".join((SEED, *parts)).encode())


def folder(split):
    return FIX / ("r4-" + split)


def pin(path, value):
    if path.exists():
        if read_json(path) != value:
            raise ValueError("Existing pinned metadata differs: "+str(path))
        return
    write_json(path,value)


def old_metadata():
    text = (FIX / "SOURCES.md").read_text("utf8").split(HEADING)[0]
    ids = set(re.findall(r"freesound\.org/s/(\d+)/", text))
    authors = {s.casefold() for s in re.findall(r"freesound\.org/s/\d+/\) · (.*?) \|", text)}
    hashes = set(re.findall(r"\b[0-9a-f]{64}\b", text))
    assert len(ids) == 327 and len(authors) == 306
    return ids, authors, hashes


def fsd_pool(old_ids, old_authors):
    pool = []
    old_paths = []
    for part, met, coll in (("dev", "dev/info.json", "dev/collection.csv"),
                            ("eval", "eval_clips_info_FSD50K.json", "collection_eval.csv")):
        (CACHE/met).parent.mkdir(parents=True, exist_ok=True)
        info = read_json(fetch(BASE+f"metadata/{part}_clips_info_FSD50K.json", CACHE/met))
        listing = fetch(BASE+f"metadata/collection/collection_{part}.csv", CACHE/coll)
        for row in csv.DictReader(listing.read_text("utf8").splitlines()):
            ident = row["fname"]
            path = f"clips/{part}/{ident}.wav"
            if ident in old_ids:
                old_paths.append(path)
                continue
            meta = info[ident]
            if meta["uploader"].casefold() in old_authors:
                continue
            if not any(s in meta["license"] for s in ("/by/", "/zero/", "/by-sa/")):
                continue
            tags = set(row["labels"].split(","))
            groups = [k for k, v in LABELS.items() if tags & v]
            if len(groups) != 1 or groups[0] == "baby_cry":
                continue
            group = groups[0]
            pool.append(dict(id=ident, group=group, corpus="FSD50K", datasetPath=path,
                             source=f"https://freesound.org/s/{ident}/", author=meta["uploader"],
                             title=meta["title"], license=meta["license"],
                             recordist="fs:" + meta["uploader"].casefold(),
                             extraLabels=len(tags-LABELS[group])))
    assert len(old_paths) == len(old_ids)
    return pool, old_paths


def source_objects(paths):
    """Retrieve immutable object identifiers. No prior waveform is opened or downloaded."""
    by_path = {}
    ordered = sorted(set(paths))
    for start in range(0, len(ordered), 100):
        batch = ordered[start:start+100]
        key = digest("\n".join(batch).encode())
        cached = STORAGE / ("objects-" + key + ".json")
        if not cached.exists():
            req = urllib.request.Request("https://huggingface.co/api/datasets/Fhrozen/FSD50k/paths-info/"+REV,
                    data=json.dumps({"paths":batch}).encode(), headers={"Content-Type":"application/json",
                    "User-Agent":"SelectiveHush-local-evaluation/1.0"})
            with urllib.request.urlopen(req, timeout=45) as response:
                write_json(cached, json.load(response))
        for row in read_json(cached):
            by_path[row["path"]] = dict(gitOid=row["oid"], lfsSha256=row.get("lfs", {}).get("oid"))
    assert set(ordered) == set(by_path)
    return by_path


def cry_pool():
    tree = read_json(fetch("https://api.github.com/repos/gveres/donateacry-corpus/git/trees/"
                          + DONATE_REV + "?recursive=1", STORAGE/"donateacry-tree.json"))
    assert not tree["truncated"]
    rows = []
    for entry in tree["tree"]:
        path = entry["path"]
        if not path.startswith("donateacry_corpus_cleaned_and_updated_data/") or not path.endswith(".wav"):
            continue
        # Canonical UUID + upload epoch. An install does not prove a distinct person.
        match = re.match(r"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})-(\d{10,13})-", Path(path).name, re.I)
        if not match:
            continue
        install, epoch = match.groups()
        recordist = "install:" + install.lower()
        ident = rank("donation", recordist, epoch)[:16]
        rows.append(dict(id=ident, group="baby_cry", corpus="Donate-a-cry", datasetPath=path,
                         source=f"{DONATE}/blob/{DONATE_REV}/{path}", author="Donate-a-cry contributor",
                         title="Infant cry "+ident, license=LICENSE, databaseLicense=DB_LICENSE,
                         recordist=recordist, extraLabels=0, gitOid=entry["sha"]))
    return rows


def object_identity(row):
    return row.get("lfsSha256") or row["gitOid"]


def plan():
    ids, authors, _ = old_metadata()
    pool, old_paths = fsd_pool(ids, authors)
    objects = source_objects(old_paths+[r["datasetPath"] for r in pool])
    prior = {path:objects[path] for path in old_paths}
    prior_objects = {object_identity(v) for v in prior.values()}
    for r in pool:
        r.update(objects[r["datasetPath"]])
    pool += cry_pool()
    used = prior_objects.copy()
    for split in SPLITS:
        dest = folder(split)
        dest.mkdir(exist_ok=True)
        result = []
        for group in LABELS:
            eligible = [r for r in pool if r["group"] == group and
                        SPLITS[int(rank("split", r["recordist"]), 16) % 2] == split]
            eligible.sort(key=lambda r:(r["extraLabels"],rank("select", group, r["id"])))
            selected = []
            seen = set()
            for distinct_only in (True, False):
                for r in eligible:
                    if len(selected) == 20:
                        break
                    if object_identity(r) in used or (distinct_only and r["recordist"] in seen):
                        continue
                    selected.append(r)
                    used.add(object_identity(r))
                    seen.add(r["recordist"])
            if len(selected) < 10:
                raise ValueError(f"Insufficient distinct recordings: {split}, {group}, {len(selected)}")
            result.extend(selected)
        pin(dest/"positive-selection.json", result)
        print(split, {g:sum(x["group"]==g for x in result) for g in LABELS}, flush=True)
    pin(folder("dev")/"positive-prior-objects.json", prior)


def render(split, r):
    path = r["datasetPath"]
    src = fetch((BASE if r["corpus"] == "FSD50K" else DONATE_RAW)+path,
                STORAGE/("original-"+r["id"]+".wav"))
    raw = src.read_bytes()
    orig_sha = digest(raw)
    if r.get("lfsSha256"):
        assert orig_sha == r["lfsSha256"]
    else:
        assert hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest() == r["gitOid"]
    pcm = decode(src)
    frames = np.pad(pcm.astype("float64"), (0, (-len(pcm)) % 160)).reshape(-1,160)
    rms = np.sqrt(np.mean(frames*frames, axis=1))
    active = np.flatnonzero(rms >= max(1, rms.max()*.01))
    if not len(active):
        raise ValueError("All-zero source "+r["id"])
    left, right = int(active[0])*160, min(len(pcm), (int(active[-1])+1)*160)
    lead = 1200+int(r["id"], 10 if r["corpus"] == "FSD50K" else 16)%250
    samples = np.pad(pcm[left:right], (16*lead, 2*RATE))
    name = f"audio/{r['group']}-{r['id']}.wav"
    dest = folder(split)/name
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setparams((1,2,RATE,0,"NONE","not compressed"))
        f.writeframes(samples.astype("<i2").tobytes())
    wav_bytes = buffer.getvalue()
    if dest.exists():
        if dest.read_bytes() != wav_bytes:
            raise ValueError("Render differs from existing fixture: "+str(dest))
    else:
        tmp = dest.with_suffix(".part")
        tmp.write_bytes(wav_bytes)
        tmp.replace(dest)
    row = {k:r[k] for k in ("group","source","author","title","license","recordist","datasetPath","corpus")}
    if "databaseLicense" in r:
        row["databaseLicense"] = r["databaseLicense"]
    else:
        row["freesoundId"] = r["id"]
    row.update(file=name, label=r["group"], onsetMs=lead, offsetMs=lead+(right-left)/16,
               edits=f"16 kHz mono PCM, crop {left/16:g}–{right/16:g} ms, place at {lead} ms, 2 s silent tail",
               samples=len(samples), sha256=digest(wav_bytes), originalSha256=orig_sha,
               decodedAudioSha256=digest(pcm.tobytes()))
    return row


def build(split):
    dest = folder(split)
    (dest/"audio").mkdir(parents=True, exist_ok=True)
    selection = read_json(dest/"positive-selection.json")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        rows = list(pool.map(lambda r: render(split, r), selection))
    pin(dest/"positive-sources.json", rows)
    print("Rendered",split,len(rows),"positives",flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step",choices=["plan", *SPLITS])
    args = parser.parse_args()
    STORAGE.mkdir(parents=True,exist_ok=True)
    if args.step == "plan":
        plan()
    else:
        build(args.step)
