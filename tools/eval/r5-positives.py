"""Select and render r5 isolated positives using licenses and source metadata only."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
import hashlib
import io
import json
from pathlib import Path
import re
from urllib.parse import urlencode
import wave

import numpy as np

from prepare_fixtures import BASE, CACHE, LABELS, RATE, decode, fetch
from prepare_r3 import digest, read_json
from prepare_r3_manifest import source_identity
from prepare_r4_negatives import open_url, plain
from prepare_r4_positives import (DONATE_RAW, SPLITS, cry_pool, fsd_pool, object_identity,
                                  old_metadata, pin, source_objects)

STORAGE = CACHE / "r5"
SEED = "selective-hush-r5-positives-1"
BASELINE = "77bd3caddcebac4550f5e6db01bcd8ffb889d9ab"
# Individually reviewed source titles/descriptions in the Commons 'Sounds of warning sirens'
# collection and its national subcategories. Omit spoken messages, test tones and mixed attacks.
SIREN_IDS = (83893042,74924781,84256254,84256183,117415835,117415780,117415939,84694241,
    84792708,84694242,84694240,116586807,116586806,116586808,167359363,167359361,125422336,
    6956095,120128279,24004664,19328885,19328891,5144549,5144512,186701357,201775378,
    1427051,1427060,104788100,21056466,56977554,50520635,42859344,35886679,12624440)


def folder(split):
    return Path(f"fixtures/r5-{split}/positives")


def rank(*parts):
    return digest(":".join([SEED,*parts]).encode())


def history():
    ids, authors, hashes = old_metadata()
    old_objects = {object_identity(o) for o in read_json(Path("fixtures/r4-dev/positive-prior-objects.json")).values()}
    prev = [r for split in SPLITS for r in read_json(Path(f"fixtures/r4-{split}/sources.json"))]
    # Machine-readable source records only. Historic WAVs and detector results are never read.
    prev += read_json(Path("fixtures/r3-holdout/sources.json")) + read_json(Path("fixtures/dev/sources.json"))
    ids.update(r["freesoundId"] for r in prev if r.get("freesoundId"))
    creators = {"fs:"+u for u in authors} | {r["recordist"] for r in prev if r.get("recordist")}
    originals = old_objects | {r["originalSha256"] for r in prev if r.get("originalSha256")}
    credits=Path("fixtures/SOURCES.md").read_text("utf8").split("<!-- r5 positive credits begin -->")[0]
    old_urls={source_identity(r["source"]) for r in prev}
    old_urls.update(source_identity(url) for url in re.findall(r"^\| [^|]+\.wav \| .*?\]\((https?://.+?)\) · ",credits,re.M))
    return dict(ids=ids, creators=creators, originals=originals, urls=old_urls,
                normalized={r["decodedAudioSha256"] for r in prev if r.get("decodedAudioSha256")},
                hashes=hashes | {r["sha256"] for r in prev},
                originalSha1={r["originalSha1"] for r in prev if r.get("originalSha1")})


def sirens():
    params = dict(action="query",format="json",pageids="|".join(map(str,SIREN_IDS)),prop="imageinfo",
                  iiprop="url|sha1|size|mime|extmetadata")
    snapshot = STORAGE/"positive-siren-metadata.json"
    if not snapshot.exists():
        with open_url("https://commons.wikimedia.org/w/api.php?"+urlencode(params)) as response:
            pin(snapshot,json.load(response))
    rows=[]
    for p in read_json(snapshot)["query"]["pages"].values():
        ident=str(p["pageid"])
        info=p["imageinfo"][0]
        meta=info["extmetadata"]
        author=plain(meta["Artist"]["value"])
        license_url=plain(meta.get("LicenseUrl",{}).get("value",""))
        if not license_url and plain(meta.get("LicenseShortName",{}).get("value","")) in ("Public domain","PDM-owner"):
            license_url="https://creativecommons.org/publicdomain/mark/1.0/"
        if not re.fullmatch(r"https?://creativecommons\.org/(?:licenses/by(?:-sa)?|publicdomain/(?:zero|mark))/[0-9.]+(?:/[A-Za-z-]+)?/?",license_url):
            continue
        if info["duration"]<2 or not author:
            continue
        rows.append(dict(id=ident,group="siren",corpus="Wikimedia Commons",datasetPath=p["title"],
            source=info["descriptionurl"],title=p["title"][5:],author=author,license=license_url,
            recordist="commons:"+author.casefold(),extraLabels=0,originalSha1=info["sha1"],
            download=info["url"],duration=info["duration"]))
    return rows


def plan():
    old=history()
    candidates,_=fsd_pool(old["ids"],{x[3:] for x in old["creators"] if x.startswith("fs:")})
    objects=source_objects([r["datasetPath"] for r in candidates])
    for r in candidates:
        r.update(objects[r["datasetPath"]])
    candidates += [r for r in cry_pool() if r["recordist"] not in old["creators"]]
    candidates += sirens()
    assigned={}
    used=set(old["originals"]) | old["originalSha1"]
    result={s:[] for s in SPLITS}
    counts=Counter(r["group"] for r in candidates)
    for group in sorted(LABELS,key=lambda k:(counts[k],k)):
        selected={s:[] for s in SPLITS}
        members=sorted((r for r in candidates if r["group"]==group),
                       key=lambda r:(r["extraLabels"],rank(group,r["corpus"],r["id"])))
        seen=set()
        for unique in (True,False):
            for r in members:
                identity=r["originalSha1"] if "originalSha1" in r else object_identity(r)
                who=r["recordist"]
                if identity in used or who in old["creators"] or source_identity(r["source"]) in old["urls"] or (unique and who in seen):
                    continue
                # A creator never crosses partitions even if present in several classes.
                allowed=[assigned[who]] if who in assigned else list(SPLITS)
                split=min(allowed,key=lambda s:(len(selected[s]),rank(group,who,s)))
                if len(selected[split])>=20:
                    continue
                selected[split].append(r)
                assigned[who]=split
                seen.add(who)
                used.add(identity)
        for s in SPLITS:
            if len(selected[s])<10:
                raise ValueError(f"Insufficient {s} {group}: {len(selected[s])}")
            result[s].extend(selected[s])
    for s,rows in result.items():
        dest=folder(s)
        dest.mkdir(parents=True,exist_ok=True)
        rows.sort(key=lambda r:(list(LABELS).index(r["group"]),rank(r["group"],r["id"])))
        pin(dest/"selection.json",rows)
        print(s,dict(Counter(r["group"] for r in rows)),flush=True)


def render(root,r):
    if r["corpus"]=="Wikimedia Commons":
        src=STORAGE/f"positive-commons-{r['id']}"
        if not src.exists():
            with open_url(r["download"]) as response:
                data=response.read()
            if hashlib.sha1(data).hexdigest()!=r["originalSha1"]:
                raise ValueError("Commons revision changed: "+r["source"])
            src.write_bytes(data)
        if hashlib.sha1(src.read_bytes()).hexdigest()!=r["originalSha1"]:
            raise ValueError("Commons original digest mismatch")
        # Sample the middle rather than an arbitrary introduction. The entire original is SHA verified.
        start_sec=max(0,(r["duration"]-12)/2)
        pcm=decode(src,start_sec,12)
    else:
        url=(BASE if r["corpus"]=="FSD50K" else DONATE_RAW)+r["datasetPath"]
        src=fetch(url,STORAGE/f"positive-original-{r['id']}.wav")
        raw=src.read_bytes()
        if r.get("lfsSha256"):
            assert digest(raw)==r["lfsSha256"]
        else:
            assert hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()==r["gitOid"]
        start_sec=0
        pcm=decode(src)
    frames=np.pad(pcm.astype("float64"),(0,(-len(pcm))%160)).reshape(-1,160)
    rms=np.sqrt(np.mean(frames*frames,axis=1))
    active=np.flatnonzero(rms>=max(1,rms.max()*.01))
    if not len(active):
        raise ValueError("All-zero recording: "+r["source"])
    left,right=int(active[0])*160,min(len(pcm),(int(active[-1])+1)*160)
    lead=1200+int(r["id"],16 if r["corpus"]=="Donate-a-cry" else 10)%250
    samples=np.pad(pcm[left:right],(16*lead,2*RATE))
    name=f"audio/{r['group']}-{r['id']}.wav"
    buf=io.BytesIO()
    with wave.open(buf,"wb") as w:
        w.setparams((1,2,RATE,0,"NONE","not compressed"))
        w.writeframes(samples.astype("<i2").tobytes())
    data=buf.getvalue()
    file=root/name
    if file.exists() and file.read_bytes()!=data:
        raise ValueError("Existing WAV differs: "+str(file))
    if not file.exists():
        file.write_bytes(data)
    row={k:r[k] for k in ("group","source","author","title","license","recordist","datasetPath","corpus")}
    for key in ("databaseLicense","originalSha1"):
        if key in r:
            row[key]=r[key]
    if r["corpus"]=="FSD50K":
        row["freesoundId"]=r["id"]
    row.update(file=name,label=r["group"],onsetMs=lead,offsetMs=lead+(right-left)/16,samples=len(samples),
               edits=f"16 kHz mono PCM, crop {1000*start_sec+left/16:.3f}–{1000*start_sec+right/16:.3f} ms in original; "
                     f"place at {lead} ms with 2 s silent tail",
               sha256=digest(data),originalSha256=digest(src.read_bytes()),decodedAudioSha256=digest(pcm.tobytes()))
    return row


def build(split):
    root=folder(split)
    (root/"audio").mkdir(parents=True,exist_ok=True)
    selected=read_json(root/"selection.json")
    other=[r for r in selected if r["corpus"]!="Wikimedia Commons"]
    with ThreadPoolExecutor(max_workers=6) as workers:
        rows=list(workers.map(lambda r:render(root,r),other))
    for r in selected:
        if r["corpus"]=="Wikimedia Commons":
            rows.append(render(root,r))
    by_file={r["file"]:r for r in rows}
    rows=[by_file[f"audio/{r['group']}-{r['id']}.wav"] for r in selected]
    old=history()
    assert not old["hashes"] & {r["sha256"] for r in rows}
    assert not old["originals"] & {r["originalSha256"] for r in rows}
    assert not old["normalized"] & {r["decodedAudioSha256"] for r in rows}
    for k in ("source","sha256","originalSha256","decodedAudioSha256"):
        assert len({r[k] for r in rows})==len(rows)
    pin(root/"sources.json",rows)
    buf=io.StringIO(newline="")
    writer=csv.writer(buf,lineterminator="\n")
    writer.writerow(["file","class","onsetMs","offsetMs"])
    writer.writerows((r["file"],r["label"],r["onsetMs"],r["offsetMs"]) for r in rows)
    label_bytes=buf.getvalue().encode()
    if (root/"labels.csv").exists() and label_bytes!=(root/"labels.csv").read_bytes():
        raise ValueError("Existing labels differ")
    (root/"labels.csv").write_bytes(label_bytes)
    pin(root/"audit.json",dict(seed=SEED,baseline=BASELINE,records=len(rows),classCounts=Counter(r["label"] for r in rows),
        creatorGroups=len({r["recordist"] for r in rows}),licenses=Counter(r["license"] for r in rows),
        labelsSha256=digest(label_bytes),waveManifestSha256=digest("\n".join(r["sha256"] for r in rows).encode()),
        excludedPriorFreesoundIds=len(old["ids"]),excludedPriorRecordistKeys=len(old["creators"]),
        note="No previously credited Freesound recording or uploader, prior Donate-a-cry app installation, or known original / fixture hash reused. "
             "App installations do not identify distinct people. Public-upload tags and deterministic crop bounds are weak labels."))
    print("Rendered",split,len(rows),"independent recordings",flush=True)


def priority_dev():
    """Prewarm only fixed dev A2/A4 classes while other origins are transferring."""
    root=folder("dev")
    ids={"scream","gunshot","explosion","chewing","glass_break"}
    selection=[r for r in read_json(root/"selection.json") if r["group"] in ids]
    assert all(r["corpus"]=="FSD50K" for r in selection)
    with ThreadPoolExecutor(max_workers=4) as workers:
        rows=list(workers.map(lambda r:render(root,r),selection))
    pin(Path("work/r5-priority-positive-sources.json"),rows)
    print("Pinned priority dev subset for native prewarm:",len(rows),flush=True)


def audit_both():
    a,b=[read_json(folder(s)/"sources.json") for s in SPLITS]
    keys=("source","recordist","sha256","originalSha256","decodedAudioSha256")
    for key in keys:
        assert not ({r[key] for r in a}&{r[key] for r in b}),key
    credit_file=Path("fixtures/SOURCES.md")
    start="<!-- r5 positive credits begin -->"
    end="<!-- r5 positive credits end -->"
    block=[start,"## R5 isolated positives","",
        "These local evaluation files are separate from the extension. Positive labels use source tags and deterministic "
        "placement bounds. FSD50K recordings retain their contributor licenses. Siren examples use attributed Commons "
        "recordings or public warning signals; long works use the middle twelve seconds. The infant-cry selection uses "
        "[Donate-a-cry](https://github.com/gveres/donateacry-corpus/tree/6baf5aca0460964ad072653585837f968a87c2af). "
        "That selection as a database is available under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/). "
        "The license for the individual contents is listed below. Freesound uploaders, Commons credited authors and "
        "Donate-a-cry installations are grouped within partitions. Human identity across accounts and installations "
        "is unverified.",""]
    for split,rows in zip(SPLITS,(a,b)):
        root="r5-"+split+"/positives"
        block.extend([f"### {split.capitalize()} isolated originals","",
            f"[Fixed selection]({root}/selection.json) · [Sources]({root}/sources.json) · [Audit]({root}/audit.json).","",
            "| WAV | Original / author | Recording terms | Edits | SHA-256 |","|---|---|---|---|---|"])
        for r in rows:
            title=re.sub(r"[\[\]|\r\n]+"," ",r["title"]).strip()
            author=re.sub(r"[\[\]|\r\n]+"," ",r["author"]).strip()
            url=r["source"].replace("(","%28").replace(")","%29")
            block.append(f'| {root}/{r["file"]} | [{title}]({url}) · {author} | [terms]({r["license"]}) | {r["edits"]} | {r["sha256"]} |')
        block.append("")
    section=("\n".join(block+[end])+"\n").encode()
    original=credit_file.read_bytes()
    if start.encode() in original:
        before,rest=original.split(start.encode(),1)
        _,after=rest.split(end.encode(),1)
        updated=before+section.rstrip(b"\n")+after
    else:
        updated=original.rstrip(b"\r\n")+b"\n\n"+section
    if updated!=original:
        credit_file.write_bytes(updated)
    print("Cross-split zero overlap:",",".join(keys))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("step",choices=["plan",*SPLITS,"audit","priority-dev"])
    step=p.parse_args().step
    STORAGE.mkdir(exist_ok=True,parents=True)
    if step=="plan":
        plan()
    elif step=="priority-dev":
        priority_dev()
    elif step=="audit":
        audit_both()
    else:
        build(step)
