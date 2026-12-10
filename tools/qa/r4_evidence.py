"""Turn the saved r4 test, playback-latency or recording probe into a release evidence file."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "eval/evidence/v4"


def read(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def write(name, data):
    (OUT / (name + ".json")).write_text(json.dumps(data, indent=2) + "\n", encoding="utf8")


def tests():
    suite = read(ROOT / "work/r4-unit-tests.json")
    files = [{"path": Path(r["name"]).relative_to(ROOT).as_posix(),
              "passed": sum(test["status"] == "passed" for test in r["assertionResults"])}
             for r in suite["testResults"]]
    write("unit-tests", dict(passed=suite["numPassedTests"], failed=suite["numFailedTests"],
                             goldenVectors=len(list((ROOT / "packages/engine/test/golden").glob("*.json"))), files=files))


def latency():
    trials = [read(OUT / f"local-latency-default-{i}.json")["loopback"] for i in range(1, 4)]
    if any(t["preDelayMs"] != 0 or not t["guardOn"] for t in trials):
        raise ValueError("Each A6 run must use the production latency setting and guard ON")
    times = [t["directCalibratedBrowserMs"] for t in trials]
    physical = [t["addedMs"] for t in trials]
    status = "PASS" if median(times) <= 100 else "FAIL"
    body = [f"# r4 playback latency\n", f"**{status} · {median(times):.3f} ms** browser-added latency (limit 100 ms).",
            "Each measurement used the production extension, zero pre-delay, an uncaptured reference and a fresh browser profile.\n",
            "| Trial | Added output-clock latency | Process-loopback pairs, direct / captured |",
            "|---|---:|---:|"]
    for i, (t, value) in enumerate(zip(trials,times),1):
        direct = len(t["direct"]["testMinusControlMs"])
        wet = len(t["captured"]["testMinusControlMs"])
        body.append(f"| [{i}](local-latency-default-{i}.json) | {value:.3f} ms | {direct} / {wet} |")
    body.append(f"\nWorker hop intervals {sum(t['cadence']['hops'] for t in trials)}, gaps {sum(t['cadence']['gaps'] for t in trials)}.")
    if all(v is not None for v in physical):
        body.append(f"Windows process-loopback median {median(physical):.3f} ms.")
    else:
        body.append("Windows process-loopback supplied insufficient marker pairs for an independent latency estimate.")
    body.append("Physical speaker delay remains unverified.\n")
    (OUT / "A6.md").write_text("\n".join(body), encoding="utf8")


def recording():
    film = OUT / "youtube-duck-30s.mp4"
    evidence = read(OUT / "youtube-playback.json")
    ff = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
        "format=duration:stream=codec_name,codec_type,width,height,duration", "-of", "json", str(film)]))
    simultaneous = [r["at"] for r in evidence["rows"] if r["reason"] == "rule:gunshot" and r["gain"] <= 0.20
                    and "총성" in r["overlayText"] and r["nativeToolbar"] and r["toolbarMatchingPixels"] > 4
                    and r["badge"]["color"][:3] == [154,92,0] and r["gunshotCount"] > evidence["initialGunshotCount"]]
    if (not simultaneous or not evidence["confirmedGunshotDuck"] or float(ff["format"]["duration"]) != 30
            or {s["codec_type"] for s in ff["streams"]} != {"audio","video"}):
        raise ValueError("30 s film, post-gain audio and simultaneous real feedback are required")
    write("recording", dict(zipSha256=evidence["zipSha256"], file=film.name,
          sha256=hashlib.sha256(film.read_bytes()).hexdigest(), seconds=float(ff["format"]["duration"]), streams=ff["streams"],
          guardOn=evidence["guardOn"], gunshotCount=[evidence["initialGunshotCount"],evidence["finalGunshotCount"]],
          simultaneousSeconds=simultaneous, selectedStillAtSeconds=evidence["stillAtSec"],
          method="Actual tab, native pinned browser toolbar and live popup placed side by side with post-gain audio."))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = {"tests": tests, "latency": latency, "recording": recording}
    parser.add_argument("probe", choices=actions)
    OUT.mkdir(parents=True, exist_ok=True)
    actions[parser.parse_args().probe]()
