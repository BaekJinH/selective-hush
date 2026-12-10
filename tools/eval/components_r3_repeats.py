"""Build labelled exact-effect development mixtures from the old author-disjoint dev roster."""
import importlib.util
import json
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("oracle", Path(__file__).with_name("component-oracle.py"))
oracle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oracle)
ROOT = oracle.ROOT
WORK = ROOT / "work/components-r3-repeat-dev"
RATE = 48000


def main():
    rng = np.random.default_rng(819746)
    WORK.mkdir(parents=True, exist_ok=True)
    rows = [r for r in json.loads(oracle.ROSTER.read_bytes())["roster"] if r["partition"] == "validation"]
    effects = [r for r in rows if r["group"] in ("explosion", "gunshot")]
    speech = [r for r in rows if r["title"].startswith(oracle.SPEECH)]
    music = [r for r in rows if r["title"].startswith(oracle.MUSIC)]
    waves = {r["sha256"]:oracle.load(r) for r in effects+speech+music}
    cases=[]
    for idx,row in enumerate(effects):
        sound=waves[row["sha256"]]
        peak=np.argmax(abs(sound))
        sound=sound[max(0,peak-int(.135*RATE)):peak+int(.29*RATE)].astype("f").copy()
        first=np.flatnonzero(abs(sound)>=max(abs(sound))*.012)[0]
        sound=sound[first:]/max(abs(sound))
        sound.astype("<f4").tofile(WORK/f"ref-{idx}.f32")
        for env in ("isolated","mixed","mixed-quiet","clean","truncated"):
            voice,track=rng.choice(speech),rng.choice(music)
            v=oracle.background_segment(waves[voice["sha256"]],rng)
            m=oracle.background_segment(waves[track["sha256"]],rng)
            bed=np.zeros(RATE,dtype="f") if env=="isolated" else (.035*v/oracle.rms(v)+.025*m/oracle.rms(m)).astype("f")
            target=np.zeros(RATE,dtype="f")
            at=round(rng.uniform(.15,.21)*RATE)
            if env!="clean":
                gain=.12 if env=="isolated" else min(.6,oracle.rms(bed[at:at+len(sound)])/oracle.rms(sound)*(0.25 if env=="mixed-quiet" else 1))
                n=len(sound) if env!="truncated" else len(sound)//3
                target[at:at+n]=gain*sound[:n]
            key=f"{idx}-{env}"
            bed.astype("<f4").tofile(WORK/f"{key}-bed.f32")
            target.tofile(WORK/f"{key}-target.f32")
            cases.append(dict(key=key,ref=f"ref-{idx}.f32",env=env,start=at,source=row["source"],
                              speech=voice["source"],music=track["source"],end=at+len(sound)))
    # A low note or a monotonic attack can share a short prefix with an
    # unrelated sound. Include sample-accurate and wrong-prefix-only controls.
    count=18000
    time=np.arange(count)/RATE
    for index in range(6):
        osc=np.sin(2*np.pi*(75+57*index)*time + .18*np.sin(8*np.pi*time))
        rng_noise=rng.normal(size=count)
        click=np.convolve(rng_noise, np.ones(8)/8,mode="same")
        shape=(1-np.exp(-time/(.007+.002*index)))*np.exp(-time/.11)
        sound=(osc+(.12+index*.012)*click*(time>.014))*shape
        sound=(sound/max(abs(sound))).astype("f")
        ref=f"percussive-{index}.f32";sound.tofile(WORK/ref)
        for condition in ("slow-confirmed","similar-note"):
            voice,track=rng.choice(speech),rng.choice(music)
            v=oracle.background_segment(waves[voice["sha256"]],rng)
            m=oracle.background_segment(waves[track["sha256"]],rng)
            bed=(.025*v/oracle.rms(v)+.021*m/oracle.rms(m)).astype("f")
            target=np.zeros(RATE,dtype="f")
            at=9505+index*137
            if condition=="slow-confirmed":
                target[at:at+len(sound)]=sound*.11
            else:
                # Shares nominal fundamental but has a different phase, decay,
                # onset time and no stochastic tail from the registered effect.
                bed[at:at+count]+=(np.sin(2*np.pi*(75+57*index)*time+.22)*np.exp(-time/.19)*.10).astype("f")
            key=f"soft-{index}-{condition}"
            bed.tofile(WORK/f"{key}-bed.f32");target.tofile(WORK/f"{key}-target.f32")
            cases.append(dict(key=key,ref=ref,env=condition,start=at,source="generated resonant effect",
                              speech=voice["source"],music=track["source"],end=at+len(sound)))
    (WORK/"conditions.json").write_text(json.dumps(cases,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
