"""Prepare, capture and score the single real exterior-burst development case."""
import argparse
import asyncio
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.optimize import minimize_scalar
from scipy.fft import rfft, rfftfreq

from layered_chrome import run
from layered_stems import ROOT, RATE, EVIDENCE, decode, digest, json_write, music, rms

WORK=ROOT/'work/layered-p90'
INPUT=EVIDENCE/'p90-input.json'
NAME='p90-full-auto'
GAINS={'original':1,'reduce':.15,'boost':2}
SHOT=WORK/'740896-hq.mp3'
SHOT_HASH='328d70034d5bc3fcbd9b3dcdcd86129d06e1294690cd8749f9f26d17b16962b2'
SPEECH=ROOT/'fixtures/r5-supplement/audio/conversation-62333.wav'
SPEECH_HASH='d4b282e16a5d41abadb2ffa2451b3a762bdac2f6933ef1dc255415df41396ab4'


def shifted_reference(x, centers, delays):
    # Band-limited sub-sample shifts. One map is shared by all source columns.
    n = np.arange(len(x))
    where = n - np.interp(n, centers, delays)
    nearest = np.rint(where).astype(int)
    frac = where-nearest
    numerator = np.zeros(len(x)); denominator = np.zeros(len(x))
    for k in range(-16,17):
        dx = frac-k
        weight = np.sinc(dx)*np.sinc(dx/17)
        numerator += weight*x[np.clip(nearest+k,0,len(x)-1)]
        denominator += weight
    return numerator/denominator


def register_dry(wav, tap):
    rate, encoded = wavfile.read(wav)
    assert rate==RATE
    ref = encoded.astype(float)/32768
    with np.load(tap) as f:
        dry = f['dry'].astype(float)
    half=round(.025*RATE); hop=round(.0125*RATE)
    centers=[]; offsets=[]
    window=np.hanning(2*half)
    freq=rfftfreq(2*half)
    for t in range(half,len(ref)-half,hop):
        a=ref[t-half:t+half]*window; b=dry[t-half:t+half]*window
        if rms(a)<.001 or rms(b)<.001: continue
        cross=rfft(a)*np.conj(rfft(b))
        def value(offset):
            return -float(np.sum((cross*np.exp(-2j*np.pi*freq*offset)).real))
        rough=min(range(-8,9),key=value)
        shift=minimize_scalar(value,bounds=(max(-8,rough-1),min(8,rough+1)),method='bounded').x
        centers.append(t); offsets.append(round(float(shift),5))
    if len(centers)<100: raise RuntimeError('Insufficient energetic dry anchors')
    aligned=shifted_reference(ref, centers, offsets)
    corr=lambda a,b:float(np.dot(a,b)/(np.linalg.norm(a)*np.linalg.norm(b)))
    local=[corr(x,y) for x,y in zip(np.array_split(aligned,55),np.array_split(dry,55)) if rms(x)>.001]
    passes=min(local)>.95 and max(abs(n) for n in offsets)<7.9
    return {'correlation':corr(aligned,dry) if passes else 0.,'pooledCorrelation':corr(aligned,dry),
            'minimumEnergetic100msCorrelation':min(local),'minOffsetSamples':min(offsets),
            'maxOffsetSamples':max(offsets),'centers':centers,'offsets':offsets}


def pcm(path, values):
    assert np.max(abs(values))<1
    wavfile.write(path,RATE,np.rint(values*32767).astype('<i2'))


def prepare():
    n=round(5.5*RATE)
    sound=decode(SHOT,SHOT_HASH)
    start=round(.75*RATE)
    end=start+len(sound)
    assert 3.6<len(sound)/RATE<3.75 and end<n
    speech=decode(SPEECH,SPEECH_HASH)[:n]
    tune=music(0,n)
    assert len(speech)==n and rms(speech)>.00001
    speech*=.07/rms(speech)
    tune*=.05/rms(tune)
    bed=speech+tune
    shot=np.zeros(n)
    shot[start:end]=sound*(10**(.3)*rms(bed[start:end])/rms(sound))
    common=min(1.,10**(-8/20)/np.max(abs(bed+shot)))
    shot*=common;speech*=common;tune*=common
    np.savez(WORK/'stems.npz',gun=shot,speech=speech,music=tune)
    path=WORK/(NAME+'.wav')
    pcm(path,shot+speech+tune)
    data={'sources':{'shotSha256':SHOT_HASH,'speechSha256':SPEECH_HASH,
          'music':'layered_stems.music(0, 264000); original procedural'},'sampleRate':RATE,
          'frames':n,'wholeTakeStart':start,'wholeTakeEnd':end,'commonPeakFactor':common,
          'cases':[{'name':NAME,'inputSha256':digest(path)}]}
    if INPUT.exists():
        assert data==json.loads(INPUT.read_bytes())
    else:
        json_write(INPUT,data)


def score(label):
    info=json.loads(INPUT.read_bytes())
    folder=WORK/'capture'/label
    receipt=json.loads((folder/'receipt.json').read_bytes())
    assert receipt['caseManifestSha256']==digest(INPUT)
    sl=slice(info['wholeTakeStart'],info['wholeTakeEnd'])
    ref=np.load(WORK/'stems.npz')
    rows={}
    clips={}
    for row in receipt['captures']:
        mode=row['mode']; a=row['attempts'][-1]
        tap=folder/a['tapFile']
        assert digest(tap)==a['tapSha256']
        f=np.load(tap)
        alignment=a['dryRegistration']
        X=np.column_stack([shifted_reference(ref[s],alignment['centers'],alignment['offsets'])[sl]
                           for s in ('gun','speech','music')])
        dry,wet=f['dry'],f['wet']
        before=np.linalg.lstsq(X,dry[sl],rcond=None)[0]
        after=np.linalg.lstsq(X,wet[sl],rcond=None)[0]
        bed=X[:,1:]@before[1:]
        db=lambda x:float(20*np.log10(max(1e-12,abs(x))))
        residual=wet[sl]-X@after
        clips[mode]=wet
        rows[mode]={'requestedGain':row['targetGain'],'gunDb':db(after[0]/before[0]),
            'speechDb':db(after[1]/before[1]),'musicDb':db(after[2]/before[2]),
            'residualVsBedDb':db(rms(residual)/rms(bed)),
            'dryReferenceCorrelation':alignment['correlation'],'wetPeak':float(np.max(abs(wet))),
            'saturatedSampleCount':int(np.count_nonzero(abs(wet)>=1))}
    assert rows['original']['gunDb']==0 and rows['original']['speechDb']==0
    gap=np.zeros(RATE//2)
    common=min(1,.90/max(np.max(abs(x)) for x in clips.values()))
    for mode in ('reduce','boost'):
        pcm(EVIDENCE/f'p90-{label}-{mode}-ab.wav',common*np.concatenate([clips['original'],gap,clips[mode]]))
    result={'inputManifestSha256':digest(INPUT),'archiveSha256':receipt['archiveSha256'],
        'browser':receipt['browser']['product'],'sampleRate':RATE,'addedDspSamples':receipt['algorithmDelaySamples'],
        'abGain':common,'wholeTakeSec':(sl.stop-sl.start)/RATE,'rows':rows,'captureReceipt':receipt}
    json_write(EVIDENCE/f'p90-{label}.json',result)
    print(json.dumps(rows))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['prepare','capture','score'])
    p.add_argument('--archive',type=Path)
    p.add_argument('--browser')
    p.add_argument('--label')
    p.add_argument('--output-dir',type=Path,default=EVIDENCE)
    args=p.parse_args()
    EVIDENCE=args.output_dir.resolve()
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    if args.action=='prepare': prepare()
    elif args.action=='capture':
        if not (args.archive and args.browser and args.label): p.error('Missing capture arguments')
        asyncio.run(run(args.browser,args.archive,args.label,manifest_path=INPUT,working_dir=WORK,gains=GAINS,
                        dry_registration=register_dry,unity_mismatch_is_fatal=True))
    elif args.label: score(args.label)
    else: p.error('Missing score label')
