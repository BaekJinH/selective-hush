"""Prepare source-registered, model-unseen gunfire context checks at 48 kHz.

No estimator is imported. Source selection and deterministic mixing happen before
the candidate's final capture. The two speech recordings were earlier diagnostic
backgrounds, never model training; the four effects are newly acquired sources.
"""
import argparse
import json
import re
import urllib.request
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from layered_stems import ROOT, RATE, decode, digest, json_write, put, rms, taper

WORK = ROOT / 'work/context-chrome'
EVIDENCE = ROOT / 'eval/selective-context'
INPUT = EVIDENCE / 'inputs.json'
SECONDS = 8
SOURCES = [
    dict(id='855654', author='serøutōnin//deprivəd', title='An automatic rifle being shot once // punchy sounding',
         url='https://freesound.org/people/ser%C3%B8ut%C5%8Dnin--depriv%C9%99d/sounds/855654/', license='CC0-1.0'),
    dict(id='519623', author='nathanchurchyard', title='gunshots.mp3',
         url='https://freesound.org/people/nathanchurchyard/sounds/519623/', license='CC0-1.0'),
    dict(id='210102', author='GrayJoy', title='Brass bullet shell casing drop onto concrete, multiple takes',
         url='https://freesound.org/people/GrayJoy/sounds/210102/', license='CC0-1.0'),
    dict(id='811927', author='claywh', title='explosion',
         url='https://freesound.org/people/claywh/sounds/811927/', license='CC0-1.0'),
]
TAGS = ('body', 'debris', 'blast', 'independentBlast', 'speech', 'music')


def acquire():
    folder = WORK / 'sources'
    folder.mkdir(parents=True, exist_ok=True)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    acquired = []
    for row in SOURCES:
        page = folder / (row['id'] + '.html')
        if not page.exists():
            request = urllib.request.Request(row['url'], headers={'User-Agent':'SelectiveHush local evaluation'})
            page.write_bytes(urllib.request.urlopen(request, timeout=40).read())
        html = page.read_text(encoding='utf8')
        links = re.findall(r'https[^\s"<>]+-hq\.mp3', html)
        if not links:
            raise RuntimeError('Official HQ preview missing: ' + row['id'])
        link = next(u for u in links if '/' + row['id'] + '_' in u).replace('&amp;', '&')
        dest = folder / (row['id'] + '-hq.mp3')
        if not dest.exists():
            dest.write_bytes(urllib.request.urlopen(link, timeout=40).read())
        acquired.append({**row, 'retrievedDate':'2026-11-11', 'previewUrl':link,
                         'file':dest.relative_to(ROOT).as_posix(), 'sha256':digest(dest),
                         'pageSha256':digest(page)})
        print(row['id'], digest(dest), flush=True)
    json_write(EVIDENCE / 'acquired-sources.json', acquired)


def excerpt(x, duration, lead=.004):
    """Pick the highest-energy 10 ms attack by an input-only rule."""
    size = round(duration * RATE)
    power = np.convolve(x*x, np.ones(480)/480, mode='valid')
    at = max(0, int(np.argmax(power))-round(lead*RATE))
    at = min(at, max(0, len(x)-size))
    result = x[at:at+size].copy()
    return taper(result, 1), {'startSample':at, 'frames':len(result), 'fadeMs':1}


def music(index, n):
    """New procedural music with bright cymbals and sustained upper harmonics."""
    rng = np.random.default_rng(2026111100+index)
    y = np.zeros(n)
    for j, sec in enumerate(np.arange(0, n/RATE-.5, .36+.027*index)):
        length = min(n-round(sec*RATE), round(.7*RATE))
        t = np.arange(length)/RATE
        pitch = (174.614 if index == 0 else 220) * 2**([0,4,7,11,7,4,2,5][j%8]/12)
        z = sum(np.sin(2*np.pi*pitch*h*t+rng.uniform(-3,3))/h**1.25 for h in range(1,32))
        z *= np.minimum(1,t/.012)*np.exp(-t/.19)
        if j % 3 == 0:
            hat = sosfilt(butter(2,5000,fs=RATE,btype='highpass',output='sos'),rng.normal(size=length))
            z += .18*hat*np.exp(-t/.08)*np.minimum(1,t/.002)
        put(y,z,sec,.25)
    return taper(y, 5)


def prepare():
    rows = json.loads((EVIDENCE/'acquired-sources.json').read_bytes())
    pool = {r['id']:decode(ROOT/r['file'],r['sha256']) for r in rows}
    training = json.loads((ROOT/'eval/selective/gunshot-training.json').read_bytes())['sources']
    previous_authors = {x['author'].casefold() for x in training}
    assert not ({r['author'].casefold() for r in rows} & previous_authors)
    # Source-ID exclusion inspects only manifests, never any protected PCM or score.
    source_ids = {r['id'] for r in rows}
    for file in (ROOT/'fixtures').rglob('*.json'):
        if 'holdout' in str(file):
            raw = file.read_text(encoding='utf8')
            assert not any(re.search(r'(?:/|\"|-)'+i+r'(?:/|\"|\.)',raw) for i in source_ids), file
    voices = {s['id']:s for s in json.loads((ROOT/'fixtures/r5-supplement/all-sources.json').read_bytes())}
    scenes=[]; edits={}; raw_by_scene={}
    for index, gun_id in enumerate(('855654','519623')):
        name = ('rifle-linked','burst-and-independent')[index]
        n = SECONDS*RATE
        tracks = {tag:np.zeros(n) for tag in TAGS}
        gun, gun_edit = excerpt(pool[gun_id], .30 if index==0 else .45)
        case, casing_edit = excerpt(pool['210102'], .18)
        boom, boom_edit = excerpt(pool['811927'], .90)
        voice_id = ('67307','330847')[index]
        v=voices[voice_id]
        assert v['author'].casefold() not in previous_authors
        voice=decode(ROOT/'fixtures/r5-supplement'/v['file'],v['sha256'])
        start=RATE//2
        tracks['speech']=taper(voice[start:start+n].copy(),5)
        assert len(tracks['speech'])==n
        tracks['music']=music(index,n)
        onsets=([.71,.825,.951,1.084,1.207,1.331,2.42,2.561,2.696,2.842]
                if index==0 else [.75,.922,1.107,1.291,1.479,1.663,2.70,2.895,3.078])
        for j,sec in enumerate(onsets):
            put(tracks['body'],gun,sec,.85+.15*((j*7)%5)/4)
            put(tracks['debris'],case,sec+.045+(j%3)*.008)
        for sec in (onsets[4]+.07,onsets[-1]+.09):
            put(tracks['blast'],boom,sec)
        if index==1:
            # More than a second after the last associated boom ends. This is
            # a background event even though it uses the same exact waveform.
            put(tracks['independentBlast'],boom,5.5)
        for tag,level in (('body',.13),('debris',.05),('blast',.07),('independentBlast',.11),('speech',.065),('music',.045)):
            mask=abs(tracks[tag])>1e-6
            if np.any(mask): tracks[tag]*=level/rms(tracks[tag][mask])
        factor=.38/np.max(abs(sum(tracks.values())))
        tracks={k:y*factor for k,y in tracks.items()}
        raw_by_scene[name]=tracks
        scenes.append((name,'compound',tracks,onsets))
        no_report={k:(np.zeros_like(y) if k=='body' else y.copy()) for k,y in tracks.items()}
        scenes.append((name+'-without-report','counterfactual',no_report,[]))
        edits[name]={'gunSource':gun_id,'gunCrop':gun_edit,'casingCrop':casing_edit,'boomCrop':boom_edit,
                     'speech':{**v,'originalCropSeconds':[.5,8.5]},'commonPeakFactor':factor,
                     'independentBlastSeconds':[5.5,6.4] if index==1 else []}
    base=raw_by_scene['rifle-linked']
    for key in ('body','debris','speech','music'):
        scenes.append(('only-'+key,'control',{key:base[key]},[]))
    isolated=np.zeros(SECONDS*RATE)
    boom=pool['811927']
    put(isolated,boom,.7,.28/max(abs(boom)))
    scenes.append(('only-unrelated-explosion','control',{'independentBlast':isolated},[]))
    entries=[]
    for name,group,tracks,onsets in scenes:
        wave=sum(tracks.values())
        assert np.max(abs(wave))<.9
        path=WORK/(name+'.wav')
        wavfile.write(path,RATE,np.rint(wave*32767).astype('<i2'))
        np.savez(WORK/(name+'.npz'),**tracks)
        entries.append({'name':name,'group':group,'onsets':onsets,'durationSeconds':len(wave)/RATE,
                        'inputSha256':digest(path),'referenceSha256':digest(WORK/(name+'.npz'))})
    obj={'protocol':'source-separated context checks v1','sampleRate':RATE,'sources':rows,'edits':edits,'cases':entries,
         'selection':'Inputs constructed before candidate outputs. No protected holdout audio or scores opened.',
         'limitations':'Constructed mixtures, not natural all-source annotated video; two speech beds appeared in earlier diagnostic-only evaluation. All sources excluded from model training and parameter selection.',
         'targets':['body','debris','blast'],'preserve':['independentBlast','speech','music']}
    if INPUT.exists():
        assert obj==json.loads(INPUT.read_bytes()), 'Registered inputs differ; do not silently overwrite.'
    else: json_write(INPUT,obj)
    print('registered',len(entries),'cases',digest(INPUT))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['acquire','prepare'])
    globals()[p.parse_args().action]()
