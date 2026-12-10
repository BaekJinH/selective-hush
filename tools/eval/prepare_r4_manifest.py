"""Assemble licensed r4 fixtures and audit metadata disjointness without running a detector."""
import argparse
from collections import Counter
import csv
import re
import wave

from prepare_fixtures import LABELS, RATE
from prepare_r3 import digest, read_json, write_json
from prepare_r3_manifest import source_identity
from prepare_r4_positives import FIX, HEADING, SEED, SPLITS, folder, old_metadata


def text_hash(path):
    return digest(path.read_text("utf8").encode())


def identities(rows):
    return {
        "source":{source_identity(r["source"]) for r in rows},
        "fixtureSha256":{r["sha256"] for r in rows},
        "freesoundId":{r["freesoundId"] for r in rows if "freesoundId" in r},
        "recordist":{r["recordist"] for r in rows if "recordist" in r},
        "originalSha256":{r["originalSha256"] for r in rows if r.get("originalSha256")},
        "decodedAudioSha256":{r["decodedAudioSha256"] for r in rows if r.get("decodedAudioSha256")},
        "originalSha1":{r["originalSha1"] for r in rows if r.get("originalSha1")},
    }


def check_overlap(current, reference):
    overlaps = {k:sorted(current[k] & reference[k]) for k in current}
    assert not any(overlaps.values()), overlaps
    return overlaps


def prior():
    ids, authors, hashes = old_metadata()
    credits = (FIX/"SOURCES.md").read_text("utf8").split(HEADING)[0]
    previous = read_json(FIX/"r3-holdout/sources.json")+read_json(FIX/"dev/sources.json")
    result = identities(previous)
    old_recordings = re.findall(r"^\| [^|]+\.wav \| .*?\]\((https?://.+?)\) · ", credits, re.M)
    result["source"].update(source_identity(url) for url in old_recordings)
    result["freesoundId"] = ids
    result["recordist"] = {"fs:"+a for a in authors}
    result["fixtureSha256"] = hashes
    objects = read_json(folder("dev")/"positive-prior-objects.json")
    result["originalSha256"].update(o["lfsSha256"] for o in objects.values() if o["lfsSha256"])
    return result


def assemble(split):
    dest = folder(split)
    pos = read_json(dest/"positive-sources.json")
    neg = read_json(dest/"negative-sources.json")
    rows = pos+neg
    keys = identities(rows)
    assert len(keys["source"]) == len(pos)+12
    assert len(keys["fixtureSha256"]) == len(rows)
    for key in ("decodedAudioSha256", "originalSha256"):
        assert len(identities(pos)[key]) == len(pos)
    assert len(identities(neg)["originalSha1"]) == 12
    counts = Counter(r["label"] for r in pos)
    assert set(counts) == set(LABELS) and min(counts.values()) >= 10
    exposure = Counter()
    for row in neg:
        assert row["label"] == "negative"
        exposure[row["group"]] += row["samples"]/(RATE*60)
    assert set(exposure)=={"talk","music","vlog","lecture","game","korean-talk"}
    assert sum(exposure.values())>=30
    assert {p.name for p in (dest/"audio").glob("*.wav")} == {r["file"].split("/")[-1] for r in rows}
    for r in rows:
        full = dest/r["file"]
        assert digest(full.read_bytes()) == r["sha256"]
        with wave.open(str(full), "rb") as f:
            assert (f.getframerate(),f.getsampwidth(),f.getnchannels(),f.getnframes())==(RATE,2,1,r["samples"])
        assert all(r[k] for k in ("source","author","title","license","edits"))
    cross_old = prior()
    audit = dict(policy=SEED, split=split, positives=len(pos), positiveCounts=counts,
            negatives=len(neg), negativeSourceWorks=12, negativeMinutes=sum(exposure.values()),
            minutesByGenre=exposure, positiveFreesoundRecordists=len({r["recordist"] for r in pos if "freesoundId" in r}),
            babyAppInstallations=len({r["recordist"] for r in pos if r["corpus"]=="Donate-a-cry"}),
            priorIdentityCounts={k:len(v) for k,v in cross_old.items()},
            overlapWithPrior=check_overlap(keys,cross_old),
            verificationScope="Earlier recordings are excluded using source IDs, Freesound uploader names, WAV hashes, "
                "Git/LFS source-object metadata and available published Commons content hashes. "
                "Newly decoded PCM hashes compare the two r4 partitions. Human identity behind an app installation is unverified. "
                "Negative clips form pairs from one work; separate works can share artists, games or speakers. Genre negatives are weak labels.")
    write_json(dest/"sources.json",rows)
    # Publish labels last so the dev evaluator cannot see a partial CSV.
    tmp = dest/"labels.csv.part"
    with tmp.open("w",encoding="utf8",newline="") as f:
        writer=csv.writer(f,lineterminator="\n")
        writer.writerow(["file","class","onsetMs","offsetMs"])
        writer.writerows([r[k] for k in ("file","label","onsetMs","offsetMs")] for r in rows)
    audit.update(labelsSha256=digest(tmp.read_bytes()), provenanceSha256LF=text_hash(dest/"sources.json"),
                 waveManifestSha256=digest("\n".join(r["sha256"] for r in rows).encode()),
                 positiveSelectionSha256LF=text_hash(dest/"positive-selection.json"),
                 negativeSelectionSha256LF=text_hash(dest/"negative-selection.json"))
    write_json(dest/"audit.json",audit)
    tmp.replace(dest/"labels.csv")
    print("Verified", split, len(rows),"WAVs,",audit["negativeMinutes"],"negative minutes", flush=True)


def finalize():
    provenance = {s:read_json(folder(s)/"sources.json") for s in SPLITS}
    parts = [identities(provenance[s]) for s in SPLITS]
    separation = check_overlap(*parts)
    for s in SPLITS:
        audit = read_json(folder(s)/"audit.json")
        audit["overlapAcrossR4"] = separation
        write_json(folder(s)/"audit.json",audit)
    credits = FIX/"SOURCES.md"
    lines=[credits.read_text("utf8").split(HEADING)[0].rstrip(), "", HEADING, "",
        "Seven classes use [FSD50K](https://zenodo.org/records/4060432), with its original individual licenses. "
        "The infant-cry corpus is [Donate-a-cry at the fixed revision]"
        "(https://github.com/gveres/donateacry-corpus/tree/6baf5aca0460964ad072653585837f968a87c2af). "
        "The Donate-a-cry database and this selection of its records are available under [ODbL 1.0]"
        "(https://opendatacommons.org/licenses/odbl/1-0/). Each Donate-a-cry recording carries the "
        "[Database Contents License 1.0](https://opendatacommons.org/licenses/dbcl/1-0/). "
        "Original paths and contributor app-installation groups are retained in each source manifest. "
        "These are contributor-labeled recordings. Human identity behind a contributor installation is unverified. "
        "The two negative excerpts from each source are clustered. Distinct negative works can share a game, "
        "recordist or speaker with earlier works. Negatives use genre metadata without a manual listening pass. "
        "[Negative selection and technical exclusions](r4-dev/negative-policy.md).", ""]
    for split, rows in provenance.items():
        root = "r4-"+split
        lines.extend([f"### {root}", "",
            f"[Selection policy]({root}/policy.md) · [Per-file metadata]({root}/sources.json) · "
            f"[Separation audit]({root}/audit.json) · [Placement labels]({root}/labels.csv)", "",
            "| Evaluation WAV | Original / author | Recording license | Modification | SHA-256 |",
            "|---|---|---|---|---|"])
        for r in rows:
            title=re.sub(r"[\[\]|\r\n]+"," ",r["title"]).strip()
            author=re.sub(r"[\[\]|\r\n]+"," ",r["author"]).strip()
            url=r["source"].replace("(","%28").replace(")","%29")
            lines.append(f'| {root}/{r["file"]} | [{title}]({url}) · {author} | [terms]({r["license"]}) | {r["edits"]} | {r["sha256"]} |')
        lines.append("")
    credits.write_bytes("\n".join(lines).encode())
    print("Both source partitions and global separation verified", flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("step",choices=[*SPLITS,"finalize"])
    step=p.parse_args().step
    if step=="finalize":
        finalize()
    else:
        assemble(step)
