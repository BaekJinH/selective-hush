"""Balanced onset curriculum independent of the exposed browser verification cases."""
import json
import numpy as np
import component_r2_data as prev

tr=prev.tr
WORK=tr.ROOT/"work/component-r3-training"
EVIDENCE=tr.ROOT/"eval/components-r3"
GROUPS=("speech-start","music-start","distractor-start","UI-start","quiet-shot","quiet-boom",
        "quiet-fragment","overlap-shot","overlap-boom","compound","mixed-start","continuous-bed")
TRAIN_SEED,DEV_SEED=8419307,9410105
COUNT=32


def banks():
    tr.EXCLUDED_IDS.update("259758 383796 341043 340534 240273 277596 411542 54253 151178 125348".split())
    tr.EXCLUDED_AUTHORS.update("mnslugger20 deleted_user_7146007 hantorio mickyman5000 kgatto coral_island_studios myak12 kaponja afleetingspeck adeluc4".split())
    original_work=prev.WORK
    try:
        prev.WORK=WORK
        result=prev.open_banks()
    finally:
        prev.WORK=original_work
    roster=json.loads((WORK/"training-sources.json").read_bytes())["roster"]
    for partition,bank in result.items():
        bank["speech-bed"]=[];bank["music-bed"]=[]
        credits=[r for r in roster if r["partition"]==partition and r["group"]=="bed"]
        if len(credits)!=len(bank["bed"]):raise ValueError("bed credits do not align")
        for row,x in zip(credits,bank["bed"]):
            name=row["title"].casefold()
            music=any(word in name for word in ("chopin","orgel","organ","guitar","c7","losing mind","keys with hammer"))
            bank["music-bed" if music else "speech-bed"].append(x)
    return result


def bed_clip(bank,kind,rng):
    x=bank[kind+"-bed"][rng.integers(len(bank[kind+"-bed"]))]
    if len(x)<tr.LENGTH:
        x=np.pad(x,(0,tr.LENGTH-len(x)))
    # Reject near-empty offsets, using only the isolated background rms.
    for _ in range(6):
        j=rng.integers(max(1,len(x)-tr.LENGTH+1));y=x[j:j+tr.LENGTH]
        if tr.rms(y)>.004:break
    return tr.unit(y)


def ui_chime(rng):
    n=tr.LENGTH
    x=np.zeros(n,"f")
    # Common short tonal interface notes and percussive accompaniment are
    # deliberately retained as unselected controls.
    for i in range(rng.integers(2,6)):
        start=0 if i==0 else int(rng.uniform(.005,.22)*tr.RATE)
        freq=rng.uniform(120,1900)
        t=np.arange(n-start)/tr.RATE
        env=(1-np.exp(-t/rng.uniform(.001,.014)))*np.exp(-t/rng.uniform(.025,.13))
        x[start:]+=rng.uniform(.3,1)*env*(np.sin(2*np.pi*freq*t)+.25*np.sin(5*np.pi*freq*t))
    return tr.unit(x)


def place(x,start,fade):
    y=np.zeros(tr.LENGTH,"f")
    n=min(len(y)-start,len(x))
    if n<=0:return y
    y[start:start+n]=x[:n]
    f=min(n,fade)
    if f:y[start:start+f]*=np.linspace(0,1,f)
    return y


def scene(bank,rng,kind,augment):
    start=round(tr.RATE*rng.uniform(.025,.196))
    # Identical leading silence range, attack-envelope and absolute amplitude
    # distributions are available to selected and unselected solo events.
    fade=0 if rng.random()<.48 else round(tr.RATE*10**rng.uniform(-3.6,-1.23))
    amplitude=10**rng.uniform(-2.15,-.22)
    bed=np.zeros(tr.LENGTH,"f");stems={}
    bed_kind="music" if rng.random()<.5 else "speech"
    bg=bed_clip(bank,bed_kind,rng)
    if rng.random()<.54:
        bg=tr.unit(bg+rng.uniform(.3,.95)*bed_clip(bank,"music" if bed_kind=="speech" else "speech",rng))
    if kind in ("speech-start","music-start","continuous-bed","UI-start","distractor-start"):
        if kind=="UI-start":x=ui_chime(rng)
        elif kind=="distractor-start":
            c=rng.choice(tr.IDS[3:]);x=tr.pick_event(bank,c,rng)
            stems[c]=place(x,start,fade)*amplitude
            return bed,stems
        elif kind=="continuous-bed":x=bg;start=0;fade=0
        else:x=bed_clip(bank,kind.split("-")[0],rng)
        return place(x,start,fade)*amplitude,{}
    if kind.startswith("quiet-"):
        cls={"quiet-shot":"gunshot","quiet-boom":"explosion","quiet-fragment":"fragment"}[kind]
        stems[cls]=amplitude*place(prev.impact(bank,cls,rng,augment),start,fade)
        if rng.random()<.26:bed=bg*amplitude*rng.uniform(.005,.023)
        return bed,stems
    bed=place(bg,start if kind=="mixed-start" else 0,fade if kind=="mixed-start" else 0)*amplitude
    categories=list(tr.IDS[:3]) if kind.startswith(("compound","mixed-")) else ["gunshot" if kind=="overlap-shot" else "explosion"]
    for i,c in enumerate(categories):
        x=prev.impact(bank,c,rng,augment)
        at=start+(round(rng.uniform(.002,.06)*tr.RATE) if i else 0)
        y=place(x,at,fade if i==0 else 0)
        scale=10**rng.uniform(-.58,.53)*max(tr.rms(bed),.0003)/max(tr.rms(x),.005)
        stems[c]=min(4.,scale)*y
    if augment and rng.random()<.25:
        c=rng.choice(tr.IDS[3:])
        stems[c]=place(tr.pick_event(bank,c,rng),start+round(.017*tr.RATE),fade)*amplitude
    sc=min(1,.95/max(.001,np.max(abs(bed+sum(stems.values(),0)))))
    return bed*sc,{c:v*sc for c,v in stems.items()}


def development(bank):
    rng=np.random.default_rng(DEV_SEED)
    for kind in GROUPS:
        for _ in range(COUNT):
            yield kind,*scene(bank,rng,kind,False)
