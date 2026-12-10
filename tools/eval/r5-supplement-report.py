"""Render the saved auxiliary conversation diagnostic without executing the model."""
from pathlib import Path
import json

out=Path("eval/r5")
run=json.loads((out/"supplement-results.json").read_bytes())
records=json.loads(Path("fixtures/r5-supplement/all-sources.json").read_bytes())
lines=["# R5 auxiliary conversation check","",
    "The source is the human-refined FSD50K evaluation collection. Each retained recording carries "
    "the raw Conversation tag. The narrow clean subset has no target tag or confounding co-label. "
    "Uncertain and target-present clips contribute no time to the false-duck rate. Each clip starts "
    "with fresh engine state. The three configurations share native scores and arrival times. "
    "The paper describes exhaustive refinement in section III-G (the section number in the locked primary policy is a citation error). "
    "[Human refinement](https://signalprocessingsociety.org/sites/default/files/uploads/publications_resources/docs/FSD50KFonseca.pdf) · "
    "[Primary policy](../../fixtures/r5-supplement/policy.md) · [Secondary policy](../../fixtures/r5-supplement/all-policy.md) · "
    "[Sources and credits](../../fixtures/r5-supplement/SOURCES.md).","",
    "| Inventory | Whole clips | Clean clips / min | Unknown clips / min | Target-present clips / min |",
    "|---|---:|---:|---:|---:|"]
for cut,display in (("primary","Primary, previously unseen uploaders"),("all45","All eligible original IDs")):
    groups=run[cut]["strata"]
    cells=[f'{groups[k]["clips"]} / {groups[k]["seconds"]/60:.3f}' for k in ("clean","unknown","present")]
    lines.append("| "+" | ".join([display,str(sum(v["clips"] for v in groups.values())),*cells])+" |")
lines.extend(["","The primary sample keeps one original for each of 19 new uploaders. It is contained "
    "within the 45-recording secondary sample, which has 33 uploaders. Shared uploaders, related recording situations, "
    "short durations and frequent engine resets limit generalization. Only conversation is represented. "
    "No electronic gameplay capture was established by the source descriptions. Vlog was not sampled.","",
    "| Inventory | Engine | Guard | Clean false starts | Guard / classifier / fault | Per 10 clean min | Clean time reduced | All-recording possible false count |",
    "|---|---|---|---:|---:|---:|---:|---:|"])
for cut,display in (("primary","Primary"),("all45","All 45")):
    for engine in ("r4","candidateB","candidateC"):
        for mode in ("on","off"):
            m=run[cut]["summary"][engine][mode]
            c=m["cause"]
            lo,hi=m["allInventoryPossibleFalseCount"]
            percent=m["cleanReducedMs"]/(m["cleanMinutes"]*60000)*100
            lines.append(f'| {display} | {engine} | {mode.upper()} | {m["cleanFalseStarts"]} | '
                f'{c["guard"]} / {c["classifier"]} / {c["fault"]} | {m["per10min"]:.3f} | {percent:.3f}% | {lo}–{hi} |')
lines.extend(["","| Known clean false starts by initiating reason | ON | OFF |","|---|---|---|"])
for cut,display in (("primary","Primary"),("all45","All 45")):
    for e in ("r4","candidateB","candidateC"):
        cells=[", ".join(f'{k} × {v}' for k,v in sorted(run[cut]["summary"][e][m]["byReason"].items())) or "none" for m in ("on","off")]
        lines.append(f"| {display}, {e} | {cells[0]} | {cells[1]} |")
lines.extend(["","The possible-count interval counts every start in known-clean time as false. Its upper end also "
    "counts every unresolved start from present and uncertain clips as false. The published presence-only tags do "
    "not identify the timestamps of those events. These bounds are counts, and the point rate uses only clean minutes.","",
    "The larger inventory includes these whole-clip target annotations from the human refinement:",""])
for r in records:
    if r["status"]=="present":
        classes=", ".join(r["positiveClasses"])
        lines.append(f'- {classes}, {r["durationMs"]/1000:.2f} s. [Freesound recording {r["id"]}]({r["source"]})')
lines.extend(["","Original waveforms were resampled once for local replay. No setting was selected from these results. "
    "The material is separate from the registered natural development scenes, holdout, and release gate. "
    "[Pre-run receipt](supplement-start.json) · [All measured episodes](supplement-results.json).",""])
(out/"supplement.md").write_bytes("\n".join(lines).encode())
