"""Recover full-band *development* recordings without opening release holdout audio.

FSD originals already exist in the ignored cache. Optional --beds retrieves the
same licensed development works/cuts as the previous 16 kHz roster, decoding at
48 kHz. Source allocation depends only on previously committed metadata.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import wave
import urllib.request

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "fixtures/selective-context-dev"
CACHE = ROOT / "work/context-fullband"
ROSTER = ROOT / "eval/selective/gunshot-training.json"
REV = "ccf1acaff12f3f4a4c10052dddafbb6d22152c9b"


def read(path):
    return json.loads(path.read_text("utf8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relative(path):
    return path.relative_to(ROOT).as_posix()


def wave_info(path):
    with wave.open(str(path)) as f:
        channels, width, rate, frames, _, _ = f.getparams()
        raw = f.readframes(frames)
    assert width == 2, (path, width)
    data = np.frombuffer(raw, "<i2").astype(np.float64).reshape(-1, channels).mean(axis=1)
    # Whole-recording Welch-style fixed 2048-point spectra; no model or event scores.
    usable = len(data) // 2048 * 2048
    if usable:
        spectrum = np.fft.rfft(data[:usable].reshape(-1, 2048) * np.hanning(2048), axis=1)
        powers = np.sum(np.abs(spectrum)**2, axis=0)
        frequencies = np.fft.rfftfreq(2048, 1/rate)
        high = float(powers[frequencies > 8000].sum() / max(1, powers.sum()))
    else:
        high = 0.0
    return dict(sampleRate=rate, channels=channels, frames=frames,
                durationSeconds=frames/rate, energyShareAbove8kHz=high)


def source_metadata():
    return {(split, r["file"]): r for split in ("dev", "r4-dev")
            for r in read(ROOT / f"fixtures/{split}/sources.json")}


def blocked_sources():
    # Read IDs only. No waveform, score or outcome from these partitions is opened.
    blocked = set()
    for rel in ("fixtures/r3-holdout/sources.json", "fixtures/r4-holdout/sources.json",
                "fixtures/r5-holdout/positives/sources.json", "fixtures/r5-holdout/scenes/sources.json",
                "fixtures/r5-dev/positives/sources.json", "fixtures/r5-supplement/all-sources.json",
                "fixtures/r5-supplement-mix/sources.json"):
        path = ROOT / rel
        if path.exists():
            for row in read(path):
                blocked.update(row.get(k) for k in ("source", "bedSource") if row.get(k))
    text = (ROOT / "fixtures/SOURCES.md").read_text("utf8").split("## Development split")[0]
    blocked.update("https://freesound.org/s/" + n + "/" for n in re.findall(r"freesound\.org/s/(\d+)/", text))
    return blocked


def original_fsd(row, meta):
    ident = re.search(r"/s/(\d+)/", row["source"]).group(1)
    old = row["file"]
    is_original_dev = old.startswith("fixtures/dev/")
    path = ROOT / (f"tools/eval/.cache/dev/{ident}.wav" if is_original_dev else
                   f"tools/eval/.cache/r4/original-{ident}.wav")
    assert path.exists(), path
    digest = sha(path)
    if meta.get("originalSha256"):
        assert digest == meta["originalSha256"], path
    dataset_path = meta.get("datasetPath", f"clips/dev/{ident}.wav")
    return dict(row, originalFile=relative(path), originalSha256=digest,
                download=f"https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/{REV}/{dataset_path}",
                sourceSelection="same previously committed development source",
                originalInfo=wave_info(path), originalStartSeconds=0,
                originalEndSeconds=wave_info(path)["durationSeconds"])


def restore_bed(row, meta, acquire):
    filename = Path(row["file"]).name
    match = re.search(r"excerpt (\d+)–(\d+) s", meta["edits"])
    assert match, meta
    start, end = map(int, match.groups())
    path = CACHE / filename
    url = meta.get("media")
    if not url:
        key = next(k for k in ("chopin", "pakistan", "hong-kong") if k in filename)
        pages = read(ROOT / f"tools/eval/.cache/dev/commons-{key}.json")["query"]["pages"]
        page = next(iter(pages.values()))
        info = page["imageinfo"][0]
        assert info["sha1"] == meta["originalSha1"]
        url = info["url"]
        if row["title"].endswith(".webm"):
            url = next(d["src"] for d in page["videoinfo"][0]["derivatives"]
                       if d.get("transcodekey") == "240p.vp9.webm")
    ready = path.exists() and path.stat().st_size > 100
    if ready:
        ready = abs(wave_info(path)["durationSeconds"] - (end-start)) < .02
    if not ready and acquire:
        CACHE.mkdir(parents=True, exist_ok=True)
        cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-threads", "1",
               "-user_agent", "SelectiveHush-local-development/1.0",
               "-i", url, "-ss", str(start), "-t", str(end-start), "-map", "0:a:0", "-ar", "48000", "-ac", "1",
               "-c:a", "pcm_s16le", "-y", str(path)]
        subprocess.run(cmd, check=True, timeout=180)
    if not ready and not acquire:
        fallback = ROOT / row["file"]
        return dict(row, originalFile=row["file"], originalSha256=sha(fallback),
                    originalInfo=wave_info(fallback), fullbandFallback=True,
                    acquisitionError="Wikimedia HTTP 429; further requests stopped",
                    download=url, originalStartSeconds=0, originalEndSeconds=(end-start),
                    sourceExcerptSeconds=[start, end])
    info = wave_info(path)
    assert abs(info["durationSeconds"] - (end-start)) < .02, path
    return dict(row, originalFile=relative(path), originalSha256=sha(path),
                originalInfo=info, download=url, originalStartSeconds=0,
                originalEndSeconds=end-start, sourceExcerptSeconds=[start, end],
                sourceOriginalSha1=meta["originalSha1"],
                sourceSelection="same licensed development work and exact excerpt, decoded at 48 kHz")


def supplemental_beds(acquire):
    """New sources selected by public tags and source identity, before model use."""
    path = DEST / "supplement-plan.json"
    if path.exists():
        plan = read(path)
    else:
        # Independent final QA roster reserved by the evaluation owner before
        # this supplement was selected. Keep both recording and author separated.
        authors = {"serøutōnin//deprivəd", "serøutōnin--deprivəd", "nathanchurchyard", "grayjoy",
                   "claywh", "nicstage", "thatjeffcarter"}
        ids = {"855654", "519623", "210102", "811927", "67307", "330847"}
        # Metadata only. Do not inspect per-file outcomes or audio from release partitions.
        for p in (ROOT / "fixtures").rglob("*.json"):
            if "selective-context-dev" in p.parts:
                continue
            obj = read(p)
            def visit(o):
                if isinstance(o, dict):
                    authors.update(str(o[k]).casefold() for k in ("author", "uploader", "bedAuthor") if o.get(k))
                    for value in o.values():
                        if isinstance(value, str):
                            ids.update(re.findall(r"freesound\.org/(?:s/|people/[^/]+/sounds/)(\d+)", value))
                        elif isinstance(value, (dict, list)):
                            visit(value)
                elif isinstance(o, list):
                    for value in o:
                        visit(value)
            visit(obj)
        info = read(ROOT / "tools/eval/.cache/dev/info.json")
        tags = list(csv.DictReader((ROOT / "tools/eval/.cache/dev/collection.csv").read_text("utf8").splitlines()))
        prohibited = {"Gunshot_and_gunfire", "Explosion", "Boom", "Screaming", "Shatter", "Bark", "Yell",
                      "Baby_cry_and_infant_cry", "Siren", "Chewing_and_mastication"}
        roles = {"conversation": {"Conversation", "Speech"},
                 "music": {"Piano", "Acoustic_guitar", "Electric_guitar", "Synthesizer", "Organ"}}
        plan = []
        selected_authors = set()
        for role, wanted in roles.items():
            candidates = []
            for row in tags:
                ident = row["fname"]
                labels = set(row["labels"].split(","))
                meta = info[ident]
                if ident in ids or meta["uploader"].casefold() in authors | selected_authors:
                    continue
                if not wanted & labels or labels & prohibited:
                    continue
                if not ("/by/" in meta["license"] or "/zero/" in meta["license"]):
                    continue
                rank = hashlib.sha256(("context-fullband-beds-v1:"+role+":"+ident).encode()).digest()
                candidates.append((rank, ident, meta, labels))
            n = 0
            for _, ident, meta, labels in sorted(candidates):
                if meta["uploader"].casefold() in selected_authors:
                    continue
                selected_authors.add(meta["uploader"].casefold())
                plan.append(dict(id=ident, role=role, source="https://freesound.org/s/"+ident+"/",
                                 author=meta["uploader"], title=meta["title"], license=meta["license"],
                                 sourceLabels=sorted(labels), candidateOrder=n))
                n += 1
                if n == 16:
                    break
            assert n == 16, (role, n)
        DEST.mkdir(parents=True, exist_ok=True)
        # The registered Windows metadata uses CRLF; preserve its hash on every OS.
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2)+"\n", "utf8", newline="\r\n")
    result = []
    counts = {"conversation": 0, "music": 0}
    for item in plan:
        role = item["role"]
        if counts[role] == 8:
            continue
        path = CACHE / ("fsd-new-bed-"+item["id"]+".wav")
        url = f"https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/{REV}/clips/dev/{item['id']}.wav"
        if not path.exists() and acquire:
            CACHE.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "SelectiveHush-local-development/1.0"}), timeout=60) as response:
                path.write_bytes(response.read())
        if not path.exists():
            continue
        details = wave_info(path)
        if details["durationSeconds"] < 4:
            continue
        part = "validation" if counts[role] in ((2, 5) if role == "conversation" else (2, 6)) else "train"
        counts[role] += 1
        result.append(dict(item, kind="bed", file=relative(path), sha256=sha(path),
                           partition=part, originalFile=relative(path), originalSha256=sha(path),
                           originalInfo=details, originalStartSeconds=0,
                           originalEndSeconds=details["durationSeconds"], start=0,
                           end=details["durationSeconds"]*1000, download=url,
                           sourceSelection="new development author; public labels; duration >= 4 s; no model output"))
    if acquire:
        assert counts == {"conversation": 6, "music": 8}, counts
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--beds", action="store_true")
    parser.add_argument("--supplement", action="store_true")
    args = parser.parse_args()
    original = read(ROSTER)["sources"]
    excluded = [r for r in original if r["author"].casefold() == "bredanu"]
    # Recorded-author metadata audit found two old validation bed excerpts by
    # the same contributor as a different protected r5 scene. No protected audio
    # was opened. Remove these before fitting/validation to strengthen isolation.
    original = [r for r in original if r["author"].casefold() != "bredanu"]
    metadata = source_metadata()
    author_partition = {r["author"].casefold(): r["partition"] for r in original}
    assert len({r["author"] for r in original if r["partition"] == "train"} &
               {r["author"] for r in original if r["partition"] == "validation"}) == 0
    blocked = blocked_sources()
    rows = []
    for row in original:
        assert row["source"] not in blocked, row["source"]
        split, filename = row["file"].split("/", 2)[1:]
        meta = metadata[(split, filename)]
        if row["kind"] == "bed":
            rows.append(restore_bed(row, meta, args.beds))
        else:
            rows.append(original_fsd(row, meta))
    explosions = [(split, meta) for (split, _), meta in metadata.items() if meta["label"] == "explosion"]
    new_authors = sorted({r["author"].casefold() for _, r in explosions} - set(author_partition),
                         key=lambda a: hashlib.sha256(("context-explosion-v1." + a).encode()).digest())
    validation = set(new_authors[:max(1, round(len(new_authors)*.20))])
    for split, meta in explosions:
        assert meta["source"] not in blocked, meta["source"]
        assert "/by/" in meta["license"] or "/zero/" in meta["license"]
        part = author_partition.get(meta["author"].casefold(),
                                    "validation" if meta["author"].casefold() in validation else "train")
        row = dict(kind="explosion", file=f"fixtures/{split}/{meta['file']}", sha256=meta["sha256"],
                   source=meta["source"], author=meta["author"], title=meta["title"], license=meta["license"],
                   partition=part, start=meta["onsetMs"], end=meta["offsetMs"])
        rows.append(original_fsd(row, meta))
    rows.extend(supplemental_beds(args.supplement))
    assert not ({r["author"].casefold() for r in rows if r["partition"] == "train"} &
                {r["author"].casefold() for r in rows if r["partition"] == "validation"})
    DEST.mkdir(parents=True, exist_ok=True)
    counts = {p: {k: sum(r["partition"] == p and r["kind"] == k for r in rows)
                  for k in ("shot", "bed", "distractor", "explosion")} for p in ("train", "validation")}
    doc = dict(protocol="Fullband restoration of prior development; author-disjoint validation; no model-based source selection",
               createdKst="2026-11-11", previousRosterSha256=sha(ROSTER), counts=counts,
               protectedAudioOpened=0,
               excludedPriorSources=[dict(r, exclusion="Same recorded author as a different protected r5 scene; metadata-only veto before fitting") for r in excluded],
               sources=rows)
    (DEST / "sources.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2)+"\n", "utf8", newline="\r\n")
    lines = ["# Fullband gunshot development sources", "",
             "Prepared 2026-11-11 KST. Only earlier development sources are restored at their original bandwidth. "
             "The 29 gunfire recordings, 160 other-class distractors and 14 retained bed excerpts keep their previous author split. "
             "Two old validation bed excerpts by BredaNu are excluded because metadata identifies that contributor "
             "on a different protected r5 scene. The initial 249-row roster was withdrawn before fitting; "
             "the final 247-row roster records both exclusions. No protected audio or outputs were consulted. "
             "Thirty earlier development explosion recordings are additional protected-background hard negatives; "
             "their authors follow existing partitions or a deterministic 20% author validation allocation. "
             "Source allocation used metadata only. No release holdout waveform or output was opened. "
             "The model may synthesize related aftermath from these source components, but unrelated explosions remain background.", "",
             "FSD50K metadata and 44.1 kHz WAVs: [pinned data mirror](https://huggingface.co/datasets/Fhrozen/FSD50k/tree/"+REV+"). "
             "Original per-recording licenses apply. Existing source audio is in ignored local caches. "
             "Wikimedia returned HTTP 429 when restoring the fullband beds, so further requests were stopped. "
             "The 14 retained existing 16 kHz bed excerpts remain explicit fallbacks. "
             "Fourteen new FSD development speech/music sources supply additional native 44.1 kHz background examples; "
             "they were selected by public labels, source/author exclusion and duration >= 4 s before any model output. "
             "The fixed candidate order is in supplement-plan.json; four speech and six music works train, "
             "and two per type validate. Of the sixteen speech candidates, six met the four-second duration minimum. "
             "Only model parameters, never these recordings, belong in the extension.", "",
             "`sources.json` includes local path, SHA-256, native rate, source URL, license, partition, and measured "
             "spectral energy share above 8 kHz. A high sample rate alone does not guarantee meaningful high-band content.", "",
             "| Role / split | Source / author | License | Local original or excerpt | SHA-256 |", "|---|---|---|---|---|"]
    for r in rows:
        title = r["title"].replace("|", " ").replace("\n", " ").replace("[", "(").replace("]", ")")
        lines.append(f"| {r['kind']} / {r['partition']} | [{title}]({r['source']}) · {r['author']} | [{r['license']}]({r['license']}) | {r.get('originalFile') or 'acquisition pending'} | {r.get('originalSha256', 'pending')} |")
    (DEST / "SOURCES.md").write_text("\n".join(lines)+"\n", "utf8")
    print(json.dumps(dict(counts=counts, available=sum(bool(r.get("originalFile")) for r in rows), total=len(rows)), indent=2))


if __name__ == "__main__":
    main()
