"""Metadata-selected natural negative sources. Two fixed 60 s excerpts per work."""
from html import unescape
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import numpy as np
from prepare_r3 import CACHE, ROOT, RATE, read_json, write_json, save_audio
from prepare_fixtures import fetch

# Chosen by source metadata only; input identities and fixed ranges precede scoring.
WORKS = [
    ("talk","weekly","Wikipedia Weekly Episode 35 Secretly Famous Interview with Adrianne Wadewitz.ogg"),
    ("talk","radio","Podcast juan carlos restrepo.ogg"),
    ("music","spring","The Modena Chamber Orchestra - Vivaldi's Spring, RV 269 - I. Allegro.ogg"),
    ("music","coriolan","Beethoven - Coriolan Overture, Op. 62 (Musopen Symphony).flac"),
    ("vlog","beach","Beach Day with Blaire White.webm"),
    ("vlog","review","¿El Todo Incluido MÁS BARATO- - Occidental Costa Cancún REVIEW -hotel -travelvlog.webm"),
    ("lecture","archives","Archivist of the United States - Closing Keynote - Wikimania 2012 Washington DC.webm"),
    ("lecture","summit","2nd WikiWomen Summit - Keynote from Patricia Horillo, Wikiesfera - Wikimania 2024 in Katowice, Poland.webm"),
    ("game","city","Gameplay 0 A.D. Alpha 26 Athener im Ackerland 20221008 Teil 1 von 3.webm"),
    ("game","strategy","Diamond Trust of London Gameplay Nintendo DS.webm"),
    ("korean-talk","actor","(성우 인터뷰) 대원방송 7기 김보나 성우 인터뷰 마지막편!.webm"),
    ("korean-talk","literacy","위키백과 리터러시 교육 3차시 2 - 위키백과 편집 소개.webm"),
]


def plain(s):
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', s)).split())


def source_info(work):
    genre, key, title = work
    args=dict(action="query",format="json",prop="imageinfo|videoinfo",iiprop="url|extmetadata|sha1",
              viprop="derivatives|size",titles="File:"+title)
    info=read_json(fetch("https://commons.wikimedia.org/w/api.php?"+urlencode(args),CACHE/("meta-"+key+".json")))
    page=next(iter(info["query"]["pages"].values()))
    image=page["imageinfo"][0]
    vi=page["videoinfo"][0]
    ex=image["extmetadata"]
    field=lambda k:plain(ex.get(k,{}).get("value",""))
    lic=field("LicenseUrl") or field("LicenseShortName")
    if "creativecommons.org" not in lic and lic not in ("Public domain","PDM-owner"):
        raise ValueError(f"Review license {key}: {lic}")
    if lic in ("Public domain","PDM-owner"):
        lic="https://creativecommons.org/publicdomain/mark/1.0/"
    author=field("Artist")
    if not author:
        raise ValueError("Missing source author: "+key)
    if vi.get("duration",0)<140:
        raise ValueError(f"Too short: {key}")
    media=image["url"]
    # Public audio derivative first, 240p VP9 for video. Use original audio if needed.
    ds={r.get("transcodekey"):r["src"] for r in vi.get("derivatives",[]) if r.get("src")}
    if title.lower().endswith((".webm",".ogv",".mp4")):
        media=ds.get("opus") or ds.get("240p.vp9.webm") or ds.get("360p.vp9.webm") or media
    return dict(group=genre,key=key,title=title,source=image["descriptionurl"],media=media,
                originalSha1=image["sha1"],duration=vi["duration"],license=lic,author=author)


def audio_prefix(rec):
    key=rec["key"]
    path=CACHE/(key+"-"+rec["originalSha1"]+".s16")
    size=140*RATE*2
    if path.exists() and path.stat().st_size==size:
        return np.fromfile(path,dtype="<i2")
    tmp=path.with_suffix(".part")
    cmd=["ffmpeg","-nostdin","-y","-v","error","-threads","1","-i","pipe:0","-map","0:a:0",
         "-t","141","-ar",str(RATE),"-ac","1","-f","s16le",str(tmp)]
    req=Request(rec["media"],headers={"User-Agent":"SelectiveHush-local-evaluation/1.0"})
    with urlopen(req,timeout=75) as src, subprocess.Popen(cmd,stdin=subprocess.PIPE) as proc:
        try:
            while block:=src.read(262144):
                proc.stdin.write(block)
        except OSError as error:
            # FFmpeg can close its Windows pipe with EINVAL once the bounded prefix is complete.
            if error.errno not in (22, 32):
                raise
        finally:
            try:
                proc.stdin.close()
            except OSError as error:
                if error.errno not in (22, 32):
                    raise
        if proc.wait():
            raise RuntimeError("Audio decode failed: "+key)
    if tmp.stat().st_size < size:
        raise ValueError("Short decoded track: "+key)
    with tmp.open("r+b") as f:
        f.truncate(size)
    tmp.replace(path)
    return np.fromfile(path,dtype="<i2")


def negatives():
    fixed=[source_info(w) for w in WORKS]
    selection=ROOT/"negative-selection.json"
    if selection.exists() and read_json(selection)!=fixed:
        raise ValueError("Pinned Wikimedia metadata changed; review source revisions before proceeding")
    write_json(selection,fixed)
    rows=[]
    for rec in fixed:
        for attempt in range(5):
            try:
                pcm=audio_prefix(rec)
                break
            except HTTPError as exc:
                if exc.code not in (429, 502, 503, 504) or attempt == 4:
                    raise
                retry = exc.headers.get("Retry-After", "")
                pause = max(int(retry) if retry.isdigit() else 30, 15*(attempt+1))
                print(f"{rec['key']} HTTP {exc.code}, waiting {pause}s", flush=True)
                time.sleep(pause)
        for start in (15,80):
            piece=pcm[start*RATE:(start+60)*RATE]
            if not np.any(piece) or len(piece)!=60*RATE:
                raise ValueError("All-zero or short source excerpt: "+rec["key"])
            rows.append(save_audio(rec["group"],f"{rec['key']}-{start}",piece,0,60000,rec["source"],
                rec["title"],rec["author"],rec["license"],f"excerpt {start}–{start+60} s, 16 kHz mono PCM, same license",
                originalSha1=rec["originalSha1"],sourceStartSec=start))
        print("Prepared",rec["key"],flush=True)
    return rows


if __name__=="__main__":
    import json
    for item in WORKS:
        try:
            print(ascii(source_info(item)),flush=True)
        except Exception as e:
            print(item[1],repr(e),flush=True)
