"""Estimate target and background changes from registered Chrome dry/wet captures."""
import argparse
import json

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt

from component_chrome import LEVELS
from component_inputs import MANIFEST, OUT, WORK
from layered_p90 import shifted_reference
from layered_stems import RATE, digest, json_write


def power_ratio(after,before):
    a=np.linalg.norm(after)
    b=np.linalg.norm(before)
    return float(20*np.log10(max(a,1e-15)/b)) if b>1e-12 else None


def estimate(dry,wet,tracks,active,levels):
    """Fit source gains, preserving phase sign and the residual that the fit cannot explain."""
    dry=dry[active]
    wet=wet[active]
    if len(dry)<2 or np.linalg.norm(dry)<1e-6:return None
    row={'ms':len(dry)*1000/RATE,'mixtureChangeDb':power_ratio(wet,dry),
         'waveDifferenceVsDryDb':power_ratio(wet-dry,dry)}
    norms={k:np.linalg.norm(v[active]) for k,v in tracks.items()}
    strongest=max(norms.values())
    keys=[k for k,v in norms.items() if v>max(strongest*1e-3,1e-6)]
    if not keys:return row
    x=np.column_stack([tracks[k][active] for k in keys])
    norms=np.linalg.norm(x,axis=0)
    normalized=x/norms
    cond=float(np.linalg.cond(normalized))
    row['condition']=cond
    if cond>20:return row
    a=np.linalg.lstsq(normalized,dry,rcond=None)[0]/norms
    b=np.linalg.lstsq(normalized,wet,rcond=None)[0]/norms
    row['dryGainByStem']=dict(zip(keys,a.tolist()))
    row['dryReferenceResidualDb']=power_ratio(dry-x@a,dry)
    if np.any(abs(a-1)>.22) or row['dryReferenceResidualDb']>-16:
        row['projectionRejected']='Dry-reference gain outside tolerance or dry reconstruction residual above −16 dB.'
        return row
    row['signedGainByStem']=dict(zip(keys,(b/a).tolist()))
    row['projectedChangeDb']={k:float(20*np.log10(max(abs(n),1e-15))) for k,n in zip(keys,b/a)}
    target=[j for j,k in enumerate(keys) if levels.get(k,1)<1]
    row['unexplainedWetVsDryDb']=power_ratio(wet-x@b,dry)
    if target:
        row['selectedProjectedDb']=power_ratio(x[:,target]@b[target],x[:,target]@a[target])
        delta=x@((np.array([levels.get(k,1) for k in keys])-1)*a)
        ideal=dry+delta
        row['idealErrorVsUntreatedErrorDb']=power_ratio(wet-ideal,dry-ideal)
        row['idealErrorVsOriginalTargetDb']=power_ratio(wet-ideal,x[:,target]@a[target])
    return row


def evaluate(row,record,outfile):
    chosen=record['takes'][-1];reg=chosen['registration']
    with np.load(outfile) as cap:
        dry=cap['dry'].astype(float);wet=cap['wet'].astype(float)
    levels=LEVELS[record['mode']]
    if levels is None:levels=LEVELS['reduce']
    # All-off is evaluated on the same target windows as the default pass.
    window_ids=levels if levels else LEVELS['reduce']
    mask=np.zeros(len(dry),bool)
    for event in row['events']:
        if event['class'] in window_ids:
            mask[round(RATE*event['start']):round(RATE*event['end'])]=True
    if not np.any(mask):mask[:]=True
    result={'mode':record['mode'],'scene':row['name'],'dryRegistration':reg['correlation'],
            'minimumDry100msCorrelation':reg['minimumEnergetic100msCorrelation'],
            'dryPeak':float(np.max(abs(dry))),'wetPeak':float(np.max(abs(wet))),
            'overallMixGainDb':power_ratio(wet,dry),'maxAbsWetMinusDry':float(np.max(abs(wet-dry)))}
    if reg['correlation']<.98:
        result['reason']='Source alignment rejected; same-tap mix statistics only.'
        return result,dry,wet
    with np.load(WORK/(row['name']+'.npz')) as src:
        stems={k:shifted_reference(src[k],reg['centers'],reg['offsets']) for k in src}
    result['active']=estimate(dry,wet,stems,mask,levels)
    if 'fragment' in stems:
        fragmask=np.zeros(len(dry),bool)
        for e in row['events']:
            if e['class']=='fragment':fragmask[round(RATE*e['start']):round(RATE*e['end'])]=True
        high=butter(4,8000,fs=RATE,btype='highpass',output='sos')
        result['fragmentAbove8k']=estimate(sosfilt(high,dry),sosfilt(high,wet),
            {k:sosfilt(high,v) for k,v in stems.items()},fragmask,levels)
    if row['events']:
        first=min(row['events'],key=lambda e:e['start'])
        start=round(RATE*first['start'])
        result['firstEvent']=dict(sourceClass=first['class'],startMs=first['start']*1000,windows={})
        for ms in (10,20,50):
            index=slice(start,start+ms*RATE//1000)
            result['firstEvent']['windows'][str(ms)]=estimate(dry,wet,stems,index,levels)
    return result,dry,wet


def write_audio(path,x):
    assert max(abs(x))<1
    wavfile.write(path,RATE,np.rint(x*32767).astype('<i2'))


def score(label):
    receipt=json.loads((OUT/(label+'-captures.json')).read_bytes())
    manifest=json.loads(MANIFEST.read_bytes());assert digest(MANIFEST)==receipt['inputManifestSha256']
    cases={r['name']:r for r in manifest['cases']}
    rows=[];waves={}
    for record in receipt['captures']:
        take=record['takes'][-1]
        pp=WORK/'capture'/label/take['file']
        assert digest(pp)==take['sha256']
        result,dry,wet=evaluate(cases[record['scene']],record,pp)
        rows.append(result)
        waves[(record['scene'],record['mode'])]=(dry,wet)
    json_write(OUT/(label+'-scores.json'),dict(sha256=receipt['sha256'],inputManifestSha256=digest(MANIFEST),rows=rows))
    if label=='component':
        old=json.loads((OUT/'legacy-captures.json').read_bytes())
        for scene in ('quiet-rifle','barrage','quiet-cannon-alone'):
            dry,reduce=waves[scene,'reduce'];mute=waves[scene,'mute'][1]
            r=next(r for r in old['captures'] if r['scene']==scene)
            t=r['takes'][-1]
            p=WORK/'capture/legacy'/t['file']
            assert digest(p)==t['sha256']
            with np.load(p) as data:previous=data['wet'].copy()
            segments=[dry,previous,reduce] if scene=='quiet-rifle' else [dry,reduce,mute]
            write_audio(OUT/(scene+'-comparison.wav'),np.concatenate([v for i,seg in enumerate(segments)
                       for v in ((np.zeros(round(.75*RATE)),seg) if i else (seg,))]))
    return rows


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('label',choices=['legacy','component'])
    score(p.parse_args().label)
