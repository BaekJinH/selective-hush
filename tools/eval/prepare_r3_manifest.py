"""Write per-file credits and audit r3 disjointness without opening any prior test WAV."""
import csv
import re
from collections import Counter
from urllib.parse import unquote, urlsplit

from prepare_r3 import ROOT, CACHE, CREDITS, HEADING, SEED, old_metadata, read_json, write_json, digest
from prepare_fixtures import LABELS, RATE


def source_identity(url):
    parsed=urlsplit(url)
    return parsed.netloc.lower()+unquote(parsed.path).replace(" ","_").rstrip("/")


def manifest():
    positives=read_json(CACHE/"positive.json")
    negatives=read_json(CACHE/"negative.json")
    rows=positives+negatives
    old, old_ids, old_users=old_metadata()
    old_hashes=set(re.findall(r"\b[0-9a-f]{64}\b",old))
    old_urls={source_identity(s) for s in re.findall(r"\]\((https?://.+?)\) · ",old)}
    old_dev=read_json(CREDITS.parent/"dev/sources.json")
    old_urls.update(source_identity(r["source"]) for r in old_dev)
    old_original_sha1={r["originalSha1"] for r in old_dev if "originalSha1" in r}
    assert len(old_hashes)==204 and len(old_ids)==168
    counts=Counter(r["group"] for r in positives)
    minutes=Counter()
    for r in negatives:
        minutes[r["group"]] += r["samples"]/(RATE*60)
    assert set(counts)==set(LABELS) and min(counts.values())>=10
    assert len({r["sha256"] for r in rows})==len(rows)
    assert len({r["originalSha256"] for r in positives})==len(positives)
    assert len({r["freesoundId"] for r in positives})==len(positives)
    assert len({source_identity(r["source"]) for r in negatives})==12
    assert len({r["originalSha1"] for r in negatives})==12
    assert set(minutes)=={"talk","music","vlog","lecture","game","korean-talk"}
    assert all(value==4 for value in minutes.values())
    for r in rows:
        assert digest((ROOT/r["file"]).read_bytes())==r["sha256"]
    overlaps=dict(positiveFreesoundIds=sorted(old_ids & {r["freesoundId"] for r in positives}),
                  positiveRecordists=sorted(old_users & {r["author"].casefold() for r in positives}),
                  sourceIdentities=sorted(old_urls & {source_identity(r["source"]) for r in rows}),
                  fixtureSha256=sorted(old_hashes & {r["sha256"] for r in rows}),
                  devNegativeOriginalSha1=sorted(old_original_sha1 & {r["originalSha1"] for r in negatives}))
    assert not any(overlaps.values()), overlaps
    with (ROOT/"labels.csv").open("w",encoding="utf8",newline="") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow(["file","class","onsetMs","offsetMs"])
        for r in rows:
            writer.writerow([r["file"],r["label"],r["onsetMs"],r["offsetMs"]])
    write_json(ROOT/"sources.json",rows)
    audit=dict(policy="r3-source-only", seed=SEED, positives=len(positives),positiveCounts=counts,
          priorFreesoundIds=len(old_ids),priorFreesoundUploaders=len(old_users),priorWavCredits=len(old_hashes),
          negatives=len(negatives),negativeSourceWorks=12,negativeMinutes=sum(minutes.values()),minutesByGenre=minutes,
          positiveUniqueRecordists=len({r["author"].casefold() for r in positives}),
          perClassRecordists={k:len({r["author"].casefold() for r in positives if r["group"]==k}) for k in counts},
          overlapWithPrior=overlaps,labelsSha256=digest((ROOT/"labels.csv").read_bytes()),
          waveManifestSha256=digest("\n".join(r["sha256"] for r in rows).encode()),
          provenanceSha256LF=digest((ROOT/"sources.json").read_text(encoding="utf8").encode()),
          note="Prior test comparisons use published source listings and fixture hashes, with no previous test audio reads. "
               "The negative works have distinct metadata, original titles and IDs. Broad genre negatives are weak labels.")
    write_json(ROOT/"audit.json",audit)
    lines=[old.rstrip(),"",HEADING,"",
           f"Source-only selection yielded {len(positives)} FSD50K positives and 24 one-minute negatives. "
           "All selected Freesound IDs and uploaders are disjoint from both r2 splits. Each genre has two additional independently identified works and four minutes of audio. "
           "Placement labels use the same deterministic broadband trim convention as dev. These are weak labels. "
           "[Predeclared selection policy](r3-holdout/policy.md) · [Source and license records](r3-holdout/sources.json) · [Separation audit](r3-holdout/audit.json) · [Labels](r3-holdout/labels.csv).","",
           "| Holdout WAV | Original / author | License | Modification | SHA-256 |",
           "|---|---|---|---|---|"]
    for r in rows:
        title=re.sub(r"[\[\]|\n\r]+"," ",r["title"]).strip()
        author=re.sub(r"[\[\]|\n\r]+"," ",r["author"]).strip()
        url=r["source"].replace("(","%28").replace(")","%29")
        lines.append(f'| r3-holdout/{r["file"]} | [{title}]({url}) · {author} | [terms]({r["license"]}) | {r["edits"]} | {r["sha256"]} |')
    # Subsequent independently maintained partitions follow the r3 credits.
    _, heading, later = CREDITS.read_text("utf8").partition("## R4 source-disjoint development and holdout")
    if heading:
        lines.extend(["",heading+later.rstrip()])
    CREDITS.write_bytes(("\n".join(lines)+"\n").encode("utf8"))
    print("Audited",len(rows),"WAVs;",audit["positiveCounts"],audit["negativeMinutes"],"negative minutes.")
