"""Prepare 24 minutes of natural-recording development negatives from 12 separate source works."""
import json
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
from prepare_dev import CACHE, RATE, write_wav
from prepare_fixtures import fetch

# Fixed using source descriptions and duration only, before running a model.
# Two disjoint 60-second excerpts per work. Preserve source-level attribution.
WORKS = [
    ("talk", "lila", "Lila Tretikov Signpost interview 24 June 2014.ogg", "Tony1", (30, 150)),
    ("talk", "strategy", "WP 72 - Wikimedia 2030, a strategy interview.mp3", "Jan Ainali", (60, 190)),
    ("music", "gamba", "CELLO LIVE PERFORMANCES JOHN MICHEL-J S Bach Gamba Sonata in g 1st mvt.ogg", "Johann Sebastian Bach; John Michel, cello (full recording credits on source page)", (25, 150)),
    ("music", "chopin", "Frederic Chopin Piano Sonata No.2 in B flat minor Op35 - I Grave Doppio Movimento.ogg", "Frédéric Chopin; Musopen recording (full recording credits on source page)", (30, 165)),
    ("vlog", "pakistan", "FUNNIEST Pakistani Village Life Experience.webm", "Peace Travels", (40, 170)),
    ("vlog", "wikiindaba", "Vlog WikiIndaba 2024, by Habib Mhenni.webm", "Habib M'henni", (30, 150)),
    ("lecture", "hong-kong", "Keynote from the Wikimedia Foundation Executive Director - Wikimania 2013 Hong Kong.webm", "Wikimedia Hong Kong", (80, 230)),
    ("lecture", "stockholm", "Wikimania 2019 Keynote address – Michael Peter Edson.webm", "Sveriges Utbildningsradio; Michael Peter Edson", (150, 280)),
    ("game", "kart", "SuperTuxKart 2.x GP with 24% handicap and road tracks (open source Mario Kart-like Linux game).webm", "kimden STK; SuperTuxKart contributors", (90, 210)),
    ("game", "minetest", "Minetest 5.6.1 2022.12.27 - 18.35.07.05, erste 8 Minuten, Teil 1 von 2.webm", "PantheraLeo1359531; Perttu Ahola and The Minetest Team", (60, 175)),
    ("korean-talk", "hanbid", "WIKITONGUES- Hanbid speaking Korean.webm", "Wikitongues, Teddy Nee; Hanbid", (10, 82)),
    ("korean-talk", "kwiki", "사용자 발표3 - 학생 사용자로서의 한국어 위키백과 경험 공유.webm", "Whitetiger0423; Wikimedia Korea", (45, 175)),
]
SECONDS = 60


def source_info(title, key):
    args = dict(action="query", format="json", prop="imageinfo|videoinfo", iiprop="url|extmetadata|sha1",
                viprop="derivatives", titles="File:"+title)
    path = fetch("https://commons.wikimedia.org/w/api.php?"+urlencode(args), CACHE/("commons-"+key+".json"))
    page = next(iter(json.loads(path.read_text("utf8"))["query"]["pages"].values()))
    info = page["imageinfo"][0]
    lic = info["extmetadata"]["LicenseUrl"]["value"]
    if not lic.startswith(("https://creativecommons.org/", "http://creativecommons.org/")):
        raise RuntimeError(f"Review source license for {key}: {lic}")
    media_url = info["url"]
    if title.endswith(".webm"):
        variants = page["videoinfo"][0]["derivatives"]
        media_url = next(d["src"] for d in variants if d.get("transcodekey") == "240p.vp9.webm")
    return info["descriptionurl"], lic, media_url, info["sha1"]


def source_pcm(url, key, needed):
    path = CACHE/(key+".s16")
    target_bytes = needed*RATE*2
    if path.exists() and path.stat().st_size == target_bytes:
        return np.fromfile(path, dtype="<i2")
    tmp = path.with_suffix(".part")
    cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error", "-threads", "1", "-i", "pipe:0", "-map", "0:a:0",
           "-t", str(needed+1), "-ar", str(RATE), "-ac", "1", "-f", "s16le", str(tmp)]
    req = Request(url, headers={"User-Agent":"SelectiveHush-local-evaluation/1.0"})
    with urlopen(req,timeout=75) as source, subprocess.Popen(cmd, stdin=subprocess.PIPE) as decoder:
        try:
            while chunk := source.read(256*1024):
                decoder.stdin.write(chunk)
        except BrokenPipeError:
            pass  # The requested prefix has finished decoding.
        finally:
            try:
                decoder.stdin.close()
            except BrokenPipeError:
                pass
        if decoder.wait():
            raise RuntimeError("Audio decoding failed for "+key)
    if tmp.stat().st_size < target_bytes:
        raise RuntimeError(f"Source too short: {key} ({tmp.stat().st_size} of {target_bytes} bytes)")
    with tmp.open("r+b") as f:
        f.truncate(target_bytes)
    tmp.replace(path)
    return np.fromfile(path, dtype="<i2")


def one(work):
    group, key, title, author, starts = work
    page, lic, url, original_hash = source_info(title,key)
    pcm = source_pcm(url,key, max(starts)+SECONDS)
    rows = []
    for start in starts:
        samples = pcm[start*RATE:(start+SECONDS)*RATE]
        if not np.any(samples):
            raise ValueError("All-zero source excerpt: "+key+" @ "+str(start))
        row = write_wav(group,f"{key}-{start}",samples,0,SECONDS*1000,page,author,title,lic,
                        f"excerpt {start}–{start+SECONDS} s; 16 kHz mono PCM; same license")
        row["originalSha1"] = original_hash
        rows.append(row)
    return rows


def negatives():
    rows = []
    for work in WORKS:
        for attempt in range(5):
            try:
                rows.extend(one(work))
                print("Prepared", work[1], flush=True)
                break
            except HTTPError as error:
                if error.code not in (429, 502, 503, 504) or attempt == 4:
                    raise
                retry_seconds = error.headers.get("Retry-After", "")
                delay = max(int(retry_seconds) if retry_seconds.isdigit() else 30, 15 * (attempt + 1))
                print(f"{work[1]}: HTTP {error.code}; retry after {delay} s", flush=True)
                time.sleep(delay)
    assert len(rows) == 24 and sum(r["samples"] for r in rows) == RATE*24*60
    return rows
