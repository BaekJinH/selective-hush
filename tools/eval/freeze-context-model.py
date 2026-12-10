"""Freeze the predeclared development-only research selection, before final QA."""
import argparse
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
EVIDENCE=ROOT/"eval/selective-context"
MODEL=ROOT/"packages/engine/src/gunshot-mask-v4.json"
MANIFEST=ROOT/"fixtures/selective-context-dev/sources-expanded.json"
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--stage",choices=("auxiliary-expanded","percussion-retained"),default="percussion-retained")
args=parser.parse_args()
suffix="percussion" if args.stage=="percussion-retained" else "auxiliary"
CALIBRATION=EVIDENCE/f"training-calibration-{suffix}.json"
TRAINING=EVIDENCE/f"training-{suffix}.json"


def read(path):return json.loads(path.read_bytes())
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,value,compact=False):
    path.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False,
        separators=(",",":") if compact else None,indent=None if compact else 2)+"\n",encoding="utf8",newline="\n")


existing=EVIDENCE/"model-selection.json"
if existing.exists() and read(existing).get("finalModelSha256")==digest(MODEL):
    assert read(existing)["sourceManifestSha256"]==digest(MANIFEST)
    assert read(existing)["trainingStage"]==args.stage
    print("Already frozen: "+digest(MODEL))
    raise SystemExit(0)

calibration=read(CALIBRATION)
previous=read(EVIDENCE/"training-calibration-paired-fine.json")
assert calibration["caseInputsSha256"]==previous["caseInputsSha256"]
selected=calibration["researchSelected"]
assert selected is not None and selected==calibration["selected"]
assert calibration["selectionMode"]=="research"
packed=read(MODEL)
assert float(packed["logitOffset"])==float(selected["offset"])
assert digest(MODEL)==calibration["modelSha256"],"Candidate bytes changed since development inference"
training=read(TRAINING)
assert training["manifestSha256"]==digest(MANIFEST)
if args.stage=="percussion-retained":
    assert training["percussionFraction"]==.25 and training["positiveExampleFraction"]==.5
    assert training["broadPercussionFraction"]==.125
    assert training["auxiliaryReportLossWeight"]==0
    assert selected["percussionPreservation"]["qualifies"]
else:assert training["auxiliaryReportLossWeight"]==.4
baseline=calibration["candidates"][0]
assert selected["targetDb"]<=baseline["targetDb"]+.5
assert selected["fragmentsAbove8kHzDb"]<=baseline["fragmentsAbove8kHzDb"]
assert abs(selected["bedDb"])<=1 and abs(selected["delayedExplosionDb"])<=1
assert selected["cleanChanged3dbPercent"]<=5
assert selected["independentExplosionP95AbsDb"]<baseline["independentExplosionP95AbsDb"]
candidate_digest=digest(MODEL)
packed.update(trainingStage=args.stage,sourceManifestPath="fixtures/selective-context-dev/sources-expanded.json",
              sourceManifestSha256=digest(MANIFEST))
save(MODEL,packed,True)
final_digest=digest(MODEL)
calibration.update(candidateModelSha256=candidate_digest,modelSha256=final_digest,
                   modelFile="packages/engine/src/gunshot-mask-v4.json")
save(CALIBRATION,calibration)
save(EVIDENCE/"training-calibration.json",calibration)
rows=read(MANIFEST)["sources"]
pure=[r for r in calibration["rows"][selected["offset"]] if r["kind"]=="real-explosion"]
worst=max(pure,key=lambda r:abs(r["reduceDb"]["bed"]))
explosions=[r for r in rows if r["kind"]=="explosion" and r["partition"]=="validation"]
worst_source=explosions[worst["case"]-pure[0]["case"]]
absolute_pass=(selected["targetDb"]<=-6 and abs(selected["bedDb"])<=1
               and selected["independentExplosionP95AbsDb"]<=2 and abs(selected["delayedExplosionDb"])<=1
               and selected["cleanChanged3dbPercent"]<=5)
selection=dict(decisionDateKst="2026-11-11",trainingStage=args.stage,
    sourceManifestPath="fixtures/selective-context-dev/sources-expanded.json",sourceManifestSha256=digest(MANIFEST),
    trainingRecord=str(TRAINING.relative_to(ROOT)).replace("\\","/"),
    calibrationRecord=str(CALIBRATION.relative_to(ROOT)).replace("\\","/"),
    selectedOffset=float(selected["offset"]),candidateModelSha256=candidate_digest,
    finalModelPath="packages/engine/src/gunshot-mask-v4.json",finalModelSha256=final_digest,
    parameterSha256=hashlib.sha256(json.dumps(packed["layers"],separators=(",",":")).encode()).hexdigest(),
    caseInputsSha256=calibration["caseInputsSha256"],caseCount=calibration["caseCount"],
    finalQaOutputsUsedForSelection=0,protectedHoldoutAudioOpened=0,
    denseMacsPerChannelFrame=sum(layer["input"]*layer["output"] for layer in packed["layers"]),
    authorCounts={p:{k:len({r["author"] for r in rows if r["partition"]==p and r["kind"]==k})
                    for k in ("shot","explosion","bed","distractor")} for p in ("train","validation")},
    strictSelected=calibration["strictSelected"],researchSelected=selected,
    absoluteQualityGate="PASS" if absolute_pass else "FAIL",selection="research partial improvement",
    fallbackReason="Strict preservation selection suppresses too little target audio; the predeclared research policy retains target strength and improves high-frequency fragments and independent-explosion precision, while the absolute gate remains failed.",
    baseline=baseline,worstPureExplosion=dict(case=worst["case"],source=worst_source["source"],title=worst_source["title"],
                                           measuredDb=worst["reduceDb"]["bed"]),
    limitations=[f"Independent-explosion 95th-percentile change is {selected['independentExplosionP95AbsDb']:.3f} dB; the budget is two dB.",
                 f"Worst pure development explosion change is {worst['reduceDb']['bed']:.3f} dB.",
                 f"Median mixed-background change is {selected['bedDb']:.3f} dB; individual mixtures can be worse.",
                 f"Joint six-dB target and one-dB background success is {selected['jointTargetSixBedOne']} of {selected['positivesWithBed']} mixtures, versus {baseline['jointTargetSixBedOne']} for v3.",
                 "New real Chrome quality, timing and runtime integrity are not yet measured at this source freeze."],
    attemptedStages=["training-initial.json","training-refinement.json","training-paired.json","training-auxiliary.json"]+(["training-percussion-narrow.json","training-percussion.json"] if args.stage=="percussion-retained" else []),
    rejectedIntermediateCandidates=[
        dict(stage="initial",record="training-calibration-initial.json",reason="Pure-explosion negatives were missing; preservation selected near-identity."),
        dict(stage="real-explosion-refinement",record="training-calibration-refinement.json",reason="Preservation improved but selected target/fragment attenuation was too weak."),
        dict(stage="wider-paired",record="training-calibration-paired-fine.json",reason="No point qualified under the retained target/HF/background criteria."),
        dict(stage="auxiliary-expanded",record="model-selection-before-percussion-preflight.json",reason="Existing repeated-noise percussion preflight failed; withdrawn before final QA."),
        dict(stage="narrow-percussion-refinement",record="training-percussion-narrow-preservation.json",reason="Native colored/Gaussian percussion controls still suffered large reductions; final branch restarts from the auxiliary model.")
    ] if args.stage=="percussion-retained" else [])
save(EVIDENCE/"model-selection.json",selection)
print(json.dumps(dict(finalModelSha256=final_digest,selectedOffset=selection["selectedOffset"],
                      worstPureExplosion=selection["worstPureExplosion"],gate=selection["absoluteQualityGate"]),indent=2))
