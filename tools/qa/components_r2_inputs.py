"""Reserve independent credited masters and register native Chrome test scenes."""
import argparse
import concurrent.futures
import io
import json
import re
import subprocess
import urllib.request
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.io import wavfile

from component_inputs import scaled
from layered_stems import RATE, ROOT, decode, digest, json_write, put, taper

OUT = ROOT / 'eval/components-r2'
WORK = ROOT / 'work/components-r2-qa'
MANIFEST = OUT / 'inputs.json'
REVISION = 'ccf1acaff12f3f4a4c10052dddafbb6d22152c9b'
HISTORY = 'ba3921c14f02d2c280c798051506f6477b8b575a'
# Selected from pinned public source titles, tags and terms before opening any PCM.
ROLES = {
    '160773': 'gunshot', '257963': 'gunshot', '171475': 'explosion',
    '337233': 'fragment', '428165': 'fragment', '401907': 'speech',
    '349331': 'speech', '70214': 'music', '361924': 'music',
}


def historical_sources(revision,extra=()):
    previous=subprocess.check_output(['git','ls-tree','-r','--name-only',revision,'--','fixtures'],cwd=ROOT,text=True)
    history=[s for s in previous.splitlines() if s.endswith('.json')]
    history+=['eval/component-preview/'+n for n in ('training-sources.json','inputs.json')]
    history+=['eval/selective-context/acquired-sources.json','fixtures/SOURCES.md']
    history.extend(extra)
    ids, authors, hashes = set(), set(), set()

    def collect(value):
        if isinstance(value,dict):
            authors.update(str(value[k]).casefold().strip() for k in ('author','uploader','bedAuthor') if value.get(k))
            for item in value.values():
                collect(item)
        elif isinstance(value,list):
            for item in value:
                collect(item)
        elif isinstance(value,str):
            ids.update(re.findall(r'freesound\.org/(?:s/|people/[^/]+/sounds/)(\d+)',value))
            if re.fullmatch('[a-fA-F0-9]{64}',value):
                hashes.add(value.lower())

    # Read only the previous checkpoint's text credits. New release credits
    # must not change the exclusions when the same fixture is regenerated.
    raw=subprocess.check_output(['git','archive','--format=zip',revision,'--',*history],cwd=ROOT)
    with ZipFile(io.BytesIO(raw)) as archive:
        for path in history:
            if path.endswith('.json'):
                collect(json.loads(archive.read(path)))
        original=archive.read('fixtures/SOURCES.md').decode('utf8').split('## Development split')[0]
    # Entries added for this pass must not be mistaken for prior sources.
    original=original[original.index('FSD50K credit:'):]
    ids.update(re.findall(r'freesound\.org/s/(\d+)/',original))
    authors.update(a.casefold().strip() for a in re.findall(r'\) · (.*?) \|',original))
    hashes.update(re.findall(r'\b[a-f0-9]{64}\b',original))
    return ids,authors,hashes


def ledger():
    meta = json.loads((ROOT/'tools/eval/.cache/dev/info.json').read_bytes())
    ids,authors,hashes=historical_sources(HISTORY)
    assert set(ROLES).isdisjoint(ids),set(ROLES)&ids
    rows={}
    for ident,role in ROLES.items():
        m=meta[ident]
        assert m['uploader'].casefold().strip() not in authors,(ident,m['uploader'])
        assert '/by/' in m['license'] or '/zero/' in m['license'],m['license']
        rows[ident]=dict(title=m['title'],author=m['uploader'],role=role,license=m['license'],
            source=f'https://freesound.org/s/{ident}/',
            download=f'https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/{REVISION}/clips/dev/{ident}.wav')
    return rows,hashes


def acquire(item):
    ident,row=item
    path=WORK/'originals'/f'{ident}.wav'
    if not path.exists():
        request=urllib.request.Request(row['download'],headers={'User-Agent':'SelectiveHush-source-verification/1.0'})
        with urllib.request.urlopen(request,timeout=75) as response:
            raw=response.read()
        assert raw[:4]==b'RIFF' and raw[8:12]==b'WAVE',ident
        path.write_bytes(raw)
    row.update(sha256=digest(path),original=path.relative_to(ROOT).as_posix())


def build(rows, *, output=MANIFEST, work=WORK, baseline='0.8.0.1', boom='171475', scene_specs=None):
    pcm={i:decode(ROOT/r['original'],r['sha256']) for i,r in rows.items()}
    cases=[]
    clips={}
    # Locate a first distinct attack using only the dry reference, ignoring lead-in ambience.
    for ident,row in rows.items():
        x=pcm[ident]
        if row['role'] in ('gunshot','explosion','fragment'):
            duration={'gunshot':.55,'explosion':.84,'fragment':.45}[row['role']]
            block=round(.005*RATE)
            rms=np.sqrt(np.mean(x[:len(x)//block*block].reshape(-1,block)**2,axis=1))
            first=int(np.flatnonzero(rms>=rms.max()*10**(-12/20))[0])
            lead=first
            while lead>0 and first-lead<8 and rms[lead-1]>rms.max()*10**(-25/20):
                lead-=1
            search=max(0,(lead-1)*block)
            scan=x[search:(first+1)*block]
            i=search+int(np.flatnonzero(abs(scan)>.015*np.max(abs(scan)))[0])
            clips[ident]=taper(x[i:i+round(duration*RATE)].copy(),.15)
            row.update(cropStart48k=i,cropFrames=len(clips[ident]))
    n=4*RATE
    def bed(ident):
        x=pcm[ident]
        # Center crop or deterministic loop with crossfade to accommodate short works.
        if len(x)>=n:
            start=(len(x)-n)//2
            return taper(x[start:start+n].copy(),5)
        blend=min(round(.015*RATE),len(x)//4)
        out=x.copy()
        while len(out)<n:
            w=np.linspace(0,1,blend)
            out=np.concatenate((out[:-blend],out[-blend:]*(1-w)+x[:blend]*w,x[blend:]))
        return taper(out[:n].copy(),5)
    def save(name,parts,events,normal):
        mix=sum(parts.values())
        assert np.max(abs(mix))<.95
        dest=work/(name+'.wav')
        wavfile.write(dest,RATE,np.rint(32767*mix).astype('<i2'))
        np.savez(work/(name+'.npz'),**parts)
        cases.append(dict(name=name,durationSec=len(mix)/RATE,inputSha256=digest(dest),events=events,modes=normal,
                          stemPeaks={k:float(max(abs(v))) for k,v in parts.items()}))
    def add(parts,events,ident,at,peak):
        k=rows[ident]['role']
        put(parts[k],scaled(clips[ident],peak),at)
        events.append(dict(sourceId=ident,**{'class':k},start=at,end=at+len(clips[ident])/RATE))
    for name,gun,metal,voice,instr,first in scene_specs or [
        ('burst','160773','337233','401907','70214','gunshot'),
        ('artillery','257963','428165','349331','361924','explosion'),
        ('casings','257963','428165','401907','361924','fragment'),
    ]:
        parts={'speech':scaled(bed(voice),.21),'music':scaled(bed(instr),.15),
               'gunshot':np.zeros(n),'explosion':np.zeros(n),'fragment':np.zeros(n)}
        events=[]
        for i,at in enumerate((.65,1.50,2.50)):
            for k,ident,peak in [('gunshot',gun,.09),('explosion',boom,.11),('fragment',metal,.065)]:
                offset=0 if k==first else (.085 if k=='fragment' else .14 if k=='gunshot' else .22)
                add(parts,events,ident,at+offset+i*.012,peak)
        save(name,parts,events,['reduce','mute','gun-only','unselected'] if name=='burst' else ['reduce','mute'])
        if name=='artillery':
            save('isolated-cannon',{'explosion':parts['explosion']},[e for e in events if e['class']=='explosion'],['reduce','mute'])
        if name=='burst':
            save('clean-bed',{k:v for k,v in parts.items() if k in ('speech','music')},[],['reduce','mute','unselected'])
            save('isolated-burst',{'gunshot':parts['gunshot']},[e for e in events if e['class']=='gunshot'],['reduce','mute'])
    json_write(output, dict(sampleRate=RATE,baseline=baseline,sourceRevision=REVISION,
        sources=rows,cases=cases,protectedAudioOpened=0,
        sourceAudit='Prior fixture JSON IDs and uploader/author spellings, original MVP credits, 0.8 model roster and 0.8 Chrome sources excluded. Metadata-only veto. Both partitions of the component training roster excluded. This reservation is independent of published performance.',
        edits='First distinct dry attack from 5 ms RMS exceeding -12 dB relative to its recording maximum, tracing back at most 40 ms to -25 dB and scanning the preceding 5 ms for a 1.5%-local-peak sample. 0.15 ms edge fade, common comparison scale. Source speech/music center 4 s or deterministic 15 ms crossfade loop. Input mono 48 kHz. All three requested effects present in every complex scene.'))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--acquire',action='store_true')
    args=ap.parse_args()
    rows,past_hashes=ledger()
    OUT.mkdir(exist_ok=True,parents=True)
    (WORK/'originals').mkdir(exist_ok=True,parents=True)
    if args.acquire:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(acquire,rows.items()))
    else:
        for i,r in rows.items():
            path=WORK/'originals'/f'{i}.wav'
            r.update(sha256=digest(path),original=path.relative_to(ROOT).as_posix())
    actual_hashes={r['sha256'] for r in rows.values()}
    assert len(actual_hashes)==len(rows)
    assert actual_hashes.isdisjoint(past_hashes),actual_hashes & past_hashes
    json_write(OUT/'source-veto.json',dict(baselineGit=HISTORY,registeredRecordings=len(rows),
        distinctIds=len(rows),distinctCreditedAuthors=len({r['author'].casefold() for r in rows.values()}),
        historicalHashStringsInspected=len(past_hashes),matchingHistoricalDigests=0,
        matchingHistoricalSourceIds=0,matchingHistoricalCreditedAuthors=0,
        protectedWaveformsRead=0,scope='Historical fixture, component training and Chrome source text metadata. This identity audit cannot detect reuploads with changed metadata and differently encoded audio.'))
    build(rows)
    print(digest(MANIFEST),len(rows),'source authors')
