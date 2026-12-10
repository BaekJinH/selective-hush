"""Select a per-bin bias using the reserved earlier-development authors at 48 kHz."""
import hashlib
import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch
from scipy.signal import resample_poly


def import_file(name, filename):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(filename))
    module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


v3=import_file("layered","train-layered-gunshot.py")
v2=import_file("prior","calibrate-selective-mask.py")
N=1024
H=512
RATE=48000
WINDOW=np.sin(np.pi*(np.arange(N)+.5)/N).astype(np.float32)
OFFSETS=[-.8,0,.8,1.6,2.4,3.2]
SEED=988169


def interp(x, positions):
    pos=np.minimum(x.shape[-1]-1,positions)
    lo=pos.astype(int)
    return x[...,lo]+(pos-lo).astype(np.float32)*(x[...,np.minimum(lo+1,x.shape[-1]-1)]-x[...,lo])


def prepare(x,net,old):
    # First transform corresponds to a 50%-zero historical window, like live processing.
    frames=np.lib.stride_tricks.sliding_window_view(np.pad(x,(H,N+4*H)),N)[::H]
    spec=np.fft.rfft(frames*WINDOW).astype(np.complex64)
    m=interp(abs(spec)/N,np.arange(129)*62.5*N/RATE)
    with torch.no_grad():
        logits=net(torch.from_numpy(v3.inputs(m)[None].astype(np.float32)))[0].numpy()
        p=old(torch.from_numpy(np.log1p(750*m)[None].astype(np.float32)))[0].numpy()
    return spec,logits,p,m


def ridge_fraction(m):
    # A narrow component with measurable magnitude both before and after the
    # current frame is more likely to be a sustained partial. Protect only its
    # excess over four adjacent physical-frequency bands.
    buf=np.pad(m,((4,4),(0,0)))
    past=.5*(buf[:-8]+buf[2:-6]); future=.5*(buf[6:-2]+buf[8:])
    frequency=np.pad(m,((0,0),(4,4)),mode="edge")
    local=.25*(frequency[:,:-8]+frequency[:,2:-6]+frequency[:,6:-2]+frequency[:,8:])
    return np.maximum(0,np.minimum(m,np.minimum(past,future))-local)/(m+1e-7)


def reconstruct(spec,prob,n,native):
    freqs=np.arange(N//2+1)*RATE/N
    mask=interp(prob,freqs/62.5)
    if native:
        mix=np.clip((freqs-8000)/1000,0,1).astype(np.float32)
        mask += mix*(prob[:,96:].mean(-1,keepdims=True)-mask)
    frames=np.fft.irfft(spec*mask,n=N,axis=-1).astype(np.float32)*WINDOW
    signal=np.zeros((len(frames)+1,H),np.float32)
    signal[:-1]+=frames[:,:H];signal[1:]+=frames[:,H:]
    return signal.ravel()[H:H+n]


def energy(x):
    return np.mean(x[:len(x)//480*480].reshape(-1,480)**2,axis=1)


def main(compare_ridges):
    torch.set_num_threads(2)
    packed=v3.earlier.read(v3.MODEL)
    net=v3.load_weights(packed)
    previous=v3.earlier.read(v3.earlier.OUT)
    old=v2.load_net(previous)
    roster=v3.earlier.read(v3.ROSTER)["sources"]
    bank=v3.earlier.load_audio(roster,"validation")
    rng=np.random.default_rng(SEED)
    pairs=[]
    # Alternate generated firearm-only and compound scenes. All random generation
    # uses the same reserved source set; no released evaluation waveform is used.
    while len(pairs)<128:
        layered=len(pairs)%2==0
        s,b=v3.scene(bank,rng,active=True,layered=layered)
        if max(abs(s))>.001 and max(abs(b))>.001:
            pairs.append((s,b,"layered" if layered else "gunfire"))
    cases=[(None,b,"clean") for b in bank["bed"]]+pairs
    controls=[(off,ridges) for ridges in ([False,True] if compare_ridges else [False]) for off in OFFSETS]
    stats={name:dict(cleanFrames=0,changed=0,rows=[]) for name in ["v2"]+controls}
    for j,(s,b,kind) in enumerate(cases):
        if s is not None: s=resample_poly(s,3,1)
        b=resample_poly(b,3,1)
        x=b if s is None else b+s
        spec,logits,prior,magnitude=prepare(x,net,old)
        ridge=ridge_fraction(magnitude)
        if s is None:
            e=energy(b); active=e>=1e-6
        else:
            active=abs(s)>max(abs(s))*.01
            refs=np.stack([s[active],b[active]]).astype(np.float64)
            project=np.linalg.solve(refs@refs.T,refs)
        for key,r in stats.items():
            if key=="v2":
                gate=previous["gate"]
                u=np.clip((prior[:,-1]-gate["lower"])/gate["width"],0,1)
                prob=np.maximum(0,(prior[:,:-1]-gate["maskFloor"])/(1-gate["maskFloor"]))*(u*u*(3-2*u))[:,None]
            else:
                off, protect = key
                prob=1/(1+np.exp(-np.clip(logits-off,-20,20)))
                if protect: prob*=1-ridge
            est=reconstruct(spec,prob,len(x),key!="v2")
            if s is None:
                g=10*np.log10(np.maximum(energy(x-.85*est),1e-16)/np.maximum(e,1e-16))
                r["cleanFrames"]+=int(active.sum())
                r["changed"]+=int(np.sum(active & (abs(g)>3)))
            else:
                # Linear stem projection pre final protective headroom mixer.
                # The packaged browser measurements include headroom management.
                p=project@est[active]
                cut=20*np.log10(np.maximum(1e-12,abs(1-.85*p)))
                lift=20*np.log10(np.maximum(1e-12,abs(1+p)))
                r["rows"].append(dict(kind=kind,shotDb=float(cut[0]),bedDb=float(cut[1]),
                                      boostShotDb=float(lift[0]),boostBedDb=float(lift[1])))
        if j%16==0: print("calibration",j+1,flush=True)
    rows=[]
    def agg(group):
        fields=["shotDb","bedDb","boostShotDb","boostBedDb"]
        out={k:float(np.median([r[k] for r in group])) for k in fields}
        return dict(**out,pairs=len(group),medianAbsBedDb=float(np.median([abs(r["bedDb"]) for r in group])),
                    gunSixDb=int(sum(r["shotDb"]<=-6 for r in group)),bedWithinOneDb=int(sum(abs(r["bedDb"])<=1 for r in group)))
    for key,r in stats.items():
        off,protect=(key,False) if key=="v2" else key
        rows.append(dict(setting=off,protectRidges=protect,cleanFrames=r["cleanFrames"],changed=r["changed"],
                         cleanMovedPercent=100*r["changed"]/r["cleanFrames"],**agg(r["rows"]),
                         compound=agg([a for a in r["rows"] if a["kind"]=="layered"]),
                         report=agg([a for a in r["rows"] if a["kind"]=="gunfire"])))
    def rank(r):
        excess=max(0,r["cleanMovedPercent"]/5-1)+max(0,r["medianAbsBedDb"]-1)
        return (excess,r["shotDb"])
    chosen=min(rows[1:],key=rank)
    packed["logitOffset"]=chosen["setting"]
    packed["protectRidges"]=chosen["protectRidges"]
    v3.earlier.save(v3.MODEL,packed,compact=True)
    digest=hashlib.sha256(v3.MODEL.read_bytes()).hexdigest()
    v3.earlier.save(v3.EVIDENCE/"earlier-dev-calibration.json",dict(seed=SEED,modelSha256=digest,
                    cleanSeconds=sum(len(b)/16000 for b in bank["bed"]),nativeRate=RATE,
                    offsets=OFFSETS,candidates=rows,selected=chosen))
    # Materialize the actual roster in the model credit file. Existing audio
    # citations and partitions match v2; only the training transformations change.
    header=["Selective Hush contextual gunshot mask v3","Model JSON SHA-256: "+digest,"",
            "Locally trained on the credited earlier-development recordings and procedural",
            "speech overlaps, notes, percussion, gunshot bursts, blast tails and metallic impacts.",
            "Original audio is excluded. The learned weights and offline metadata are packaged.",""]
    for part in ("train","validation"):
        header.extend([part,""])
        selected={r["source"]:r for r in roster if r["partition"]==part}
        for src,r in sorted(selected.items()):
            header.extend([r["title"]+" — "+r["author"],src+"  |  "+r["license"],""])
    v3.earlier.NOTICE.write_text("\n".join(header),encoding="utf8",newline="\n")
    parity(net,chosen["setting"],chosen["protectRidges"],digest)
    print(json.dumps(chosen),digest,flush=True)


def parity(net,offset,protect,digest):
    cases=[]
    for native,n in [(16000,256),(48000,1024)]:
        k=np.arange(n//2+1)
        hz=k*native/n
        frames=[]
        for t in range(64):
            age=t%13
            attack=np.exp(-age/1.8) if t>=13 else 0
            background=.008*np.exp(-((hz-(430+24*np.sin(t*.15)))/80)**2)+.00007
            burst=attack*(.042*np.exp(-hz/850)+.006*np.exp(-((hz-2700)/1900)**2))
            burst*=.45+.55*np.sin(.23*k+.39*t)**2
            frames.append(n*(background+burst))
        frames=np.stack(frames)
        m=interp(frames/n,np.arange(129)*62.5*n/native)
        with torch.no_grad():
            logits=net(torch.from_numpy(v3.inputs(m)[None].astype(np.float32)))[0].numpy()
        probabilities=1/(1+np.exp(-np.clip(logits-offset,-20,20)))
        if protect: probabilities*=1-ridge_fraction(m)
        # Select an active slice so a port that emits all zeroes fails.
        anchor=24+int(np.argmax(probabilities[24:59].mean(-1)))
        prob=probabilities[anchor]
        out=interp(prob,hz/62.5)
        blend=np.clip((hz-8000)/1000,0,1)
        out+=blend*(np.mean(prob[96:])-out)
        ids=[0,5,19,37,71,103,n//2]
        assert max(out[ids])>.05
        cases.append(dict(rate=native,n=n,inputFrames=anchor+5,indices=ids,expected=out[ids].tolist()))
    v3.earlier.save(Path("packages/engine/test/selective/layered-mask-parity.json"),dict(modelSha256=digest,cases=cases))


def waveform_check():
    """Measure frozen pre-mixer reconstruction error on exactly the ranked author-held pairs."""
    torch.set_num_threads(2)
    packed=v3.earlier.read(v3.MODEL)
    prior_model=v3.earlier.read(v3.earlier.OUT)
    net=v3.load_weights(packed)
    old=v2.load_net(prior_model)
    bank=v3.earlier.load_audio(v3.earlier.read(v3.ROSTER)["sources"],"validation")
    rng=np.random.default_rng(SEED)
    rows=[]
    while len(rows)<128:
        compound=len(rows)%2==0
        s,b=v3.scene(bank,rng,active=True,layered=compound)
        if max(abs(s))<=.001 or max(abs(b))<=.001: continue
        s=resample_poly(s,3,1); b=resample_poly(b,3,1)
        x=s+b
        spec,logits,prior,m=prepare(x,net,old)
        gate=prior_model["gate"]
        u=np.clip((prior[:,-1]-gate["lower"])/gate["width"],0,1)
        old_prob=np.maximum(0,(prior[:,:-1]-gate["maskFloor"])/(1-gate["maskFloor"]))*(u*u*(3-2*u))[:,None]
        new_prob=1/(1+np.exp(-np.clip(logits-packed["logitOffset"],-20,20)))
        if packed["protectRidges"]: new_prob*=1-ridge_fraction(m)
        active=abs(s)>max(abs(s))*.01
        refs=np.stack([s[active],b[active]]).astype(np.float64)
        proj=np.linalg.solve(refs@refs.T,refs)
        row={"index":len(rows),"compound":compound}
        for name,prob in [("v2",old_prob),("v3",new_prob)]:
            y=x-.85*reconstruct(spec,prob,len(x),name=="v3")
            coef=proj@y[active]
            residual=y[active]-coef@refs
            eIdeal=y[active]-(.15*s[active]+b[active])
            db=lambda a,c:float(10*np.log10(max(1e-18,np.mean(a*a))/max(1e-18,np.mean(c*c))))
            row[name]=dict(residualVsBedDb=db(residual,b[active]),
                           idealErrorVsUnprocessedDb=db(eIdeal,.85*s[active]),
                           actualShotDb=float(20*np.log10(max(1e-12,abs(coef[0])))),
                           actualBedDb=float(20*np.log10(max(1e-12,abs(coef[1])))))
        rows.append(row)
    summary={key:{field:float(np.median([row[key][field] for row in rows])) for field in rows[0][key]} for key in ("v2","v3")}
    v3.earlier.save(v3.EVIDENCE/"earlier-dev-waveform.json",
        dict(seed=SEED,modelSha256=hashlib.sha256(v3.MODEL.read_bytes()).hexdigest(),
             sampleRate=RATE,setting=.15,summary=summary,rows=rows))
    print(json.dumps(summary),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare-ridges",action="store_true",help="Compare the predeclared sustained-partial protection on the refined model.")
    parser.add_argument("--parity-only",action="store_true",help="Regenerate the Python runtime comparison for the frozen weights.")
    parser.add_argument("--frozen-waveform",action="store_true",help="Measure reconstruction errors with the frozen network on the same earlier development cases.")
    args=parser.parse_args()
    if args.parity_only:
        packed=v3.earlier.read(v3.MODEL)
        parity(v3.load_weights(packed),packed["logitOffset"],packed["protectRidges"],hashlib.sha256(v3.MODEL.read_bytes()).hexdigest())
    elif args.frozen_waveform:
        waveform_check()
    else:
        main(args.compare_ridges)
