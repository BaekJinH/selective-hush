"""Read-only assembly of a versioned release gate from committed measurements."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
EVAL = ROOT / "eval"


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def passed(condition):
    return "PASS" if condition else "FAIL"


def assemble(version):
    qa_root = EVAL / "evidence" / ("v" + version[1:])
    qa = lambda name: read(qa_root / (name + ".json"))
    paired_name = "pairedR3" if version == "r4" else "pairedR2"
    receipt = read(EVAL / version / "holdout.receipt.json")
    result_path = EVAL / version / "holdout-results.json"
    require(receipt["status"] == "complete" and sha(result_path.read_bytes()) == receipt["outputSha256"],
            "The holdout receipt must attest the completed output")
    result = read(result_path)
    freeze = receipt["freeze"]
    git("merge-base", "--is-ancestor", freeze, "HEAD")
    require(receipt["freezeTree"] == git("rev-parse", freeze + "^{tree}").decode().strip() and result["freeze"] == freeze,
            "Receipt and scored source revision must agree")
    require(receipt["completedFiles"] == receipt["fileCount"] == len(result["files"])
            and receipt["modelWindows"] == result["inference"]["windows"]
            and receipt["heldoutPasses"] == result["inference"]["heldoutPasses"] == 1, "Incomplete holdout coverage")
    frozen = lambda path: git("show", freeze + ":" + path)
    protocol = json.loads(frozen(f"tools/eval/{version}-protocol.json"))
    require(protocol["id"] == result["protocol"] == receipt["protocol"], "Protocol identity mismatch")
    require(result["config"]["transientGuard"]["enabled"] is True, "Release guard default must be ON")
    split_root = protocol["splitRoot"]
    require(sha(frozen(split_root + "/labels.csv")) == receipt["labelsSha256"], "Label-manifest mismatch")
    for filename, key in [(protocol["devResults"], "devResultsSha256LF"), (f"tools/eval/{version}-protocol.json", "protocolSha256LF"),
                          (split_root + "/policy.md", "policySha256LF"), (split_root + "/audit.json", "auditSha256LF"),
                          (split_root + "/sources.json", "sourcesSha256LF")]:
        require(sha(frozen(filename).replace(b"\r\n", b"\n")) == receipt[key], "Frozen-input mismatch: " + filename)
    dev = json.loads(frozen(protocol["devResults"]))
    if version == "r4":
        working_split = protocol["devRoot"]
        require(sha(frozen(working_split + "/labels.csv")) == receipt["devLabelsSha256"] == dev["labelsHash"],
                "Development recordings differ from the locked diagnosis")
        for filename, key in [("sources.json", "devSourcesSha256LF"), ("audit.json", "devAuditSha256LF"),
                              ("policy.md", "devPolicySha256LF")]:
            require(sha(frozen(working_split + "/" + filename).replace(b"\r\n", b"\n")) == receipt[key],
                    "Development provenance differs from the frozen record")

    package, rebuild = qa("package"), qa("source-build")
    zip_path = ROOT / "artifacts" / f"selective-hush-{package['version']}.zip"
    digest = sha(zip_path.read_bytes())
    # The local dist directory can contain a later build. The versioned archive
    # and clean rebuild attest the release being inspected.
    require(digest == package["sha256"] == rebuild["rebuilt"] == rebuild["delivered"]
            and rebuild["byteIdentical"] and rebuild["sourceCommit"] == freeze, "Rebuilt source and delivered ZIP differ")
    require(zip_path.stat().st_size == package["bytes"] == rebuild["bytes"], "Package size mismatch")
    cpu, fault = qa("youtube-cpu"), qa("local-final")
    trials = [qa(f"local-latency-default-{i}") for i in range(1, 4)]
    sites = {site: qa(site + "-playback") for site in ("youtube", "twitch", "news", "naver")}
    for evidence in [*sites.values(), fault]:
        require(evidence["zipSha256"] == digest and evidence["guardOn"] is True, "QA ZIP or guard mismatch")
    with ZipFile(zip_path) as z:
        for hashes in [cpu["bundleHashes"], *[t["bundleSha256"] for t in trials], {"offscreen.js": fault["offscreenSha256"]}]:
            require(hashes and all(sha(z.read(name)) == h for name, h in hashes.items()), "QA bundle hash mismatch")
        model = "assets/models/yamnet.tflite"
        require(sha(z.read(model)) == receipt["modelSha256"] == sha(frozen("packages/detector-yamnet/assets/yamnet.tflite")),
                "Shipped model differs from scored model")
        require(set(z.namelist()) == set(package["files"]) and len(z.namelist()) == package["fileCount"],
                "ZIP inventory differs from package evidence")

    require(cpu["status"] == "measured" and cpu["guardOn"] is True
            and cpu["videoProgressSeconds"] >= 1800, "A7 is incomplete")
    loopbacks = [t["loopback"] for t in trials]
    require(all(t["guardOn"] is True and t["preDelayMs"] == 0 for t in loopbacks), "Invalid A6 operating point")
    added = [t["directCalibratedBrowserMs"] for t in loopbacks]
    latency = statistics.median(added)
    unit = qa("unit-tests")
    golden_files = git("ls-tree", "-r", "--name-only", freeze, "--", "packages/engine/test/golden").splitlines()
    require(unit["goldenVectors"] == sum(f.endswith(b".json") for f in golden_files), "Golden vector count differs from freeze")
    m = result["metrics"]
    recall = {k: m["perClass"][k]["recall"] for k in protocol["requiredRecallClasses"]}
    parity = result["recallComparison"]["sameHoldoutChangedDecisions"]
    leak = m["A4"]["medianAllMs"]
    gates = {"A2": all(v >= protocol["minRecallEach"] for v in recall.values()),
             "A3": m["A3On"]["per10min"] <= protocol["maxFalseDucksPer10Min"],
             "A4": leak is not None and leak <= protocol["maxMedianLeakMs"],
             }
    if version == "r4":
        paired_classes = result[paired_name]["metrics"]["perClass"]
        paired_ok = all(m["perClass"][id]["hits"] >= paired_classes[id]["hits"] and
                        m["perClass"][id]["clips"] == paired_classes[id]["clips"] for id in recall)
        gates["pairedRecallRetained"] = paired_ok
    else:
        paired_ok = parity == 0
        gates["r2ClassifierParity"] = paired_ok
    require(gates == result["audioGates"], "Release aggregate differs from frozen evaluator")
    kill = fault["workerKill"]["withinToleranceMs"]
    network = fault["network"]
    browser_load = {}
    for name in ("chrome", "edge"):
        b = qa(name + "-smoke")
        if version == "r4":
            require(b["zipSha256"] == digest, "Branded browser ZIP mismatch")
        browser_load[name] = bool(b["guardOn"] is True and b.get("workerLoaded") and not b.get("error")
                                  and any(t["status"] == "active" for t in b["captured"]))
    playback = {s: v.get("passedPlayback") is True for s, v in sites.items()}
    film = qa_root / "youtube-duck-30s.mp4"
    youtube = sites["youtube"]
    media = qa("recording")
    require(media["zipSha256"] == digest and media["seconds"] == 30 and media["guardOn"]
            and sha(film.read_bytes()) == media["sha256"], "Recording length or identity mismatch")
    synchronized = sum(r["reason"] == "rule:gunshot" and r["gain"] < .20 and r["nativeToolbar"] and
                       r["toolbarMatchingPixels"] > 4 and r["badge"]["color"][:3] == [154, 92, 0] and
                       "총성" in r["overlayText"] for r in youtube.get("rows", []))
    recording = (film.is_file() and (qa_root / "youtube-duck.png").is_file() and synchronized > 0 and
                 youtube["finalGunshotCount"] > youtube["initialGunshotCount"])
    rows = {
        "A1": dict(status=passed(unit["failed"] == 0 and unit["goldenVectors"] > 0 and unit["passed"] >= unit["goldenVectors"]),
                   testsPassed=unit["passed"], testsFailed=unit["failed"], goldenVectors=unit["goldenVectors"]),
        "A2": dict(status=passed(gates["A2"] and paired_ok), recall=recall, pairedChangedDecisions=parity),
        "A3": dict(status=passed(gates["A3"]), guardOn=m["A3On"], guardOff=m["A3Off"]),
        "A4": dict(status=passed(gates["A4"]), **m["A4"]),
        "A5": dict(status="REPORT", **m["A5"]),
        "A6": dict(status=passed(latency <= 100), medianMs=latency, trialsMs=added, physicalSpeakerLatency="UNVERIFIED"),
        "A7": dict(status="REPORT", desktopOneCorePercent=cpu["oneCorePercent"], machinePercent=cpu["machinePercent"],
                   machine=cpu["machine"], verifiedPlaybackSeconds=cpu["videoProgressSeconds"], laptop="UNVERIFIED"),
        "A8": dict(status=passed(all(playback.values()) and recording), playback=playback, gateRole="report-only",
                   gunshotRecording=recording, simultaneousSamples=synchronized, filmSha256=sha(film.read_bytes()) if recording else None),
        "A9": dict(status=passed(not fault.get("error") and kill is not None and kill <= 1500), safeGainReachedMs=kill),
        "A10": dict(status=passed(not fault.get("networkError") and network["cdpExtension"] and
                                  not network["external"] and not network["cdpExternal"]),
                    netlogExternal=len(network["external"]), cdpExternal=len(network["cdpExternal"])),
        "A11": dict(status=passed(package["allEntriesMatchUnpacked"] and package["fixtureAudioCount"] == 0
                                  and len(package["wasm"]) == 2 and all(browser_load.values())),
                    entries=package["fileCount"], wasm=package["wasm"], fixtureAudio=package["fixtureAudioCount"],
                    activeCapture=browser_load, byteIdentical=True),
    }
    blockers = [k for k in ("A1", "A2", "A3", "A4", "A6", "A9", "A10", "A11") if rows[k]["status"] != "PASS"]
    return dict(revision=version, freeze=freeze, release=passed(not blockers), blockingRows=blockers, rows=rows,
                sourceTree=receipt["freezeTree"], holdoutReceipt=f"{version}/holdout.receipt.json", holdoutSha256=receipt["outputSha256"],
                dev=dev["metrics"], holdout=m, **({paired_name:result[paired_name]["metrics"],
                    ("historicalR2" if version == "r3" else "recallComparison"):result["recallComparison"]}),
                config=result["config"], archive=zip_path.relative_to(ROOT).as_posix(), zipSha256=digest, zipBytes=package["bytes"])


def main(version):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="atomically replace eval/report.json after validating inputs")
    args = parser.parse_args()
    value = assemble(version)
    content = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    if args.write:
        with tempfile.NamedTemporaryFile(mode="w", dir=EVAL, encoding="utf8", newline="\n", delete=False) as out:
            out.write(content)
        destination = "report.json" if version == "r4" else "report-r3.json"
        os.replace(out.name, EVAL / destination)
        print(value["release"], value["blockingRows"], value["zipSha256"])
    else:
        print(content, end="")
