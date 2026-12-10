"""Register held-apart development mixtures before measuring the component preview."""
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile

from context_stems import music
from layered_stems import RATE, ROOT, decode, digest, json_write, put, taper

OUT = ROOT / 'eval/component-preview'
WORK = ROOT / 'work/component-preview-qa'
MANIFEST = OUT / 'inputs.json'


def read(path):
    return json.loads((ROOT / path).read_bytes())


def load_sources():
    pool = {r['id']:dict(title=r['title'], author=r['author'], url=r['url'], license=r['license'],
                          file=r['file'], sha256=r['sha256']) for r in read('eval/selective-context/acquired-sources.json')}
    for folder, manifest, ids in [
        ('fixtures/r4-dev', 'sources.json', {'351963','364662'}),
        ('fixtures/r5-supplement', 'all-sources.json', {'67307','330847'}),
    ]:
        for r in read(Path(folder) / manifest):
            name = str(r.get('id',r.get('freesoundId')))
            if name in ids:
                pool[name] = dict(title=r['title'], author=r['author'], url=r['source'], license=r['license'],
                                  file=f"{folder}/{r['file']}", sha256=r['sha256'])
    assert set(pool)=={'855654','519623','210102','811927','351963','364662','67307','330847'}
    return pool


def scaled(x, peak):
    return peak*x/np.max(abs(x))


def crop(x, duration, lead):
    start = int(np.clip(np.argmax(abs(x))-round(lead*RATE),0,max(0,len(x)-round(duration*RATE))))
    return taper(x[start:start+round(duration*RATE)].copy(),.5), start


def prepare():
    OUT.mkdir(parents=True,exist_ok=True)
    WORK.mkdir(parents=True,exist_ok=True)
    sources = load_sources()
    inputs = {k:decode(ROOT/r['file'],r['sha256']) for k,r in sources.items()}
    clips, edits = {}, {}
    for key,duration,lead in [('855654',.22,.004),('519623',.29,.004),('210102',.19,.004),
                              ('811927',.56,.006),('351963',.51,.006),('364662',.38,.008)]:
        clips[key],start=crop(inputs[key],duration,lead)
        edits[key]={'startSampleAt48k':start,'frames':len(clips[key]),'edgeFadeMs':.5}
    n=RATE*5
    cases=[]
    def save(name, parts, events, source_ids, modes):
        mixture=sum(parts.values())
        assert np.max(abs(mixture)) < .95
        p=WORK/(name+'.wav')
        wavfile.write(p,RATE,np.rint(32767*mixture).astype('<i2'))
        np.savez(WORK/(name+'.npz'),**parts)
        cases.append({'name':name,'durationSec':len(mixture)/RATE,'inputSha256':digest(p),
            'sourceIds':source_ids,'events':events,'modes':modes,
            'stemPeaks':{k:float(np.max(abs(v))) for k,v in parts.items()}})
    for scene,gun,boom,voice,music_index in [
        ('quiet-rifle','855654','811927','67307',0),('barrage','519623','351963','330847',1)
    ]:
        # Each bed plays continuously, the leading event occurs before other target classes.
        # Peak amplitudes deliberately keep the first gunshot well below the previous 0.25 ceiling.
        parts={'speech':scaled(taper(inputs[voice][RATE:RATE+n].copy(),5),.21),
               'music':scaled(music(music_index,n),.13),
               'gunshot':np.zeros(n),'fragment':np.zeros(n),'explosion':np.zeros(n)}
        events=[]
        def place(k,clip,at,peak):
            x=scaled(clips[clip],peak)
            put(parts[k],x,at)
            events.append({'class':k,'start':at,'end':at+len(x)/RATE,'sourceId':clip})
        if scene=='quiet-rifle':
            for at in (.92,1.39,1.54,1.69,2.62):
                place('gunshot',gun,at,.085)
                place('fragment','210102',at+.073,.060)
            for at in (1.76,3.31):
                place('explosion',boom,at,.12)
        else:
            for at in (.87,1.91,3.24):
                place('explosion',boom,at,.105)
            for at in (1.23,1.41,2.48,2.65):
                place('gunshot',gun,at,.095)
                place('fragment','210102',at+.078,.067)
        save(scene,parts,events,[gun,boom,'210102',voice,'procedural-music'],
             ['reduce','mute','gun-only','unselected','legacy'])
        if scene=='quiet-rifle':
            save('clean-bed',{k:v for k,v in parts.items() if k in ('speech','music')},[],
                 [voice,'procedural-music'],['reduce','mute','legacy'])
            dog=np.zeros(n)
            for at in (.98,2.02,3.47):put(dog,scaled(clips['364662'],.1),at)
            save('dog-over-bed',{'dog_bark':dog,'speech':parts['speech'],'music':parts['music']},
                 [{'class':'dog_bark','start':t,'end':t+len(clips['364662'])/RATE,'sourceId':'364662'}
                  for t in (.98,2.02,3.47)],['364662',voice,'procedural-music'],['dog-mute','reduce'])
        first='gunshot' if scene=='quiet-rifle' else 'explosion'
        name='quiet-gunshot-alone' if first=='gunshot' else 'quiet-cannon-alone'
        key=gun if first=='gunshot' else boom
        standalone=np.zeros(2*RATE)
        put(standalone,scaled(clips[key],.085),.72)
        save(name,{first:standalone},[{'class':first,'start':.72,'end':.72+len(clips[key])/RATE,'sourceId':key}],
             [key],['reduce','mute','legacy'])
    json_write(MANIFEST,{'protocol':'source-reserved new lower-level overlays and controls','sampleRate':RATE,
        'cases':cases,'sources':sources,'edits':edits,'music':'Deterministic procedural harmonic / percussion accompaniment from context_stems.music, indexed 0/1. Speech extracted at 1–6 s of the identified dev source. Each target uses an input-only peak-aligned excerpt, .5 ms boundary fade, specified peak and placements.',
        'limits':'Existing licensed development sources. All eight source IDs and authors reserved before fitting the new component model. Different arrangements from earlier dev scenes; no protected release holdout use. Casing ring is a proxy for a sharp fragment. Independent recordings, not separate stems of a live YouTube program.'})
    print(digest(MANIFEST),len(cases))


if __name__=='__main__':
    prepare()
