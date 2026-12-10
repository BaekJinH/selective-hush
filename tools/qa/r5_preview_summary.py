"""Verify saved evidence and write the r5 preview report without running a detector."""
import hashlib
import json
from pathlib import Path
from statistics import median
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "eval/evidence/v5-preview-c"
DATA = ROOT / "eval/r5"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    package, rebuild, unit = (read(EV / f) for f in ("package.json","source-build.json","unit-tests.json"))
    artifact = ROOT / "artifacts/selective-hush-0.5.0.2-preview-c.zip"
    signature = digest(artifact)
    assert signature == package["sha256"] == rebuild["rebuilt"] == rebuild["delivered"]
    assert package["fixtureAudioCount"] == 0 and package["allEntriesMatchUnpacked"] and rebuild["byteIdentical"]
    assert unit["failed"] == 0 and unit["typecheckExit"] == 0
    dev = read(DATA / "preview-development.json")["summaries"]
    split_rows = {}
    for split in ("dev","holdout"):
        base = ROOT / "fixtures" / ("r5-"+split)
        scene = read(base/"scenes/acquisition-audit.json")
        assert read(base/"scenes/review-method.json")["status"] == "pending"
        assert not (base/"scenes/labels.json").exists() and not (base/"mixed/labels.csv").exists()
        split_rows[split] = dict(positives=len(read(base/"positives/sources.json")),scenes=scene["excerpts"],
                                works=scene["works"],minutesByGenre=scene["minutesByGenre"],review="pending")
    for name in ("holdout.receipt.json","holdout-results.json","holdout-completion.json"):
        assert not (DATA/name).exists(), "A holdout attempt exists; generate its own release report."
    assert not (ROOT/"work/r5-holdout.rows.jsonl").exists()
    aux = read(DATA/"supplement-results.json")
    mixed = read(DATA/"supplement-mix-results.json")
    assert mixed["singleNativePass"] and mixed["windows"] > 0
    background = {key:value["pooled"] for key,value in mixed["summary"].items()}
    assertion = read(DATA/"asset-match-results.json")
    excerpt = DATA/"matched-game-explosion.wav"
    assert assertion["anonymousScanSha256"] == digest(DATA/"asset-scan-anonymous.json")
    assert not assertion["negativeControlHits"] and assertion["confirmedCleanMs"] == 0
    assert len(assertion["claims"]) == 1 and assertion["claims"][0]["label"] == "explosion"
    sites = read(EV/"real-sites.json")
    assert sites["build"]["zipSha256"] == signature and all(s["passedPlayback"] for s in sites["sites"])
    video = sites["youtube"]
    assert digest(EV/video["film"]) == video["sha256"] and video["gunshotCooccurrence"]["sampleTimesSec"]
    assert float(video["ffprobe"]["format"]["duration"]) == 30
    local = read(EV/"local-final.json")
    assert local["zipSha256"] == signature
    net = local["network"]
    assert not net["external"] and not net["cdpExternal"]
    trials = [read(EV/f"local-latency-default-{i}.json") for i in (1,2,3)]
    with ZipFile(artifact) as z:
        for trial in trials:
            assert all(hashlib.sha256(z.read(name)).hexdigest()==value for name,value in trial["bundleSha256"].items())
    latencies = [trial["loopback"] for trial in trials]
    assert all(t["preDelayMs"] == 0 and t["guardOn"] for t in latencies)
    clock = [t["directCalibratedBrowserMs"] for t in latencies]
    cpu = read(EV/"youtube-cpu.json")
    assert cpu["status"] == "measured" and cpu["wallSeconds"] >= 1800 and cpu["zipSha256"] == signature
    extra = read(EV/"config-and-overrun.json")
    assert extra["archiveSha256"] == signature and extra["previewDefaultEqualsScoredConfig"]
    isolated = dev["candidateC"]["newIsolated"]
    recall = {i:dict(hits=v["A2"],clips=v["total"]) for i,v in isolated["perClass"].items()}
    assert [r["detected"] for r in isolated["files"]] == [r["detected"] for r in dev["r4"]["newIsolated"]["files"]]
    closed = "UNVERIFIED — release holdout unconsumed"
    rows = {
      "A1":{"status":"PASS","tests":unit["passed"],"goldenVectors":unit["goldenVectors"]},
      "A2":{"status":closed,"isolatedDev":recall,"pairedChanged":0},
      "A3":{"status":closed,"conversationDev":"PASS" if aux["all45"]["summary"]["candidateC"]["on"]["per10min"] <= 2 else "FAIL",
            "confirmedConversationDevOn":aux["all45"]["summary"]["candidateC"]["on"],
            "confirmedConversationDevOff":aux["all45"]["summary"]["candidateC"]["off"]},
      "A4":{"status":closed,"isolatedDev":isolated["transient"]["conventional"]},
      "A5":{"status":"REPORT ONLY — isolated dev","leak":extra["A5"],"overrun":extra["overrun"],
            "pairedR4":extra["pairedR4"]},
      "A6":{"status":"PASS" if median(clock)<=100 else "FAIL","freshProfilesMs":clock,"medianMs":median(clock)},
      "A7":{"status":"REPORT ONLY — desktop","wallSeconds":cpu["wallSeconds"],"oneCorePercent":cpu["oneCorePercent"],
            "cpu":cpu["machine"]["cpu"],"midrangeLaptop":"UNVERIFIED"},
      "A8":{"status":"PASS","sites":[s["site"] for s in sites["sites"]],"videoSha256":video["sha256"]},
      "A9":{"status":"PASS" if local["workerKill"]["withinToleranceMs"]<=1500 else "FAIL",
            "safeCommandMs":local["workerKill"]["safeTargetCommandMs"],"measuredSafeGainMs":local["workerKill"]["withinToleranceMs"]},
      "A10":{"status":"PASS","externalCDP":len(net["cdpExternal"]),"externalNetLog":len(net["external"])},
      "A11":{"status":"PASS","entries":package["fileCount"],"fixtureAudio":0,"offlineByteIdentical":True}
    }
    report = dict(release="r5",artifactType="research preview C",releaseGate="HOLD",shippable=False,holdoutPasses=0,
                  reason="The new balanced natural scenes lack a qualified all-target blind reference.",
                  sourceCommit=rebuild["sourceCommit"],artifact=artifact.relative_to(ROOT).as_posix(),
                  artifactSha256=signature,artifactBytes=artifact.stat().st_size,splits=split_rows,rows=rows,
                  auxiliaryConversation= {k:aux[k] for k in ("primary","all45")},
                  auxiliaryConversationMix=dict(pooledByBuild=background,
                    caveat="Supplemental development only. Two of the 74 intended foregrounds exceeded all unspliced beds.",
                    windows=mixed["windows"],results="r5/supplement-mix-results.json"),
                  authenticatedGameEvent=dict(event=assertion["claims"][0],cleanSeconds=0,
                    excerpt=excerpt.relative_to(ROOT).as_posix(),excerptSha256=digest(excerpt),matchStartsAtSec=1.5,
                    controlsMatched=len(assertion["negativeControlHits"]),results="r5/asset-match-results.json"),
                  archivedDevMixed={name:dev[name]["oldMixed"]["transient"] for name in ("r3","r4","candidateB","candidateC")})
    (ROOT/"eval/report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print("Verified",signature,"saved",len(rows),"rows and zero holdout passes")


if __name__ == "__main__":
    main()
