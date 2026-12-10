"""Assign every r5 dev transient to the pre-registered complete supplemental clean conversation pool."""
from collections import Counter
from pathlib import Path
import re
import runpy

from prepare_r3 import digest,read_json
from prepare_r4_positives import pin

mix=runpy.run_path("tools/eval/r5-mix.py")
root=Path("fixtures/r5-supplement-mix")
supp=Path("fixtures/r5-supplement")
positive_dir=Path("fixtures/r5-dev/positives")
output=Path("work/r5-supplement-mix")
seed="hush-r5-supplement-conversation-mix-1"


def main():
    (output/"audio").mkdir(parents=True,exist_ok=True)
    txt=lambda p:digest(p.read_text("utf8").encode())
    assert txt(supp/"all-lock.json")=="461fc8c9739edc1b9ec53e13603790c6f3ab0f5c1ebd3fd8e21690aa639e9fc8"
    assert txt(supp/"all-sources.json")==read_json(supp/"all-lock.json")["allSourcesSha256LF"]
    clean=[s for s in read_json(supp/"all-sources.json") if s["status"]=="clean"]
    pos=[p for p in read_json(positive_dir/"sources.json") if p["group"] in mix["CLASSES"]]
    assert len(clean)==15 and len(pos)==74
    for key in ("source","sha256","author"):
        assert not {p[key].casefold() for p in pos}&{s[key].casefold() for s in clean}
    assert not {p["originalSha256"] for p in pos}&{s["lfsSha256"] for s in clean}
    assert not {p["freesoundId"] for p in pos}&{s["id"] for s in clean}
    scenes=[dict(source=s,pcm=mix["wav"](supp/s["file"],s["sha256"]),excluded=[]) for s in clean]
    sources,infeasible=[],[]
    uses=Counter()
    for k in mix["CLASSES"]:
        for p in sorted((p for p in pos if p["group"]==k),key=lambda p:digest(f"{seed}:{k}:{p['file']}".encode())):
            try:
                s,off,bed,ambient=mix["pick"](seed,p,scenes,uses)
            except ValueError as e:
                if not str(e).startswith("No reviewed active interval fits "):
                    raise
                reason="All recordings shorter than full foreground WAV" if all(
                    len(s["pcm"])<p["samples"] for s in scenes) else "No eligible active pre-onset interval"
                infeasible.append(dict(file=p["file"],group=k,sha256=p["sha256"],durationMs=p["samples"]/16,reason=reason))
                continue
            sources.append(mix["render_mixed"](positive_dir,output,p,s,off,bed,ambient,"conversation"))
    pin(root/"sources.json",sources)
    assignment=dict(seed=seed,totalForegrounds=len(pos),feasible=len(sources),infeasible=infeasible,
        cleanBedCandidates=len(clean),usedRecordings=len(uses),usageByOriginal=uses,
        foregroundsSha256LF=txt(positive_dir/"sources.json"),originalSupplementLockSha256LF=txt(supp/"all-lock.json"),
        sourcesSha256LF=txt(root/"sources.json"),policySha256LF=txt(root/"policy.md"),
        wavShaList=digest("\n".join(r["sha256"] for r in sources).encode()),
        classCounts=Counter(r["group"] for r in sources))
    pin(root/"assignment.json",assignment)
    lines=["# Conversation mixture credits","",
        "Each local mixture is reproducible from its two source WAVs and the exact parameters in "
        "[the manifest](sources.json). The foreground and bed credits and terms identify both input works. "
        "All inputs are resampled to mono 16 kHz; the background excerpts are scaled, mixed with the "
        "placed foreground and peak-limited together.","",
        "| Mixed WAV | Foreground / author / license | Conversation bed / author / license | Bed interval (ms) | SHA-256 |",
        "|---|---|---|---:|---|"]
    safe=lambda text:re.sub(r"[\[\]|\r\n]+"," ",text)
    for r in sources:
        lines.append(f'| {r["file"]} | [{safe(r["title"])}]({r["source"]}) · {safe(r["author"])} · [terms]({r["license"]}) | '
            f'[{safe(r["bedTitle"])}]({r["bedSource"]}) · {safe(r["bedAuthor"])} · [terms]({r["bedLicense"]}) | '
            f'{r["bedStartMs"]:g}–{r["bedEndMs"]:g} | {r["sha256"]} |')
    (root/"SOURCES.md").write_bytes(("\n".join(lines)+"\n").encode())
    print("Assigned",assignment["feasible"],"of",len(pos),"with",len(uses),"bed works; infeasible:",infeasible,
        "lock:",txt(root/"assignment.json"))

if __name__=="__main__":
    main()
