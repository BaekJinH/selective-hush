"""Build the independent development split from source metadata, without reading any test waveform."""
import argparse
import concurrent.futures
import csv
import hashlib
import json
from pathlib import Path
import re
import wave

import numpy as np
from prepare_fixtures import BASE, LABELS, RATE, REV, decode, fetch

DEST = Path("fixtures/dev")
CACHE = Path("tools/eval/.cache/dev")
TEST_CREDITS = Path("fixtures/SOURCES.md")
DEV_HEADING = "## Development split"
METADATA = "metadata/dev_clips_info_FSD50K.json"
COLLECTION = "metadata/collection/collection_dev.csv"


def dev_plan():
    original = TEST_CREDITS.read_text("utf8").split(DEV_HEADING, 1)[0]
    test_ids = set(re.findall(r"freesound\.org/s/(\d+)/", original))
    info = json.loads(fetch(BASE + METADATA, CACHE / "info.json").read_text("utf8"))
    with fetch(BASE + COLLECTION, CACHE / "collection.csv").open(encoding="utf8") as f:
        rows = [(r["fname"], set(r["labels"].split(","))) for r in csv.DictReader(f)]
    chosen = set()
    plan = []
    for group, labels in LABELS.items():
        others = set.union(*(values for key, values in LABELS.items() if key != group))
        candidates = []
        for sound_id, tags in rows:
            if not tags & labels or tags & others or sound_id in test_ids or sound_id in chosen:
                continue
            entry = info[sound_id]
            if "/by/" not in entry["license"] and "/zero/" not in entry["license"]:
                continue
            digest = hashlib.sha256(f"hush-dev-v2:{group}:{sound_id}".encode()).hexdigest()
            candidates.append((len(tags-labels), digest, sound_id, entry))
        uploaders = set()
        count = 0
        for unique_only in (True, False):
            for _, _, sound_id, entry in sorted(candidates):
                if sound_id in chosen or (unique_only and entry["uploader"] in uploaders):
                    continue
                plan.append((group, sound_id, entry))
                chosen.add(sound_id)
                uploaders.add(entry["uploader"])
                count += 1
                if count == 10:
                    break
            if count == 10:
                break
        assert count == 10, (group, count)
    assert len(chosen) == 80 and chosen.isdisjoint(test_ids)
    return plan


def write_wav(group, ident, samples, onset, offset, source, author, title, license_url, edits):
    file = f"audio/{group}-{ident}.wav"
    path = DEST/file
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        w.writeframes(samples.astype("<i2").tobytes())
    return dict(file=file, group=group, label=group if group in LABELS else "negative",
                onsetMs=onset, offsetMs=offset, samples=len(samples), source=source,
                author=author, title=title, license=license_url, edits=edits,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def fsd(entry):
    group, ident, info = entry
    samples = decode(fetch(BASE + f"clips/dev/{ident}.wav", CACHE / f"{ident}.wav"))
    padded = np.pad(samples.astype("float64"), (0, (-len(samples)) % 160)).reshape(-1, 160)
    rms = np.sqrt(np.mean(padded*padded, axis=1))
    active = np.flatnonzero(rms >= max(1, rms.max()*0.01))
    if not len(active):
        raise ValueError(f"No acoustic foreground in {ident}")
    left, right = int(active[0])*160, min(len(samples), (int(active[-1])+1)*160)
    lead_ms = 1200 + int(ident) % 250
    audio = np.pad(samples[left:right], (lead_ms*16, RATE*2))
    return write_wav(group, ident, audio, lead_ms, lead_ms + (right-left)/16,
                     f"https://freesound.org/s/{ident}/", info["uploader"], info["title"], info["license"],
                     f"16 kHz mono PCM; crop {left/16:g}–{right/16:g} ms; place at {lead_ms} ms; 2 s silent tail")


def write_manifest():
    rows = []
    for part in ("positive", "negative"):
        rows.extend(json.loads((CACHE/(part+".json")).read_text("utf8")))
    assert len({r["file"] for r in rows}) == len(rows)
    assert len({r["source"] for r in rows if r["label"] != "negative"}) == 80
    for row in rows:
        assert hashlib.sha256((DEST/row["file"]).read_bytes()).hexdigest() == row["sha256"]
    counts = {group: sum(1 for r in rows if r["label"] == group) for group in LABELS}
    negative_time = sum(r["samples"] for r in rows if r["label"] == "negative")/RATE
    assert all(n >= 10 for n in counts.values()) and negative_time >= 1200
    credits = TEST_CREDITS.read_text("utf8").split(DEV_HEADING, 1)[0].rstrip()
    from urllib.parse import unquote
    old_sources = {unquote(u).replace(" ", "_") for u in
                   re.findall(r"\]\((https://(?:commons\.wikimedia\.org/wiki/File:|freesound\.org/s/)[^)]*)\)", credits)}
    old_digests = set(re.findall(r"\b[a-f0-9]{64}\b", credits))
    for r in rows:
        assert unquote(r["source"]).replace(" ", "_") not in old_sources
        assert r["sha256"] not in old_digests
    manifest_tmp = DEST/"labels.csv.part"
    with manifest_tmp.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["file", "class", "onsetMs", "offsetMs"])
        for r in rows:
            writer.writerow([r["file"], r["label"], r["onsetMs"], r["offsetMs"]])
    (DEST/"sources.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
    lines = [credits, "", DEV_HEADING, "",
             "The original collection above is the locked test split. Development positives are 80 distinct "
             "recordings from the FSD50K development partition (ten per class). Source IDs are disjoint from "
             "the test fixture credits. Selection uses raw class tags, license, uploader diversity and a fixed "
             "digest ordering. The same model-independent trim and placement convention supplies boundaries. "
             "Development negatives are two fixed one-minute excerpts from each of twelve additional works. "
             "Each of conversation, music, vlog, lecture, game and Korean talk contributes four minutes. "
             "These category negatives can contain incidental sounds. No model score selected a source or crop.",
             "", "[Official FSD50K release](https://zenodo.org/records/4060432) · "
             "[Pinned development metadata and audio](https://huggingface.co/datasets/Fhrozen/FSD50k/tree/"+REV+") · "
             "[Dev labels](dev/labels.csv) · [Machine-readable credits](dev/sources.json)", "",
             "| Development WAV | Original / author | License | Modification | SHA-256 |",
             "|---|---|---|---|---|"]
    for row in rows:
        title = re.sub(r"[\[\]|\r\n]+"," ",row["title"]).strip()
        url = row["source"].replace("(", "%28").replace(")", "%29")
        lines.append(f'| dev/{row["file"]} | [{title}]({url}) · {row["author"]} | '
                     f'[license]({row["license"]}) | {row["edits"]} | {row["sha256"]} |')
    # The r3 holdout credits are maintained independently of the dev rebuild.
    _, holdout_heading, holdout_tail = TEST_CREDITS.read_text("utf8").partition("## R3 independent holdout")
    if holdout_heading:
        lines.extend(["", holdout_heading + holdout_tail.rstrip()])
    TEST_CREDITS.write_text("\n".join(lines)+"\n", encoding="utf8")
    manifest_tmp.replace(DEST/"labels.csv")
    print(f"Prepared {len(rows)} dev WAVs, {counts}, {negative_time/60:g} negative minutes.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("part", choices=["positive", "negative", "manifest"])
    args = parser.parse_args()
    (DEST/"audio").mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    if args.part == "positive":
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            rows = list(pool.map(fsd, dev_plan()))
        (CACHE/"positive.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
        print("Prepared",len(rows),"FSD50K dev positive fixtures")
    elif args.part == "negative":
        from prepare_dev_negatives import negatives
        rows = negatives()
        (CACHE/"negative.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf8")
    else:
        write_manifest()


if __name__ == "__main__":
    main()
