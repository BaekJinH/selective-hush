"""Create an anonymous listening queue from independently licensed, natural works.

Run `python tools/eval/prepare_r5_scenes.py dev`, then `... holdout`. Rank comes
from the fixed lists, before listening. A skipped source must fail a technical,
license or overlap check. Existing manifests are pinned. This script never
annotates a sound or imports the deployed model.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlencode
from urllib.error import URLError
from urllib.request import urlopen
import wave

from prepare_r4_negatives import open_url, plain


CHOICES = {
    "dev": {
        "conversation": [
            "Podcast Ciência é Notícia.wav",
            "Preservapedia Podcast Jennifer Geigel Mikulay.flac",
            "The Culture Bum Podcast Episode 26- UK Emma Teaching ESL (IA TheCultureBumPodcastEpisode26UKEmmaTeachingESL).mp3",
            "Wikipedia Weekly Episode 120 (IA wikipedia-weekly-120).mp3",
            "Podcast1 LaDimensionHumanaEInternacionalDelMovimientoWikimedia.wav",
            "On the Left Podcast Episode 35 (IA OnTheLeftPodcastEpisode35).mp3",
        ],
        "game": [
            "Red Eclipse 1,5 Gameplay 2.webm",
            "Gigalomania - Gameplay (PC⧸UHD) (kgLUlxtxfh8).webm",
            "Glitch by Wuzzy (Minetest), Beginning 2023.01.29 - 12.00.21.02.webm",
            "Total War- PHARAOH - Suppiluliuma Gameplay Showcase.webm",
            "Gameplay 0 A.D. Alpha 26 Han in Tarimbecken 20221002 Teil 1 von 3.webm",
            "Train simulator Česká Třebová 4.4. 2019.webm",
        ],
        "vlog": [
            "AM FACUT ACIDENT IN SLOVENIA -( AUTO VLOG 03.webm",
            "VLOG D66 - GRVK2018.webm",
            "Vlog de Reformulação do verbete História Digital - parte 3.webm",
            "VLOG MADEIRA - 5 DIAS em 15 MINUTOS.webm",
            "Vlog 'O Dia a Dia' - Piquenique Hot.webm",
            "Vlog -21 de Lanciersprijs 2019.webm",
        ],
    },
    "holdout": {
        "conversation": [
            "Wissenschaft für Alle Nicht-Podcast Interview art.make.science.ogg",
            "Episode 39-Sung-Yoon Lee on North Korea and its Despotess -- podcast Revolution at Sea bonus episode (2023) by John Curtis Perry and with Sung-Yoon Lee.wav",
            "Visit El Paso Podcast Episode 12 - History Vault - First Thanksgiving on the El Paso Mission Trail.opus",
            "Podcast O Quebra de Xangô.wav",
            "Preservapedia Podcast, LSU professor Bruce Sharky.flac",
            "Wikipedia Weekly Episode 127 (IA wikipedia-weekly-127).mp3",
        ],
        "game": [
            "America's Army 3 Alley Gameplay.webm",
            "LYSFANGA THE TIME SHIFT WARRIOR - GAMEPLAY OVERVIEW.webm",
            "Labyrinth Minetest 5.6.1 Labyrinth cave hard 2023.01.06 - 12.34.16.05.webm",
            "Manguezais Minecraft – Construindo um mundo melhor.webm",
            "Total War- WARHAMMER III - The Changeling Gameplay Showcase.webm",
            "Gameplay 0 A.D. Alpha 26 Römer in den Alpinen Bergen 20221022 Teil 1 von 4.webm",
        ],
        "vlog": [
            "Slow Morning in SLOVENIA farm campsite & country breakfast. ASMR couple car camping quiet vlog.webm",
            "엪설 우주 대스타 고광민 VLOG(feat.신재원).webm",
            "Madeira- Garganta Funda & Funchal - Vlog 7 - World Wanderista.webm",
            "RAW Labor - Delivery Vlog - The Birth Of Isaac.webm",
            "Vlog -8 Zwarte Piet en Zeurende Volwassenen.webm",
            "VLOG CDA - GRVK2018.webm",
        ],
    },
}
STARTS = (5, 95, 185)
SECONDS = 80
RATE = 16000
# First six distinct creator records in the source-only SepiaSearch result for
# "vlog", CC BY/BY-SA, at least 270 seconds. Rank before listening by URL digest.
PEER_FALLBACK = [
    "https://share.tube/videos/watch/083388b4-e020-4e9b-8d74-88752c3ee868",
    "https://peertube.zalasur.media/videos/watch/5458889e-64c3-4bd7-bdc6-af337f64cdde",
    "https://dudelike.wtf/videos/watch/03a85857-ed57-4ebd-a95d-0559cde27020",
    "https://tube-action-educative.apps.education.fr/videos/watch/2013683f-379b-4857-b129-3bd16628ae31",
    "https://skeptikon.fr/videos/watch/49288dad-0dba-49f8-bf64-aaee8dbc164a",
    "https://spectra.video/videos/watch/b406c6cf-3966-4cd2-bc8d-3a507b251467",
]
CACHE = Path("work/r5-scene-source")
hashbytes = lambda data: hashlib.sha256(data).hexdigest()


def load(file):
    return json.loads(file.read_text("utf8"))


def write(file, obj):
    data = (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()
    if file.exists():
        if load(file) != obj:
            raise ValueError("Refusing to change pinned manifest: " + str(file))
    else:
        tmp = file.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(file)


def descriptions(titles):
    params = dict(action="query", format="json", prop="videoinfo|imageinfo",
                  viprop="derivatives|size|metadata", iiprop="url|sha1|extmetadata",
                  titles="|".join("File:"+title for title in titles))
    url = "https://commons.wikimedia.org/w/api.php?" + urlencode(params)
    file = CACHE / (hashbytes(url.encode()) + ".json")
    if not file.exists():
        with open_url(url, metadata=True) as response:
            raw = response.read()
            if response.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            write(file, json.loads(raw))
    return {p["title"][5:]:p for p in load(file)["query"]["pages"].values()}


def describe(page):
    if not page or not page.get("videoinfo"):
        raise ValueError("no media metadata")
    im, vi = page["imageinfo"][0], page["videoinfo"][0]
    ext = im["extmetadata"]
    author = plain(ext.get("Artist",{}).get("value",""))
    license_url = plain(ext.get("LicenseUrl",{}).get("value",""))
    if not license_url and ext.get("LicenseShortName",{}).get("value") in ("Public domain","PDM-owner"):
        license_url = "https://creativecommons.org/publicdomain/mark/1.0/"
    if not re.fullmatch(r"https?://creativecommons\.org/(?:licenses/by(?:-sa)?|publicdomain/(?:zero|mark))/[0-9.]+(?:/[A-Za-z-]+)?/?",license_url):
        raise ValueError("license outside CC BY, BY-SA, CC0, PDM: "+license_url)
    if not author or vi.get("duration",0)<max(STARTS)+SECONDS:
        raise ValueError("missing credit or under 265 s")
    fmt = {f["name"]:f["value"] for f in vi.get("metadata",[])}
    if fmt.get("fileformat") == "webm" and not fmt.get("audio"):
        raise ValueError("source stream table has video only")
    variants = {v.get("transcodekey"):v.get("src") for v in vi["derivatives"] if v.get("src")}
    media = next((variants[k] for k in ("opus","ogg","240p.vp9.webm","mp3") if k in variants),im["url"])
    return dict(title=page["title"][5:],author=author,source=im["descriptionurl"],license=license_url,
                originalSha1=im["sha1"],media=media,originalUrl=im["url"],durationSec=vi["duration"])


def decode(rec):
    n = (max(STARTS)+SECONDS)*RATE*2
    file = CACHE / (rec["originalSha1"]+".s16")
    if file.exists() and file.stat().st_size == n:
        return file.read_bytes()
    tmp = file.with_suffix(".part")
    for media in dict.fromkeys([rec["media"],rec["originalUrl"]]):
        with open_url(media) as src, subprocess.Popen(
            ["ffmpeg","-v","error","-nostdin","-y","-threads","1","-i","pipe:0","-map","0:a:0",
             "-t",str(max(STARTS)+SECONDS+1),"-ar",str(RATE),"-ac","1","-f","s16le",str(tmp)], stdin=subprocess.PIPE) as ff:
            began = time.monotonic()
            downloaded = 0
            try:
                while chunk:=src.read(262144):
                    downloaded += len(chunk)
                    time.sleep(max(0, began + downloaded / 900000 - time.monotonic()))
                    ff.stdin.write(chunk)
            except OSError as exc:
                if exc.errno not in (22,32):
                    raise
            finally:
                try: ff.stdin.close()
                except OSError as exc:
                    if exc.errno not in (22,32): raise
            if ff.wait() == 0 and tmp.stat().st_size >= n:
                with tmp.open("r+b") as f: f.truncate(n)
                tmp.replace(file)
                return file.read_bytes()
    raise ValueError("no decodable 265 s audio prefix from derivative or original")


def publisher_audio(rec, page):
    """Use the credited original upload of the *same* holdout vlog after the Commons 429."""
    import yt_dlp
    credit_html = page["imageinfo"][0]["extmetadata"]["Credit"]["value"]
    match = re.search(r'href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', credit_html)
    if not match:
        raise ValueError("no publisher upload tied to the Commons file")
    video_id = match.group(1)
    url = "<third-party-video-url-removed>"+video_id
    media = CACHE/(video_id+".publisher")
    metadata = media.with_suffix(".publisher.json")
    if not metadata.exists():
        options = dict(format="251/bestaudio[ext=webm]/bestaudio",
                       outtmpl=str(media), noplaylist=True, quiet=True, retries=1,
                       extractor_retries=0, socket_timeout=30, max_filesize=100_000_000)
        with yt_dlp.YoutubeDL(options) as source:
            try:
                info = source.extract_info(url, download=False)
            except yt_dlp.utils.DownloadError as error:
                raise ValueError("publisher metadata unavailable: "+str(error)) from error
            if (info["id"] != video_id or "creative commons attribution" not in (info.get("license") or "").lower()
                    or abs(info["duration"]-rec["durationSec"])>2):
                raise ValueError("original publisher license or duration mismatch")
            try:
                source.process_info(info)
            except yt_dlp.utils.DownloadError as error:
                raise ValueError("publisher media unavailable: "+str(error)) from error
        if not media.is_file():
            raise ValueError("original publisher audio was unavailable")
        pinned = dict(videoId=video_id,publisherUrl=url,publisherTitle=info["title"],
                      publisherCreator=info.get("channel") or info["uploader"],publisherLicense=info["license"],
                      publisherDurationSec=info["duration"],formatId=info["format_id"],
                      publisherMediaSha256=hashbytes(media.read_bytes()))
        write(metadata,pinned)
    pinned = load(metadata)
    if hashbytes(media.read_bytes()) != pinned["publisherMediaSha256"]:
        raise ValueError("Publisher audio bytes conflict with pinned SHA-256")
    # Source identity remains the common editorial work. Attribute this exact encoding to its publisher.
    rec.update(pinned,media=url,acquisition="Original publisher audio. Commons derivative returned HTTP 429, Retry-After 600 s on three spaced requests.")
    return subprocess.check_output(["ffmpeg","-v","error","-nostdin","-threads","1","-i",str(media),
        "-map","0:a:0","-t",str(max(STARTS)+SECONDS),"-ar",str(RATE),"-ac","1","-f","s16le","pipe:1"])


def peertube_source(url):
    video_id = url.rsplit("/",1)[1]
    api = url.replace("/videos/watch/","/api/v1/videos/")
    descriptor = CACHE/(video_id+".json")
    if not descriptor.exists():
        with urlopen(api,timeout=30) as source:
            write(descriptor,json.load(source))
    item = load(descriptor)
    license_id = item["licence"]["id"]
    if (item["uuid"]!=video_id or not item["downloadEnabled"] or license_id not in (1,2)
            or item["duration"]<max(STARTS)+SECONDS):
        raise ValueError("publisher license, identity, duration, or download permission failed")
    variants = item.get("files",[])+[f for s in item.get("streamingPlaylists",[]) for f in s.get("files",[])]
    choices = [v for v in variants if v.get("fileUrl") and 0<v.get("size",0)<=100_000_000]
    if not choices:
        raise ValueError("no finite downloadable publisher encoding under 100 MB")
    variant = min(choices,key=lambda v:v["size"])
    dest = CACHE/(video_id+".publisher")
    if not dest.exists():
        with urlopen(variant["fileUrl"],timeout=60) as source:
            data = source.read(variant["size"]+1)
        if len(data)!=variant["size"]:
            raise ValueError("publisher encoding length disagrees with inventory")
        dest.write_bytes(data)
    data=dest.read_bytes()
    if len(data)!=variant["size"]:
        raise ValueError("cached publisher encoding length mismatch")
    license_slug = "by" if license_id == 1 else "by-sa"
    return dict(title=item["name"],author=item["channel"]["displayName"]+" / "+item["account"]["displayName"],
        source=url,license=f"https://creativecommons.org/licenses/{license_slug}/4.0/",
        originalSha1=hashlib.sha1(data).hexdigest(),originalUrl=variant["fileUrl"],durationSec=item["duration"],
        media=url,publisherUrl=url,publisherLicense=item["licence"]["label"],licenseMetadataUrl=api,
        publisherMediaSha256=hashbytes(data),downloadEnabled=True,
        acquisition="Predeclared metadata-only PeerTube fallback after the six original publisher records yielded three viable works."),dest


def credit(root):
    rows=load(root/"sources.json")
    text=["# R5 natural scene audio credits", "",
          "Use the anonymous review queue for listening. These licensed-source credits reveal work identities.", "",
          "| Fixture | Genre | Source and recording credit | License | Original interval | WAV SHA-256 |",
          "|---|---|---|---|---|---|"]
    for r in rows:
        title=r["title"].replace("|","\\|")
        author=r["author"].replace("|","\\|")
        start=r["sourceStartSec"]
        publisher = f' · [original publisher audio]({r["publisherUrl"]})' if "publisherUrl" in r else ""
        text.append(f'| `{r["file"]}` | {r["genre"]} | [{title}]({r["source"]}) · {author}{publisher} | '
                    f'[{r["license"].split("creativecommons.org/")[-1]}]({r["license"]}) | '
                    f'{start}–{start+SECONDS} s, mono 16 kHz PCM | `{r["sha256"]}` |')
    (root/"SOURCES.md").write_text("\n".join(text)+"\n",encoding="utf8")


def audit(split):
    root = Path("fixtures/r5-"+split)/"scenes"
    rows = load(root/"sources.json")
    expected = [{k:r[k] for k in ("file","durationMs","sha256")} for r in rows]
    queue = root/"review-queue.json"
    if load(queue) != expected or len(rows) != 36:
        raise ValueError("Queue does not cover the 36 source excerpts")
    if {row["file"] for row in rows} != {p.relative_to(root).as_posix() for p in (root/"audio").glob("*.wav")}:
        raise ValueError("Unlisted or missing audio")
    cuts = defaultdict(list)
    for row in rows:
        file = root/row["file"]
        if not re.fullmatch(r"audio/[a-f0-9]{24}\.wav",row["file"]) or hashbytes(file.read_bytes()) != row["sha256"]:
            raise ValueError("Anonymous filename or SHA-256 mismatch")
        with wave.open(str(file),"rb") as inp:
            if (inp.getframerate(),inp.getnchannels(),inp.getsampwidth(),inp.getnframes()) != (RATE,1,2,RATE*SECONDS):
                raise ValueError("Unexpected PCM format")
        cuts[row["originalSha1"]].append(row["sourceStartSec"])
    counts = Counter(r["genre"] for r in rows)
    if any(sorted(v) != list(STARTS) for v in cuts.values()) or len(cuts) != 12 or counts != dict.fromkeys(CHOICES[split],12):
        raise ValueError("Incomplete work or genre balance")
    known = [Path(f"fixtures/{d}/sources.json") for d in ("dev","r3-holdout","r4-dev","r4-holdout")]
    older = [r for path in known for r in load(path)]
    if split == "holdout":
        older.extend(load(Path("fixtures/r5-dev/scenes/sources.json")))
    for key in ("sha256","source","originalSha1"):
        if {r[key] for r in rows} & {r.get(key) for r in older}:
            raise ValueError("Previous work or fixture reused: "+key)
    historic=Path("fixtures/SOURCES.md").read_text("utf8").split("## Development split")[0]
    if any(r[k] in historic for r in rows for k in ("title","source","sha256")):
        raise ValueError("R2 fixture or work present in source ledger")
    if len({r["sha256"] for r in rows}) != len(rows):
        raise ValueError("Duplicate fixture waveform")
    write(root/"acquisition-audit.json",dict(split=split,excerpts=len(rows),works=len(cuts),
        minutesByGenre={k:v*SECONDS/60 for k,v in sorted(counts.items())},
        queueSha256=hashbytes(queue.read_bytes()),sourceMapSha256=hashbytes((root/"sources.json").read_bytes()),
        priorWorkOrWaveformMatches=0,scope="Source and byte audit. Acoustic review is separate."))


def main(split):
    root = Path("fixtures/r5-"+split)/"scenes"
    if (root/"sources.json").is_file():
        # Once pinned, a rerun checks the exact chosen works without consulting
        # online inventories that can change order, availability or encodings.
        audit(split)
        credit(root)
        return
    (root/"audio").mkdir(exist_ok=True,parents=True)
    CACHE.mkdir(exist_ok=True,parents=True)
    old = []
    for p in ["fixtures/dev/sources.json","fixtures/r3-holdout/sources.json",
              "fixtures/r4-dev/sources.json","fixtures/r4-holdout/sources.json"]:
        old += load(Path(p))
    other = Path("fixtures/r5-"+("dev" if split=="holdout" else "holdout"))/"scenes/sources.json"
    if other.exists(): old += load(other)
    prior_titles={r["title"] for r in old}
    prior_ids={r.get("originalSha1") for r in old}
    prior_sources={r["source"] for r in old}
    historic=Path("fixtures/SOURCES.md").read_text("utf8").split("## Development split")[0]
    sources, decisions = [], []
    for genre, choices in CHOICES[split].items():
        pages = descriptions(choices)
        if (split,genre)==("holdout","vlog"):
            choices = choices + sorted(PEER_FALLBACK,key=lambda url:hashbytes(url.encode()))
        count = 0
        for title in choices:
            try:
                local = None
                if title in PEER_FALLBACK:
                    rec,local = peertube_source(title)
                else:
                    rec = describe(pages.get(title))
                if title in prior_titles or rec["originalSha1"] in prior_ids or rec["source"] in prior_sources or title in historic:
                    raise ValueError("previous work")
                if local:
                    pcm = subprocess.check_output(["ffmpeg","-v","error","-nostdin","-threads","1","-i",str(local),
                        "-map","0:a:0","-t",str(max(STARTS)+SECONDS),"-ar",str(RATE),"-ac","1","-f","s16le","pipe:1"])
                elif (split,genre)==("holdout","vlog"):
                    pcm = publisher_audio(rec,pages[title])
                else:
                    pcm = decode(rec)
                parts = [pcm[s*RATE*2:(s+SECONDS)*RATE*2] for s in STARTS]
                if any(len(part)!=SECONDS*RATE*2 or not any(part) for part in parts):
                    raise ValueError("empty or short 80 s excerpt")
            except (ValueError,URLError,TimeoutError,subprocess.CalledProcessError) as exc:
                decisions.append(dict(genre=genre,title=title,status="skipped",reason=str(exc)))
                print("skip",ascii(title),ascii(str(exc)),flush=True)
                continue
            decision=dict(genre=genre,title=title,status="selected",originalSha1=rec["originalSha1"])
            if "publisherUrl" in rec:
                decision.update(origin=rec["publisherUrl"],encodingSha256=rec["publisherMediaSha256"],reason=rec["acquisition"])
            decisions.append(decision)
            prior_ids.add(rec["originalSha1"])
            for start, part in zip(STARTS,parts):
                ident = hashbytes(f"blind-hush-r5-1\0{rec['originalSha1']}\0{start}".encode())[:24]
                name = f"audio/{ident}.wav"
                out = io.BytesIO()
                with wave.open(out,"wb") as f:
                    f.setparams((1,2,RATE,0,"NONE","not compressed"))
                    f.writeframes(part)
                data = out.getvalue()
                full = root / name
                if full.exists() and full.read_bytes()!=data:
                    raise ValueError("Pinned audio changed: " + name)
                if not full.exists(): full.write_bytes(data)
                sources.append(dict(file=name,group=genre,genre=genre,durationMs=SECONDS*1000,samples=RATE*SECONDS,
                                    sha256=hashbytes(data),sourceStartSec=start,edits=f"excerpt {start}–{start+SECONDS} s; 16 kHz mono PCM; same license",**rec))
            count += 1
            print(split,genre,count,ascii(title),flush=True)
            if count == 4: break
        if count != 4:
            raise ValueError(f"Insufficient valid works: {genre} {count}/4")
    sources.sort(key=lambda e:e["file"])
    write(root/"sources.json",sources)
    write(root/"selection.json",decisions)
    write(root/"review-queue.json",[{k:e[k] for k in ("file","durationMs","sha256")} for e in sources])
    method=root/"review-method.json"
    if not method.exists():
        write(method,dict(status="pending",reviewerType="none",method="WAVs are queued for a blind all-eight auditory interval review.",evidence=[]))
    credit(root)
    audit(split)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("split",choices=CHOICES)
    p.add_argument("--credits-only",action="store_true")
    args=p.parse_args()
    if args.credits_only:
        credit(Path("fixtures/r5-"+args.split)/"scenes")
        audit(args.split)
    else:
        main(args.split)
