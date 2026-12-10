"""Acquire the two r4 negative partitions by work metadata. No model dependencies.

From the repository root: python tools/eval/prepare_r4_negatives.py dev
Then replace dev with holdout. Published selections pin exact work/file revision,
download URL, authors and license. The fixed cuts are independent of both audio
content and scores. FFmpeg only decodes mono PCM for these local fixtures.
"""
import argparse
from hashlib import sha256
from html import unescape
import gzip
import io
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import wave

from prepare_fixtures import RATE

# Two different natural works per genre in each split; each 200 s of negatives.
# Selection uses title, work identity, duration, audio track and free license.
# Game selection favors noncombat activities to avoid deliberate target sounds.
WORKS = {
    "dev": [
        ("talk", "nightingale", "Wissenschaft für Alle Nicht-Podcast Interview Forschungsfall Nachtigall.ogg"),
        ("talk", "open-speaks", "OpenSpeaks - Podcast 2 - Joel Aldor about the Philippine Heritage Map project.wav"),
        ("music", "brahms", "Brahms - Symphony No. 3 in F major, Op. 90 - II. Andante (Musopen Symphony).flac"),
        ("music", "kutchi", "Kutchi Folk Song.wav"),
        ("vlog", "election", "VLOG SP - GRVK2018.webm"),
        ("vlog", "ombudsman", "VLOG -11 Bij de kinderombudsvrouw .webm"),
        ("lecture", "blender", "Keynote - Blender Conference 2022.webm"),
        ("lecture", "soil", "2020 Soil Health Conference Keynote Speaker- Tom Cannon, Blackwell, OK.webm"),
        ("game", "fez", "FEZ trial gameplay HD.webm"),
        ("game", "village", "4K-Gameplayausschnitt von 0 A.D. Alpha 26 Dorfaufbau 20221001.webm"),
        ("korean-talk", "collaboration", "위키백과 리터러시 교육 4차시 5 - 서로 협력하기.webm"),
        ("korean-talk", "theatre", "(인터뷰) 대학로 연극 끝에서 끝까지.webm"),
    ],
    "holdout": [
        ("talk", "ethics", "Podcast Questões Éticas na Pesquisa em Enfermagem - Entrevista Dra. Aline Domingues.wav"),
        ("talk", "preservation", "Preservapedia Podcast Michael Holleran and Josh Conrad.flac"),
        ("music", "beethoven", "Beethoven - Piano Sonata No. 28 in A Major, Op. 101 - II. Lebhaft. Marschmäßig.ogg"),
        ("music", "celtic", "Vindsvept - The Bridge to the Unseen (Celtic-Folk Music).opus"),
        ("vlog", "turkey", "VLOG TURKEY -- НАШ ОТЕЛЬ - ЭКСКУРСИИ.webm"),
        ("vlog", "sport-day", "학년 1등!!!!!해버린 체육대회 브이로그 vlog!!!!!!!.webm"),
        ("lecture", "knowledge", "Wikimania 2011 - Keynote speech by Yochai Benkler.ogv"),
        ("lecture", "glam", "Keynote - Daniela Serra — GLAM Wiki Conference 2025.webm"),
        ("game", "contraption", "Fantastic Contraption raw gameplay highlights.webm"),
        ("game", "labyrinth", "Labyrinth Minetest 5.6.1 Labyrinth classic hard 2023.01.01 - 12.48.33.03.webm"),
        ("korean-talk", "football-profile", "기성용 프로필 촬영 비하인드 인터뷰.webm"),
        ("korean-talk", "seoul", "WikiConference Seoul 2020 Keynote 1.webm"),
    ],
}
STARTS = (10, 115)
SECONDS = 100
CACHE = Path("tools/eval/.cache/r4-negative")
AGENT = "SelectiveHushFixtureBuild/1.0 (Commons benchmark source attribution)"
MEDIA_BYTES_PER_SECOND = 900_000


def read_json(path):
    return json.loads(path.read_text("utf8"))


def save(path, value):
    data = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def open_url(url, metadata=False):
    headers = {"User-Agent": AGENT}
    if metadata:
        headers["Accept-Encoding"] = "gzip"
    for attempt in range(8):
        try:
            return urlopen(Request(url, headers=headers), timeout=80)
        except HTTPError as exc:
            if exc.code not in (429, 502, 503, 504) or attempt == 7:
                raise
            retry = exc.headers.get("Retry-After", "")
            pause = max(int(retry) if retry.isdigit() else 10, 8 * (attempt + 1))
            print(f"HTTP {exc.code}, retry in {pause} seconds", flush=True)
            time.sleep(pause)


def plain(text):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", text)).split())


def select(split):
    works = WORKS[split]
    # One request for all twelve metadata records, including file-page credits.
    titles = "|".join("File:" + title for _, _, title in works)
    query = dict(action="query", format="json", prop="imageinfo|videoinfo",
                 iiprop="url|extmetadata|sha1", viprop="derivatives|size", titles=titles)
    cache = CACHE / (sha256(titles.encode()).hexdigest() + ".json")
    if not cache.exists():
        with open_url("https://commons.wikimedia.org/w/api.php?" + urlencode(query), metadata=True) as response:
            raw = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            save(cache, json.loads(raw))
    response = read_json(cache)["query"]
    normalized = {v["from"]: v["to"] for v in response.get("normalized", [])}
    pages = {p["title"]: p for p in response["pages"].values()}
    records = []
    for genre, key, title in works:
        target = "File:" + title
        page = pages[normalized.get(target, target)]
        image = page["imageinfo"][0]
        video = page["videoinfo"][0]
        meta = image["extmetadata"]
        artist = plain(meta.get("Artist", {}).get("value", ""))
        license_url = plain(meta.get("LicenseUrl", {}).get("value", ""))
        short = plain(meta.get("LicenseShortName", {}).get("value", ""))
        if not license_url and short in ("Public domain", "PDM-owner"):
            license_url = "https://creativecommons.org/publicdomain/mark/1.0/"
        if not re.fullmatch(r"https?://creativecommons\.org/(?:licenses/by(?:-sa)?|publicdomain/(?:zero|mark))/[0-9.]+(?:/[A-Za-z-]+)?/?", license_url):
            raise ValueError(f"Unrecognized freely licensed work: {key} {license_url} {short}")
        if not artist or video.get("duration", 0) < max(STARTS) + SECONDS:
            raise ValueError(f"Missing credit or short work: {key}")
        variants = {v["transcodekey"]: v["src"] for v in video.get("derivatives", [])
                    if v.get("transcodekey") and v.get("src")}
        media = variants.get("opus") or variants.get("ogg") or variants.get("240p.vp9.webm") or image["url"]
        records.append(dict(key=key, group=genre, title=page["title"][5:], author=artist,
                            source=image["descriptionurl"], license=license_url, originalSha1=image["sha1"],
                            durationSec=video["duration"], media=media))
    return records


def audio_prefix(record):
    """Decode a bounded prefix only. A named pipe closes when FFmpeg reaches -t."""
    size = (max(STARTS) + SECONDS) * RATE * 2
    pcm = CACHE / (record["key"] + "-" + record["originalSha1"] + ".s16")
    if pcm.is_file() and pcm.stat().st_size == size:
        return pcm.read_bytes()
    tmp = pcm.with_suffix(".part")
    cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error", "-threads", "1", "-i", "pipe:0",
           "-map", "0:a:0", "-t", str(max(STARTS) + SECONDS + 1), "-ar", str(RATE),
           "-ac", "1", "-f", "s16le", str(tmp)]
    with open_url(record["media"]) as src, subprocess.Popen(cmd, stdin=subprocess.PIPE) as ff:
        started = time.monotonic()
        received = 0
        try:
            while chunk := src.read(262144):
                received += len(chunk)
                time.sleep(max(0, started + received / MEDIA_BYTES_PER_SECOND - time.monotonic()))
                ff.stdin.write(chunk)
        except OSError as exc:
            if exc.errno not in (22, 32):
                raise
        finally:
            try:
                ff.stdin.close()
            except OSError as exc:
                if exc.errno not in (22, 32):
                    raise
        if ff.wait():
            raise ValueError("No decodable audio: " + record["key"])
    if tmp.stat().st_size < size:
        raise ValueError("Short decoded stream: " + record["key"])
    with tmp.open("r+b") as f:
        f.truncate(size)
    tmp.replace(pcm)
    return pcm.read_bytes()


def original_url(record):
    for cache in CACHE.glob("*.json"):
        for page in read_json(cache).get("query", {}).get("pages", {}).values():
            info = page.get("imageinfo", [{}])[0]
            if info.get("sha1") == record["originalSha1"]:
                return info["url"]
    raise ValueError("Missing original URL for " + record["key"])


def prepare(root, record):
    # A Wikimedia video derivative can omit its source's audio stream.
    media = record["media"]
    route = CACHE / (record["key"] + "-" + record["originalSha1"] + ".media")
    if route.exists():
        media = route.read_text("utf8")
    try:
        pcm = audio_prefix(dict(record, media=media))
    except ValueError:
        alternate = original_url(record)
        if media == alternate:
            raise
        print("Using original of same work for", record["key"], flush=True)
        media = alternate
        pcm = audio_prefix(dict(record, media=media))
    route.write_text(media, encoding="utf8")
    rows = []
    for start in STARTS:
        piece = pcm[start*RATE*2:(start+SECONDS)*RATE*2]
        if len(piece) != SECONDS*RATE*2 or not any(piece):
            raise ValueError(f"Empty or short PCM for {record['key']} at {start}s")
        result = io.BytesIO()
        with wave.open(result, "wb") as f:
            f.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            f.writeframes(piece)
        data = result.getvalue()
        name = f"audio/negative-{record['group']}-{record['key']}-{start}.wav"
        target = root / name
        if target.exists():
            if sha256(target.read_bytes()).digest() != sha256(data).digest():
                raise ValueError("Existing fixture bytes differ: " + name)
        else:
            tmp = target.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(target)
        row = {k:record[k] for k in ("group", "title", "author", "source", "license", "originalSha1")}
        row.update(file=name, label="negative", onsetMs=0, offsetMs=SECONDS*1000, media=media,
                   samples=SECONDS*RATE, sourceStartSec=start, sha256=sha256(data).hexdigest(),
                   edits=f"excerpt {start}–{start+SECONDS} s, mono 16 kHz PCM; same license")
        rows.append(row)
    print("Prepared", record["key"], flush=True)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("split", choices=WORKS)
    p.add_argument("--plan-only", action="store_true")
    args = p.parse_args()
    root = Path("fixtures/r4-" + args.split)
    CACHE.mkdir(parents=True, exist_ok=True)
    (root / "audio").mkdir(parents=True, exist_ok=True)
    plan = root / "negative-selection.json"
    records = select(args.split)
    if plan.exists() and read_json(plan) != records:
        raise ValueError("Selection diverged from pinned metadata; check revisions")
    older = []
    for prior in ("fixtures/dev/sources.json", "fixtures/r3-holdout/sources.json"):
        older.extend(read_json(Path(prior)))
    opposite = Path("fixtures/r4-" + ("holdout" if args.split == "dev" else "dev")) / "negative-selection.json"
    if opposite.exists():
        older.extend(read_json(opposite))
    for key in ("originalSha1", "source"):
        current = {r[key] for r in records}
        if len(current) != 12 or current & {r.get(key) for r in older}:
            raise ValueError("Duplicate or previously used work: " + key)
    # R1/r2 test credits predate machine-readable source manifests.
    historic = Path("fixtures/SOURCES.md").read_text("utf8").split("## R3 independent holdout")[0]
    if any(r["source"] in historic or r["title"] in historic for r in records):
        raise ValueError("Source in historical test/dev credits")
    save(plan, records)
    if args.plan_only:
        return
    # Run splits sequentially (see module instructions). Stay below the public
    # Wikimedia media bandwidth and concurrency limits, including while retrying.
    rows = [r for record in records for r in prepare(root, record)]
    if len({r["sha256"] for r in rows}) != 24:
        raise ValueError("Unexpected duplicate fixture")
    manifest = root / "negative-sources.json"
    if manifest.exists() and read_json(manifest) != rows:
        raise ValueError("Result differs from pinned negative fixture manifest")
    save(manifest, rows)


if __name__ == "__main__":
    main()
