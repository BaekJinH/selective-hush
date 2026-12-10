"""Choose a full-band mask bias on reserved development authors, never final QA audio."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch
from scipy.signal import butter, sosfilt


def module(name,filename):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(filename))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m


v4=module("context","train-context-gunshot.py")
v3=v4.old
oldcal=module("priorcal","calibrate-layered-gunshot.py")
RATE=v4.RATE;N=v4.FFT;H=v4.HOP
WINDOW=np.sin(np.pi*(np.arange(N)+.5)/N).astype(np.float32)
OFFSETS=sorted(set([round(x/10,1) for x in range(-8,49,4)]+[.45,.50,.55,.60,.65,.70,.75]))
SEED=111178
HIGH_FILTER=butter(4,8000,fs=RATE,btype="highpass",output="sos")


def prepare(x,net,prior):
    frames=np.lib.stride_tricks.sliding_window_view(np.pad(x,(H,N+4*H)),N)[::H]
    spec=np.fft.rfft(frames*WINDOW).astype(np.complex64)
    mag=v4.grid(abs(spec)/N)
    oldmag=oldcal.interp(abs(spec)/N,np.arange(129)*62.5*N/RATE)
    # train-context changes procedural helper RATE only; old feature normalization
    # and frozen v3 network dimensions remain unchanged.
    with torch.no_grad():
        logits=net(torch.from_numpy(v4.inputs(mag)[None].astype(np.float32)))[0].numpy()
        oldlogits=prior(torch.from_numpy(v3.inputs(oldmag)[None].astype(np.float32)))[0].numpy()
    return spec,logits,oldlogits


def estimate(spec,prob,length,old=False):
    if old:return oldcal.reconstruct(spec,prob,length,True)
    frequencies=np.arange(N//2+1)*RATE/N
    positions=np.interp(frequencies,v4.FREQUENCIES,np.arange(v4.BINS))
    mask=oldcal.interp(prob,positions)
    frames=np.fft.irfft(spec*mask,n=N,axis=-1).astype(np.float32)*WINDOW
    signal=np.zeros((len(frames)+1,H),np.float32)
    signal[:-1]+=frames[:,:H];signal[1:]+=frames[:,H:]
    return signal.ravel()[H:H+length]


def db(x):return float(20*np.log10(max(1e-12,abs(x))))


def movement(wet,dry):
    n=len(dry)//480*480
    dp=np.mean(dry[:n].reshape(-1,480)**2,axis=-1)
    wp=np.mean(wet[:n].reshape(-1,480)**2,axis=-1)
    active=dp>=1e-6
    changes=10*np.log10(np.maximum(wp[active],1e-16)/dp[active])
    return dict(activeFrames=int(active.sum()),changed3db=int((abs(changes)>3).sum()),changed1db=int((abs(changes)>1).sum()))


def delayed_explosion_scene(bank,rng):
    # One real firing report, then an independent explosion beginning >650ms
    # later, outside the declared linked-tail synthesis window.
    n=int(2.7*RATE);body=np.zeros(n,np.float32);other=body.copy()
    shot=v4.firearm(bank,rng)[:int(.28*RATE)]
    at=int(.35*RATE);v4.add(body,shot,at)
    v4.add(other,v4.normalize(v4.choose(bank["explosion"],rng)),int(1.25*RATE),.65)
    bed=v4.old.earlier.crop(v4.choose(bank["bed"],rng),n,rng)
    bed=bed/v4.rms(bed)*.04
    all_=body+other+bed;scale=.6/max(abs(all_))
    return body*scale,other*scale,bed*scale


def main(args):
    torch.set_num_threads(2)
    packed=json.loads(args.model.read_bytes());net=v4.load_weights(packed)
    percussion=None
    if args.percussion_evidence:
        percussion=json.loads(args.percussion_evidence.read_bytes())
        signature={k:packed[k] for k in ("layers","frequencyHz","near","far","normalizationBins")}
        assert percussion["modelSignature"]==hashlib.sha256(json.dumps(signature,separators=(",",":")).encode()).hexdigest()
    before=Path("work/context-training")/("unbiased-"+args.output.stem+".json")
    before.parent.mkdir(parents=True,exist_ok=True)
    before.write_bytes(args.model.read_bytes())
    oldpacked=json.loads(Path("packages/engine/src/gunshot-mask-v3.json").read_bytes());prior=v3.load_weights(oldpacked)
    bank=v4.load_banks(args.manifest)[0]["validation"]
    rng=np.random.default_rng(SEED)
    cases=[]
    for kind in ("compound","gunfire","independent","percussion","clean"):
        for i in range(32):
            parts=v4.scene(bank,rng,kind=kind)
            cases.append((kind,parts))
    for i in range(24):
        body,other,bed=delayed_explosion_scene(bank,rng)
        cases.append(("delayed-independent",(body,np.zeros_like(body),other,bed)))
    for i,x in enumerate(bank["explosion"]):
        x=np.pad(v4.normalize(x)*.5,(int(.7*RATE),int(.5*RATE)))
        cases.append(("real-explosion",(np.zeros_like(x),np.zeros_like(x),np.zeros_like(x),x)))
    for x in bank["bed"]:
        cases.append(("real-bed",(np.zeros_like(x),np.zeros_like(x),np.zeros_like(x),x)))
    inputs_hash=hashlib.sha256()
    for kind,parts in cases:
        inputs_hash.update(kind.encode("utf8")+b"\0")
        for part in parts:
            samples=np.asarray(part,dtype="<f4")
            inputs_hash.update(len(samples).to_bytes(8,"little"))
            inputs_hash.update(samples.tobytes())
    results={str(o):[] for o in ["v3"]+OFFSETS}
    for number,(kind,(body,fragments,boom,bed)) in enumerate(cases):
        x=body+fragments+boom+bed
        spec,logits,oldlogits=prepare(x,net,prior)
        active_parts=[("body",body),("fragments",fragments),("boom",boom),("bed",bed)]
        active_parts=[(name,p) for name,p in active_parts if np.max(abs(p),initial=0)>1e-6]
        refs=np.stack([p for _,p in active_parts]).astype(np.float64)
        project=np.linalg.pinv(refs@refs.T)@refs
        high_refs=sosfilt(HIGH_FILTER,refs,axis=-1)
        high_project=np.linalg.pinv(high_refs@high_refs.T)@high_refs
        for offset in ["v3"]+OFFSETS:
            prob=1/(1+np.exp(-np.clip((oldlogits-oldpacked["logitOffset"]) if offset=="v3" else logits-offset,-20,20)))
            est=estimate(spec,prob,len(x),offset=="v3")
            coefficients=project@est
            cut={name:db(1-.85*c) for (name,_),c in zip(active_parts,coefficients)}
            lift={name:db(1+c) for (name,_),c in zip(active_parts,coefficients)}
            target=body+fragments+(boom if kind!="delayed-independent" else 0)
            high_est=sosfilt(HIGH_FILTER,est)
            high_coefficients=high_project@high_est
            high_cut={name:db(1-.85*c) for (name,p),c in zip(active_parts,high_coefficients)
                      if v4.rms(sosfilt(HIGH_FILTER,p))>1e-5}
            high_error_change=None
            if np.max(abs(target),initial=0)>1e-6:
                target_refs=np.stack((target,x-target)).astype(np.float64)
                total=np.linalg.pinv(target_refs@target_refs.T)@target_refs@est
                cut["target"]=db(1-.85*total[0]);lift["target"]=db(1+total[0])
                high_target=sosfilt(HIGH_FILTER,target)
                high_error_change=db(v4.rms(high_target-high_est)/v4.rms(high_target))
            wet=x-.85*est
            residual=wet-((refs.T*(1-.85*coefficients)).sum(axis=1))
            results[str(offset)].append(dict(case=number,kind=kind,reduceDb=cut,boostDb=lift,
                highBandReduceDb=high_cut,highBandErrorChangeDb=high_error_change,
                residualDbRelativeMix=db(v4.rms(residual)/v4.rms(x)),**movement(wet,x)))
        if number%16==0:print("calibration",number+1,flush=True)
    def median(rows,name):
        values=[r["reduceDb"][name] for r in rows if name in r["reduceDb"]]
        return float(np.median(values)) if values else None
    summaries=[]
    for offset,rows in results.items():
        positive=[r for r in rows if r["kind"] in ("compound","gunfire")]
        compound=[r for r in rows if r["kind"]=="compound"]
        independent=[r for r in rows if r["kind"] in ("independent","real-explosion")]
        pure=[r for r in rows if r["kind"]=="real-explosion"]
        independent_tails=[r for r in rows if r["kind"]=="independent"]
        clean=[r for r in rows if r["kind"] in ("clean","real-bed","percussion")]
        later=[r for r in rows if r["kind"]=="delayed-independent"]
        hf_fragments=[r["highBandReduceDb"]["fragments"] for r in compound if "fragments" in r["highBandReduceDb"]]
        summaries.append(dict(offset=offset,targetDb=median(positive,"target"),bedDb=median(positive,"bed"),
            bodyDb=median(compound,"body"),fragmentsDb=median(compound,"fragments"),linkedBoomDb=median(compound,"boom"),
            compoundTargetDb=median(compound,"target"),independentExplosionDb=median(independent,"bed"),
            pureExplosionDb=median(pure,"bed"),pureExplosionWorstAbsDb=max(abs(r["reduceDb"]["bed"]) for r in pure),
            independentTailDb=median(independent_tails,"bed"),independentTailWorstAbsDb=max(abs(r["reduceDb"]["bed"]) for r in independent_tails),
            independentExplosionP95AbsDb=float(np.percentile([abs(r["reduceDb"]["bed"]) for r in independent],95)),
            independentExplosionWorstAbsDb=max(abs(r["reduceDb"]["bed"]) for r in independent),
            fragmentsAbove8kHzDb=float(np.median(hf_fragments)) if hf_fragments else None,
            compoundAbove8kHzErrorChangeDb=float(np.median([r["highBandErrorChangeDb"] for r in compound])),
            delayedExplosionDb=median(later,"boom"),
            cleanChanged3dbPercent=100*sum(r["changed3db"] for r in clean)/sum(r["activeFrames"] for r in clean),
            targetSixDb=sum(r["reduceDb"]["target"]<=-6 for r in positive),
            jointTargetSixBedOne=sum(r["reduceDb"]["target"]<=-6 and abs(r["reduceDb"].get("bed",float("inf")))<=1 for r in positive),
            positives=len(positive),positivesWithBed=sum("bed" in r["reduceDb"] for r in positive)))
    # Fixed before any final QA: keep independent explosions and mixed background
    # within one dB in the median; the 95th-percentile explosion budget is two dB.
    # Among feasible settings maximize target attenuation. If none is feasible,
    # minimize normalized constraint excess, then target attenuation; retain FAIL.
    def rank(row):
        excess=max(0,abs(row["bedDb"])-1)+max(0,abs(row["independentExplosionDb"])-1)+max(0,abs(row["delayedExplosionDb"])-1)+max(0,row["independentExplosionP95AbsDb"]/2-1)+max(0,row["cleanChanged3dbPercent"]/5-1)
        if percussion and row["offset"]!="v3":
            preservation=next(p for p in percussion["candidates"] if p["offset"]==row["offset"])
            excess+=sum(max(0,p["p95AbsPulseDb"]-1)+max(0,p["worstAbsPulseDb"]/3-1)+max(0,p["changed3dbPercent"]-1) for p in preservation["rates"].values())
        return excess,row["targetDb"]
    if percussion:
        for row in summaries:
            row["percussionPreservation"]=next(p for p in percussion["candidates"] if p["offset"]==row["offset"])
    strict=min(summaries[1:],key=rank)
    baseline=summaries[0]
    eligible=[r for r in summaries[1:] if r["targetDb"]<=baseline["targetDb"]+.5
              and r["fragmentsAbove8kHzDb"]<=baseline["fragmentsAbove8kHzDb"]
              and abs(r["bedDb"])<=1 and r["cleanChanged3dbPercent"]<=5
              and abs(r["delayedExplosionDb"])<=1
              and (not percussion or r["percussionPreservation"]["qualifies"])
              and r["independentExplosionP95AbsDb"]<baseline["independentExplosionP95AbsDb"]]
    research=min(eligible,key=lambda r:(r["independentExplosionP95AbsDb"],r["targetDb"])) if eligible else None
    chosen=research if args.selection_mode=="research" and research else strict
    packed["logitOffset"]=float(chosen["offset"])
    v4.save(args.model,packed,True)
    v4.save(args.output,dict(seed=SEED,scope="author-reserved earlier development, no final QA input",manifest=str(args.manifest),caseCount=len(cases),caseInputsSha256=inputs_hash.hexdigest(),percussionEvidence=str(args.percussion_evidence) if percussion else None,modelFile=str(args.model),modelSha256=hashlib.sha256(args.model.read_bytes()).hexdigest(),candidates=summaries,strictSelected=strict,researchSelected=research,selectionMode=args.selection_mode if research or args.selection_mode=="strict" else "strict-fallback-no-research-candidate",selected=chosen,selectionConstraintExcess=rank(chosen)[0],rows=results))
    print(json.dumps(dict(candidates=summaries,strictSelected=strict,researchSelected=research,selected=chosen),indent=2),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,default=v4.MANIFEST)
    parser.add_argument("--model",type=Path,default=v4.MODEL)
    parser.add_argument("--output",type=Path,default=v4.EVIDENCE/"training-calibration.json")
    parser.add_argument("--selection-mode",choices=("strict","research"),default="strict")
    parser.add_argument("--percussion-evidence",type=Path)
    main(parser.parse_args())
