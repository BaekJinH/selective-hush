"""Build the r3 sealed source partition from published metadata. Never run a model."""
import argparse
import concurrent.futures
import csv
import hashlib
import json
from pathlib import Path
import re
import wave

import numpy as np

from prepare_fixtures import BASE, LABELS, RATE, decode, fetch

ROOT = Path("fixtures/r3-holdout")
CACHE = Path("tools/eval/.cache/r3")
OLD_CACHE = CACHE.parent
CREDITS = Path("fixtures/SOURCES.md")
HEADING = "## R3 independent holdout"
SEED = "hush-r3-sealed-1"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf8"))


def write_json(path, obj):
    path.write_bytes((json.dumps(obj, ensure_ascii=False, indent=2)+"\n").encode("utf8"))


def old_metadata():
    old = CREDITS.read_text(encoding="utf8").split(HEADING)[0]
    ids = set(re.findall(r"freesound\.org/s/(\d+)/", old))
    users = {name.casefold() for name in re.findall(r"freesound\.org/s/\d+/\) · (.*?) \|", old)}
    assert len(ids) >= 160 and len(users) > 60
    return old, ids, users


def positives_plan():
    _, old_ids, old_users = old_metadata()
    records = []
    for part, metadata, collection in (
            ("dev", "dev/info.json", "dev/collection.csv"),
            ("eval", "eval_clips_info_FSD50K.json", "collection_eval.csv")):
        (OLD_CACHE/metadata).parent.mkdir(parents=True,exist_ok=True)
        info = read_json(fetch(BASE+f"metadata/{part}_clips_info_FSD50K.json", OLD_CACHE/metadata))
        source = fetch(BASE+f"metadata/collection/collection_{part}.csv", OLD_CACHE/collection)
        for row in csv.DictReader(source.read_text(encoding="utf8").splitlines()):
            ident = row["fname"]
            rec = info[ident]
            if ident in old_ids or rec["uploader"].casefold() in old_users:
                continue
            if "/by/" not in rec["license"] and "/zero/" not in rec["license"]:
                continue
            records.append((ident, set(row["labels"].split(",")), part, rec))
    result = []
    chosen = set()
    for group, tags in LABELS.items():
        others = set.union(*(v for k,v in LABELS.items() if k != group))
        pool = []
        for ident, labels, part, rec in records:
            if not labels & tags or labels & others:
                continue
            order = digest(f"{SEED}:{group}:{ident}".encode())
            pool.append((len(labels-tags), order, ident, part, rec))
        count = 0
        authors = set()
        for unique in (True, False):
            for _, _, ident, part, rec in sorted(pool):
                if count == 20:
                    break
                person = rec["uploader"].casefold()
                if ident in chosen or (unique and person in authors):
                    continue
                result.append((group,ident,part,rec))
                chosen.add(ident)
                authors.add(person)
                count += 1
            if count == 20:
                break
        if count < 10:
            raise ValueError(f"Insufficient disjoint sources for {group}: {count}")
    return result


def save_audio(group, ident, samples, start, end, url, title, author, lic, edits, **extra):
    name = f"audio/{group}-{ident}.wav"
    out = ROOT/name
    with wave.open(str(out), "wb") as f:
        f.setparams((1,2,RATE,0,"NONE","not compressed"))
        f.writeframes(samples.astype("<i2").tobytes())
    return dict(file=name, group=group, label=group if group in LABELS else "negative",
                onsetMs=start, offsetMs=end, samples=len(samples), source=url, title=title, author=author,
                license=lic, edits=edits, sha256=digest(out.read_bytes()), **extra)


def make_positive(item):
    group, ident, part, rec = item
    source = fetch(BASE+f"clips/{part}/{ident}.wav", CACHE/f"fsd-{ident}.wav")
    pcm = decode(source)
    framed = np.pad(pcm.astype("float64"),(0,(-len(pcm))%160)).reshape(-1,160)
    rms = np.sqrt(np.mean(framed*framed,axis=1))
    active = np.flatnonzero(rms >= max(1,rms.max()*.01))
    if not len(active):
        raise ValueError("All-zero source " + ident)
    left, right = int(active[0])*160, min(len(pcm),(int(active[-1])+1)*160)
    lead = 1200 + int(ident)%250
    result = np.pad(pcm[left:right],(16*lead,RATE*2))
    return save_audio(group,ident,result,lead,lead+(right-left)/16,
            f"https://freesound.org/s/{ident}/",rec["title"],rec["uploader"],rec["license"],
            f"16 kHz mono PCM, crop {left/16:g}–{right/16:g} ms, place at {lead} ms, 2 s silent tail",
            freesoundId=ident, originalSha256=digest(source.read_bytes()), fsdPartition=part)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("part",choices=["plan","positive","negative","manifest"])
    a = p.parse_args()
    for folder in (CACHE,ROOT/"audio"):
        folder.mkdir(parents=True,exist_ok=True)
    if a.part in ("plan","positive"):
        plan = positives_plan()
        write_json(ROOT/"positive-selection.json",[dict(group=g,id=i,sourcePartition=t) for g,i,t,_ in plan])
        print("Metadata-selected",len(plan),"holdout positives",flush=True)
        if a.part == "positive":
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                rows = list(pool.map(make_positive, plan))
            write_json(CACHE/"positive.json",rows)
    elif a.part == "negative":
        from prepare_r3_negatives import negatives
        write_json(CACHE/"negative.json", negatives())
    else:
        from prepare_r3_manifest import manifest
        manifest()


if __name__ == "__main__":
    main()
