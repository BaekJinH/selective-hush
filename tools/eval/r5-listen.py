"""Make an offline, title-free listening pack; import only fully reviewed exports."""
import argparse
import hashlib
import json
import secrets
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLASSES = set(json.loads((ROOT / "tools/eval/r5-protocol.json").read_text())["targetClasses"])


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_new(path, data):
    with path.open("x", encoding="utf8", newline="\n") as out:
        json.dump(data, out, ensure_ascii=False, indent=2, allow_nan=False)
        out.write("\n")


def render_page(pack, stamp, rows):
    items = [dict(token=token, durationMs=r["durationMs"]) for token, r in rows.items()]
    template = (ROOT / "tools/eval/r5-listen.html").read_text(encoding="utf8")
    examples = ROOT / "fixtures/r5-listening-examples"
    (pack / "examples").mkdir(exist_ok=True)
    for name in ("speech-only.wav", "speech-and-gunshot.wav"):
        shutil.copyfile(examples / name, pack / "examples" / name)
    (pack / "index.html").write_text(template.replace("__BLIND_MANIFEST__",
                              json.dumps(dict(stamp=stamp, items=items))), encoding="utf8")


def build(split, scene, pack, key_path):
    if pack.exists() or key_path.exists():
        raise ValueError("Existing blinded assignment; reuse the existing index.html")
    rows = read(scene / "review-queue.json")
    if not rows or len({r["file"] for r in rows}) != len(rows):
        raise ValueError("Empty or duplicate input queue")
    rng = secrets.SystemRandom()
    rng.shuffle(rows)
    private = {}
    (pack / "audio").mkdir(parents=True)
    for r in rows:
        source = (scene / r["file"]).resolve()
        if source.parent != (scene / "audio").resolve() or source.suffix != ".wav":
            raise ValueError("Invalid audio path")
        if hashlib.sha256(source.read_bytes()).hexdigest() != r["sha256"]:
            raise ValueError("Source checksum mismatch")
        token = secrets.token_hex(14)
        shutil.copyfile(source, pack / "audio" / (token + ".wav"))
        private[token] = r
    stamp = hashlib.sha256(json.dumps(private, sort_keys=True).encode()).hexdigest()
    write_new(key_path, dict(split=split, stamp=stamp, rows=private))
    render_page(pack, stamp, private)
    print(pack / "index.html")


def validate_export(export, key, scene):
    if export["stamp"] != key["stamp"] or set(export["data"]) != set(key["rows"]):
        raise ValueError("Review is partial or from a different blind assignment")
    queue = sorted(read(scene / "review-queue.json"), key=lambda row: row["file"])
    if queue != sorted(key["rows"].values(), key=lambda row: row["file"]):
        raise ValueError("Review queue changed since blind assignment")
    result = []
    for token, r in key["rows"].items():
        row = export["data"][token]
        if row["reviewed"] is not True:
            raise ValueError("Incomplete review: " + token)
        if hashlib.sha256((scene / r["file"]).read_bytes()).hexdigest() != r["sha256"]:
            raise ValueError("Audio changed since assignment")
        events, uncertain = [], []
        for i in row["intervals"]:
            if not (type(i["onsetMs"]) is int and type(i["offsetMs"]) is int and
                    0 <= i["onsetMs"] < i["offsetMs"] <= r["durationMs"]):
                raise ValueError("Invalid sound interval")
            span = dict(onsetMs=i["onsetMs"], offsetMs=i["offsetMs"])
            if i["id"] == "uncertain":
                uncertain.append(span)
            elif i["id"] in CLASSES:
                events.append(dict(id=i["id"], **span))
            else:
                raise ValueError("Unknown class")
        result.append(dict(**r, reviewed=True, events=events, uncertain=uncertain))
    return sorted(result, key=lambda r: r["file"])


def check_playback(token, played, duration_ms):
    covered, last = 0, 0
    duration = duration_ms / 1000
    for start, end in sorted(played):
        if not 0 <= start < end <= duration + 0.001:
            raise ValueError("Invalid listened interval")
        covered += max(0, min(duration, end) - max(last, start))
        last = max(last, end)
    if covered < duration * 0.999:
        raise ValueError("Incomplete coverage: " + token)


def combine_exports(paths, key):
    rows = {}
    for path in paths:
        export = read(path)
        if export.get("stamp") != key["stamp"] or not set(export["data"]) <= set(key["rows"]):
            raise ValueError("Export belongs to a different blind assignment")
        for token, row in export["data"].items():
            if row.get("reviewed") is not True:
                continue
            check_playback(token, row["played"], key["rows"][token]["durationMs"])
            # A second reviewer must independently adjudicate disagreements.
            # File order and how listeners paused playback have no bearing on truth.
            intervals = sorted(row["intervals"], key=lambda i: (i["onsetMs"],i["offsetMs"],i["id"]))
            if token in rows and intervals != rows[token]["intervals"]:
                raise ValueError("Conflicting blind reviews; adjudicate recording " + token)
            rows[token] = dict(row, intervals=intervals)
    return dict(stamp=key["stamp"], data=rows)


def seal(scene, export_paths, key):
    """One fully covered independent human pass, keeping its unknown intervals."""
    method = scene / "review-method.json"
    if read(method)["status"] != "pending":
        raise ValueError("Review status is already locked")
    result = validate_export(combine_exports(export_paths,key), key, scene)
    before = scene / "labels.json"
    if before.exists() and read(before) != result:
        raise ValueError("Conflicting existing labels; adjudicate independently before locking")
    evidence = scene / "human-review.json"
    if evidence.exists():
        if read(evidence) != result:
            raise ValueError("Conflicting existing human review")
    else:
        write_new(evidence, result)
    if not before.exists():
        write_new(before, result)
    digest = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()
    record = dict(status="complete", reviewerType="human", method="Full blinded listening coverage; any overlapping listener submissions agree. Unknown intervals retained.",
                  evidence=["human-review.json"], queueSha256=digest(scene / "review-queue.json"), labelsSha256=digest(before),
                  originalExportHashes=[digest(p) for p in export_paths], assignmentStamp=key["stamp"])
    pending = scene / "review-method.json.next"
    write_new(pending, record)
    pending.replace(method)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("split", choices=["dev", "holdout"])
    cli.add_argument("--import-review", type=Path, nargs="+",
                     help="One full export or several partial blind exports from the same pack.")
    cli.add_argument("--seal-human", action="store_true",
                     help="After confirming the export came from an independent human listener, seal it as the reference.")
    cli.add_argument("--refresh-page", action="store_true", help="Refresh instructions, preserving existing reviewer progress and assignment.")
    args = cli.parse_args()
    scene = ROOT / f"fixtures/r5-{args.split}/scenes"
    pack = ROOT / f"work/r5-listen-{args.split}"
    key = pack.with_suffix(".key.json")
    if args.seal_human and not args.import_review:
        cli.error("--seal-human needs --import-review")
    if args.refresh_page:
        if args.import_review:
            cli.error("Request one operation at a time")
        assignment = read(key)
        render_page(pack, assignment["stamp"], assignment["rows"])
    elif args.import_review is None:
        build(args.split, scene, pack, key)
    elif args.seal_human:
        seal(scene, args.import_review, read(key))
        print("Sealed blind human labels, retaining uncertain intervals.")
    else:
        assignment = read(key)
        result = validate_export(combine_exports(args.import_review,assignment), assignment, scene)
        write_new(scene / "human-review.json", result)
        print("Saved independent review. Adjudicate uncertainties before locking scenes/labels.json.")
