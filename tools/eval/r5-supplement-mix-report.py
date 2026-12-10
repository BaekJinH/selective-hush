"""Write the auxiliary conversation background report using only existing results."""
from pathlib import Path
import json

out=Path("eval/r5")
data=json.loads((out/"supplement-mix-results.json").read_bytes())
assignment=json.loads(Path("fixtures/r5-supplement-mix/assignment.json").read_bytes())
summary=data["summary"]
def med(val):
    return "unreached" if val is None else f"{val:g}"
lines=["# R5 auxiliary conversation-background check","",
    f'Fixed candidate C initiated a new duck reaching the endpoint in **{summary["C"]["pooled"]["reached"]}/72** '
    f'feasible mixtures, versus {summary["r4"]["pooled"]["reached"]}/72 for r4 and {summary["r3"]["pooled"]["reached"]}/72 for r3. '
    f'Counting both infeasible placements as misses gives **{summary["C"]["pooled"]["reached"]}/74** for C. '
    'This diagnostic overlays isolated foreground events on conversation recorded in the wild. '
    'The registered conversation/game/vlog gate and its blind holdout are separate.',"",
    "| Build | Strict reached / 72 | Strict reached / intended 74 | Strict ≤150 ms | Median over 72, ms | Median over intended 74, ms | Reached-only median, ms | Conventional reached / timely | Pre-ducked | Event time at target / reduced |",
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
for k,s in summary.items():
    r=s["pooled"]; st=r["strict"]; conv=r["conventionalEndpoints"]
    lines.append(f'| {k} | {st["reached"]}/72 | {st["reached"]}/74 | {st["within150"]} | {med(st["medianAllMs"])} | '
        f'{med(r["intentToTest"]["medianAllMs"])} | {med(st["medianReachedMs"])} | {conv["reached"]} / {conv["within150"]} | {r["preDucked"]} | '
        f'{r["atTargetPercent"]:.2f}% / {r["reducedPercent"]:.2f}% |')
lines.extend(["","| Foreground | Feasible / intended | r3 reached / timely | r4 reached / timely | B reached / timely | C reached / timely |",
              "|---|---:|---:|---:|---:|---:|"])
for k,n in assignment["classCounts"].items():
    misses=sum(r["group"]==k for r in assignment["infeasible"])
    cells=[f'{summary[v]["byClass"][k]["reached"]} / {summary[v]["byClass"][k]["within150"]}' for v in summary]
    lines.append(f"| {k} | {n}/{n+misses} | "+" | ".join(cells)+" |")
lines.extend(["","| C compared with | Newly reached | Previously reached and now missed |","|---|---:|---:|"])
for v,p in summary["C"]["paired"].items():
    lines.append(f'| {v} | {len(p["gained"])} | {len(p["lost"])} |')
lines.extend(["",f'All 15 human-labelled clean conversation recordings were eligible before allocating the 74 fresh isolated transients. '
    'Twelve bed recordings were used six times each. Two candidate beds were shorter than the shortest padded foreground (3.755 s). '
    'The final unused bed never met the registered 0.004 pre-onset RMS requirement (maximum 0.00219 across otherwise eligible placements). '
    'One gunshot (31.732 s) and one glass-break (30.556 s) exceeded even the longest available bed (29.981 s). '
    'Neither waveform was shortened or looped.',"",
    f'All feasible mixtures used the registered +9 dB onset reference and exactly the same {data["windows"]:,} native classifier '
    'windows with their measured arrivals in each build. Each fresh engine enabled only the labelled rule and ran guard ON. '
    'The strict result requires a new post-onset reduction reaching gain ≤0.20 during the event. A pre-existing reduction counts '
    'as a strict miss, even if a conventional endpoint is obtained. Medians include every miss ranked last. '
    'All-file lower/upper counts and per-file paired gains/losses are preserved in the JSON. '
    'Reused speech beds, clip-level human labels and the deterministic onset-only SNR limit interpretation. '
    'No candidate was tuned using this measurement.',"",
    '[Frozen method](../../fixtures/r5-supplement-mix/policy.md) · [Assignment and exclusions](../../fixtures/r5-supplement-mix/assignment.json) · '
    '[Per-mixture source credits](../../fixtures/r5-supplement-mix/SOURCES.md) · [Pre-run receipt](supplement-mix-start.json) · '
    '[Results](supplement-mix-results.json)',""])
(out/"supplement-mix.md").write_bytes("\n".join(lines).encode())
