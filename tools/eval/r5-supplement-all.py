"""Register every distinct original from the already locked supplemental inventory before scoring."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
import re
import runpy
import wave

from prepare_fixtures import BASE,CACHE,RATE,decode,fetch
from prepare_r3 import digest,read_json
from prepare_r4_positives import pin

root=Path("fixtures/r5-supplement")
primary=read_json(root/"sources.json")
by_id={r["id"]:r for r in primary}
selection=read_json(root/"selection.json")
assert len(selection)==45
if Path("eval/r5/supplement-start.json").exists():
    receipt=read_json(Path("eval/r5/supplement-start.json"))
    assert digest((root/"all-lock.json").read_text("utf8").encode())==receipt["secondaryLockSha256LF"]
    frozen=read_json(root/"all-lock.json")
    assert digest((root/"all-sources.json").read_text("utf8").encode())==frozen["allSourcesSha256LF"]
    for row in read_json(root/"all-sources.json"):
        assert digest((root/row["file"]).read_bytes())==row["sha256"]
    print("Verified the already-scored frozen supplemental inventory")
    raise SystemExit(0)
historical=runpy.run_path("tools/eval/r5-positives.py")["history"]()
excluded=set(historical["originals"])
for split in ("dev","holdout"):
    excluded.update(r["lfsSha256"] for r in read_json(Path("fixtures/r5-"+split+"/positives/selection.json")) if r.get("lfsSha256"))

def acquire(r):
    if r["id"] in by_id:
        return by_id[r["id"]]
    src=fetch(BASE+r["datasetPath"],CACHE/"r5"/("supplement-"+r["id"]+".wav"))
    if digest(src.read_bytes())!=r["lfsSha256"]:
        raise ValueError("Source-object checksum mismatch")
    pcm=decode(src)
    buffer=io.BytesIO()
    with wave.open(buffer,"wb") as w:
        w.setparams((1,2,RATE,0,"NONE","not compressed"));w.writeframes(pcm.astype("<i2").tobytes())
    data=buffer.getvalue()
    name=f"audio/conversation-{r['id']}.wav"
    path=root/name
    if path.exists() and path.read_bytes()!=data:
        raise ValueError("Existing waveform differs")
    if not path.exists():
        path.write_bytes(data)
    return {**r,"file":name,"sha256":digest(data),"durationMs":len(pcm)/16,
            "edits":"Whole original, resampled to 16 kHz mono PCM16, no padding or cropping"}

with ThreadPoolExecutor(max_workers=5) as pool:
    rows=list(pool.map(acquire,selection))
assert len({r["lfsSha256"] for r in rows})==len(rows)==len({r["sha256"] for r in rows})
assert not {r["lfsSha256"] for r in rows}&excluded
assert not {r["sha256"] for r in rows}&historical["hashes"]
pin(root/"all-sources.json",rows)
lines=["# Supplementary FSD50K recording credits","",
    "The whole original is converted to 16 kHz mono PCM16 for local development diagnostics. "
    "Each source retains its individual recording license. [Dataset and raw annotation provenance](https://zenodo.org/records/4060432).","",
    "| File | Original and author | Terms | SHA-256 |","|---|---|---|---|"]
for r in rows:
    title=re.sub(r"[\[\]|\r\n]+"," ",r["title"])
    lines.append(f'| {r["file"]} | [{title}]({r["source"]}) · {r["author"]} | [recording terms]({r["license"]}) | {r["sha256"]} |')
(root/"SOURCES.md").write_bytes(("\n".join(lines)+"\n").encode())
pin(root/"all-lock.json",dict(
    primaryLockSha256LF=digest((root/"lock.json").read_text("utf8").encode()),
    allSourcesSha256LF=digest((root/"all-sources.json").read_text("utf8").encode()),
    allPolicySha256LF=digest((root/"all-policy.md").read_text("utf8").encode()),
    uniqueRecordists=len({r["author"].casefold() for r in rows}),strata=Counter(r["status"] for r in rows),
    audioListSha256=digest("\n".join(r["sha256"] for r in rows).encode())))
print("Additional descriptive source inventory locked",len(rows),flush=True)
