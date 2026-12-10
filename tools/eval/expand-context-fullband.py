"""Add at most 80 unused FSD recordings to training; preserve validation exactly.

Selection uses pinned public source metadata only. No separator, protected audio,
or final QA output is imported. The saved plan fixes allocation before downloads.
"""
import concurrent.futures
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import urllib.request

spec = importlib.util.spec_from_file_location("base", Path(__file__).with_name("prepare-context-fullband.py"))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
ROOT, DEST = base.ROOT, base.DEST
CACHE = ROOT / "work/context-fullband/expanded"
SEED = "context-training-expansion-20261111-v1"
RESERVED_AUTHORS = {"serøutōnin//deprivəd", "serøutōnin--deprivəd", "nathanchurchyard", "grayjoy",
                    "claywh", "nicstage", "thatjeffcarter", "ngphil22", "areniporgen"}
RESERVED_IDS = {"855654", "519623", "210102", "811927", "67307", "330847", "233318", "740896"}


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2)+"\n", "utf8", newline="\n")


def allocation(original):
    blocked_authors = RESERVED_AUTHORS | {r["author"].casefold() for r in original["sources"] if r["partition"] == "validation"}
    used = set(RESERVED_IDS)
    # IDs are excluded from all prior fixture manifests. Protected author names
    # are inspected solely for partition vetoes, never waveform/output selection.
    for path in (ROOT / "fixtures").rglob("*.json"):
        if path.name in {"sources-expanded.json", "expansion-plan.json"}:
            continue
        def visit(obj):
            if isinstance(obj, dict):
                if "holdout" in str(path):
                    blocked_authors.update(str(obj[k]).casefold() for k in ("author", "uploader", "bedAuthor") if obj.get(k))
                for value in obj.values():
                    visit(value)
            elif isinstance(obj, list):
                for value in obj:
                    visit(value)
            elif isinstance(obj, str):
                used.update(re.findall(r"freesound\.org/(?:s/|people/[^/]+/sounds/)(\d+)", obj))
        visit(base.read(path))
    text = (ROOT / "fixtures/SOURCES.md").read_text("utf8").split("## Development split")[0]
    used.update(re.findall(r"freesound\.org/s/(\d+)/", text))
    blocked_authors.update(a.casefold().strip() for a in re.findall(r"\) · (.*?) \|", text))
    pools = {k: [] for k in ("shot", "explosion")}
    for split, metadata, collection in (("dev", "dev/info.json", "dev/collection.csv"),
                                         ("eval", "eval_clips_info_FSD50K.json", "collection_eval.csv")):
        info = base.read(ROOT / "tools/eval/.cache" / metadata)
        listing = (ROOT / "tools/eval/.cache" / collection).read_text("utf8").splitlines()
        for row in csv.DictReader(listing):
            ident = row["fname"]
            labels = set(row["labels"].split(","))
            item = info[ident]
            if ident in used or item["uploader"].casefold() in blocked_authors:
                continue
            if not any(s in item["license"] for s in ("/by/", "/zero/")):
                continue
            shot = bool(labels & {"Gunshot_and_gunfire"})
            blast = bool(labels & {"Explosion", "Boom"})
            if shot == blast:
                continue
            if labels & {"Screaming", "Bark", "Baby_cry_and_infant_cry", "Siren", "Chewing_and_mastication"}:
                continue
            kind = "shot" if shot else "explosion"
            wanted = {"Gunshot_and_gunfire"} if shot else {"Explosion", "Boom"}
            pools[kind].append(dict(id=ident, kind=kind, partition="train", author=item["uploader"],
                                    title=item["title"], license=item["license"], sourceLabels=sorted(labels),
                                    source=f"https://freesound.org/s/{ident}/", datasetPath=f"clips/{split}/{ident}.wav",
                                    extraLabels=len(labels-wanted)))
    selected=[]
    for kind, candidates in pools.items():
        groups = {}
        for row in candidates:
            groups.setdefault(row["author"].casefold(), []).append(row)
        for rows in groups.values():
            rows.sort(key=lambda r: (r["extraLabels"], hashlib.sha256((SEED+":"+r["id"]).encode()).digest()))
        authors = sorted(groups, key=lambda a: hashlib.sha256((SEED+":"+kind+":"+a).encode()).digest())
        chosen = []
        # One work per available author per round prevents a large pack from
        # monopolizing the first forty slots. Fewer extraneous labels rank first.
        while len(chosen) < 40 and any(groups.values()):
            for author in authors:
                if groups[author] and len(chosen) < 40:
                    chosen.append(groups[author].pop(0))
        selected.extend(chosen)
    assert len(selected) <= 80
    assert not ({r["author"].casefold() for r in selected} & blocked_authors)
    assert not ({r["id"] for r in selected} & used)
    return dict(seed=SEED, selection="CC0/CC-BY pinned FSD metadata; one target family only; exclude all prior fixture works, protected and validation authors, final QA and natural-reference authors; round robin authors then label purity and seeded digest; up to40 per class; training only",
                available={k: dict(works=len(v), authors=len({r["author"].casefold() for r in v})) for k,v in pools.items()},
                validationChange="None. Remaining new authors cannot supply ten independent gun works without reusing diagnostic or protected contributors.",
                excludedRecordedAuthors=sorted(blocked_authors), sources=selected)


def acquire(row):
    path = CACHE / (row["id"] + ".wav")
    url = f"https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/{base.REV}/{row['datasetPath']}"
    if not path.exists():
        request = urllib.request.Request(url, headers={"User-Agent": "SelectiveHush-local-development/1.0"})
        with urllib.request.urlopen(request, timeout=90) as response:
            data = response.read()
        partial = path.with_suffix(".part")
        partial.write_bytes(data)
        partial.replace(path)
    info = base.wave_info(path)
    assert info["sampleRate"] == 44100 and info["frames"] > 384, (path, info)
    digest = base.sha(path)
    return dict(row, file=base.relative(path), sha256=digest, originalFile=base.relative(path),
                originalSha256=digest, originalInfo=info, originalStartSeconds=0,
                originalEndSeconds=info["durationSeconds"], start=0, end=1000*info["durationSeconds"],
                download=url, sourceSelection="Metadata-only training expansion; no change to validation")


def main():
    source = DEST / "sources.json"
    archived = DEST / "sources-base247.json"
    if archived.exists():
        assert archived.read_bytes() == source.read_bytes()
    else:
        archived.write_bytes(source.read_bytes())
    original = base.read(archived)
    assert len(original["sources"]) == 247
    plan_path = DEST / "expansion-plan.json"
    if plan_path.exists():
        plan = base.read(plan_path)
    else:
        plan = allocation(original)
        plan["baseManifestSha256"] = base.sha(archived)
        save(plan_path, plan)
    CACHE.mkdir(parents=True, exist_ok=True)
    rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for row in pool.map(acquire, plan["sources"]):
            rows.append(row)
            print(len(rows), row["kind"], row["id"], flush=True)
    all_rows = original["sources"] + rows
    before_valid = [r for r in original["sources"] if r["partition"] == "validation"]
    assert before_valid == [r for r in all_rows if r["partition"] == "validation"]
    assert not ({r["author"].casefold() for r in all_rows if r["partition"] == "train"} &
                {r["author"].casefold() for r in before_valid})
    assert len({r["originalSha256"] for r in all_rows}) == len(all_rows)
    protected_hashes = set()
    for path in (ROOT / "fixtures").rglob("*.json"):
        if "holdout" not in str(path):
            continue
        def hashes(obj):
            if isinstance(obj, dict):
                protected_hashes.update(obj[k] for k in ("originalSha256", "sha256", "decodedAudioSha256") if obj.get(k))
                for value in obj.values():
                    hashes(value)
            elif isinstance(obj, list):
                for value in obj:
                    hashes(value)
        hashes(base.read(path))
    assert not ({r["originalSha256"] for r in rows} & protected_hashes)
    counts = {p: {k: sum(r["partition"] == p and r["kind"] == k for r in all_rows)
                  for k in ("shot", "bed", "distractor", "explosion")} for p in ("train", "validation")}
    result = dict(original, sources=all_rows, counts=counts, baseManifestSha256=base.sha(archived),
                  expansionPlanSha256=base.sha(plan_path), expansion=plan["selection"],
                  validationChange=plan["validationChange"])
    save(DEST / "sources-expanded.json", result)
    lines = ["# Additional fullband training sources", "", "2026-11-11 KST. " + plan["selection"] + ".", "",
             "The unchanged 247-source base is recorded in `sources-base247.json` and its credits in `SOURCES.md`. "
             "This expansion adds forty gun recordings and forty unrelated explosion recordings to training only. "
             "These are new works, mostly from existing training contributors; they are not forty new authors per class. "
             "Validation recordings and authors are unchanged. The frozen candidate plan precedes audio acquisition and model outputs. "
             "Source tags are published FSD collection labels, not independent human time annotations. No protected waveform or final QA output was opened.", "",
             "Original recording licenses apply. Native 44.1 kHz WAVs are local development fixtures and never bundled in the extension. "
             "Recorded-author disjointness does not certify unknown contributor aliases.", "",
             "| Kind | Work / author | License | Local original | SHA-256 |", "|---|---|---|---|---|"]
    for r in rows:
        title = r["title"].replace("|", " ").replace("\n", " ").replace("[", "(").replace("]", ")")
        lines.append(f"| {r['kind']} / train | [{title}]({r['source']}) · {r['author']} | [{r['license']}]({r['license']}) | {r['originalFile']} | {r['originalSha256']} |")
    (DEST / "EXPANSION-SOURCES.md").write_text("\n".join(lines)+"\n", "utf8", newline="\n")
    print(json.dumps(dict(available=plan["available"], added=len(rows), counts=counts,
                          sha256=base.sha(DEST / "sources-expanded.json")), indent=2))


if __name__ == "__main__":
    main()
