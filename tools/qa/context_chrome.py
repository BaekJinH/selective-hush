"""Single-pass archived-extension capture and source-aware context scoring.

Dry-only registration permits hardware resampling drift. No fitted quantity from
the processed output changes the reference clock or acceptance of a take.
"""
import argparse
import asyncio
import html
import json
import subprocess
from pathlib import Path

import numpy as np
from scipy.fft import rfft, rfftfreq
from scipy.io import wavfile
from scipy.optimize import minimize_scalar
from scipy.signal import butter, sosfilt

from context_stems import ROOT, EVIDENCE, WORK, INPUT, RATE, TAGS
from layered_chrome import run, reference_delay
from layered_p90 import shifted_reference
from layered_score import db, dip_counts, compare_coefficients, frame_rms
from layered_stems import digest, json_write, rms

GAINS={'original':1,'reduce':.15,'mute':0,'boost':2}
BANDS={'below2k':butter(4,2000,fs=RATE,btype='low',output='sos'),
       '2to8k':butter(4,[2000,8000],fs=RATE,btype='bandpass',output='sos'),
       'above8k':butter(4,8000,fs=RATE,btype='high',output='sos')}


def registration(wav, tap):
    rate, encoded=wavfile.read(wav)
    assert rate==RATE
    ref=encoded.astype(float)/32768
    with np.load(tap) as f: dry=f['dry'].astype(float)
    def corr(a,b):
        denominator=np.linalg.norm(a)*np.linalg.norm(b)
        return float(np.dot(a,b)/denominator) if denominator>1e-20 else 0.
    def inspect(centers,offsets,method):
        aligned=shifted_reference(ref,centers,offsets)
        chunks=[(aligned[i:i+4800],dry[i:i+4800]) for i in range(0,len(ref),4800)]
        # Reference energy defines checks: never skip a captured dropout.
        local=[corr(a,b) for a,b in chunks if rms(a)>.001]
        pooled=corr(aligned,dry)
        passed=bool(local) and min(local)>.95 and max(abs(n) for n in offsets)<7.9
        return {'method':method,'correlation':pooled if passed else 0.,'pooledCorrelation':pooled,
                'minimumEnergetic100msCorrelation':min(local) if local else 0.,'centers':centers,'offsets':offsets,
                'maxAbsOffsetSamples':max(abs(n) for n in offsets)}
    # A single bounded offset is sufficient when the capture clock did not
    # drift. This avoids creating local period aliases in narrow-band music.
    fractional,_,_=reference_delay(ref,dry)
    constant=inspect([0,len(ref)-1],[fractional,fractional],'constant-dry-offset')
    if constant['correlation']>=.98 and abs(fractional)<.649:return constant
    half=1200;hop=600;window=np.hanning(2*half);freq=rfftfreq(2*half)
    centers=[];offsets=[]
    for t in range(half,len(ref)-half,hop):
        a=ref[t-half:t+half]*window;b=dry[t-half:t+half]*window
        if rms(a)<.0005 or rms(b)<.0005:continue
        cross=rfft(a)*np.conj(rfft(b))
        def value(offset):return -float(np.sum((cross*np.exp(-2j*np.pi*freq*offset)).real))
        rough=min(range(-8,9),key=value)
        shift=minimize_scalar(value,bounds=(max(-8,rough-1),min(8,rough+1)),method='bounded').x
        centers.append(t);offsets.append(round(float(shift),5))
    assert len(centers)>15,'Too few energetic dry clock anchors'
    dynamic=inspect(centers,offsets,'time-varying-dry-offset')
    dynamic['constantAttempt']={k:v for k,v in constant.items() if k not in ('centers','offsets')}
    return dynamic


def write_audio(path, x):
    # Fixed 0.8 scale for every version and mode; never renormalize a candidate.
    x=.8*x
    assert np.max(abs(x))<1
    wavfile.write(path,RATE,np.rint(x*32767).astype('<i2'))


def fit(dry,wet,tracks,mask):
    return compare_coefficients(dry,wet,tracks,mask)


def threshold(value,limit,direction):
    if value is None or not np.isfinite(value):return None
    return bool(value<=limit if direction=='below' else value>=limit)


def preserved(gains,names):
    if not names or any(gains.get(k) is None or not np.isfinite(gains[k]) for k in names):return None
    return bool(all(abs(gains[k])<=1 for k in names))


def band_correlations(reference,dry):
    result={}
    for name,sos in BANDS.items():
        a=sosfilt(sos,reference);b=sosfilt(sos,dry)
        denominator=np.linalg.norm(a)*np.linalg.norm(b)
        result[name]=float(np.dot(a,b)/denominator) if denominator>1e-20 else None
    return result


def score(label):
    info=json.loads(INPUT.read_bytes())
    capture=WORK/'capture'/label
    receipt=json.loads((capture/'receipt.json').read_bytes())
    assert digest(INPUT)==receipt['caseManifestSha256']
    rows=[];out=EVIDENCE/label;out.mkdir(parents=True,exist_ok=True)
    scene_by_name={r['name']:r for r in info['cases']}
    expected={(scene,mode) for scene in scene_by_name for mode in GAINS}
    assert {(r['scene'],r['mode']) for r in receipt['captures']}==expected
    assert len(receipt['captures'])==len(expected)
    for entry in receipt['captures']:
        scene=scene_by_name[entry['scene']];mode=entry['mode'];gain=entry['targetGain']
        accepted=entry['attempts'][-1];tap=capture/accepted['tapFile']
        assert digest(tap)==accepted['tapSha256']
        registration_pass=entry.get('registrationStatus','PASS')=='PASS'
        assert (accepted['dryRegistration']['correlation']>=.98)==registration_pass
        with np.load(tap) as samples:dry,wet=[samples[k].astype(float) for k in ('dry','wet')]
        assert np.all(np.isfinite(wet))
        if gain==1:assert np.array_equal(dry,wet)
        reference=WORK/(scene['name']+'.npz')
        assert digest(reference)==scene['referenceSha256']
        alignment=accepted['dryRegistration']
        with np.load(reference) as stems: raw_tracks={k:y for k,y in stems.items()}
        if registration_pass:
            tracks={k:shifted_reference(y,alignment['centers'],alignment['offsets']) for k,y in raw_tracks.items()}
            reference_audio=shifted_reference(wavfile.read(WORK/(scene['name']+'.wav'))[1].astype(float)/32768,
                                             alignment['centers'],alignment['offsets'])
        else:
            encoded=wavfile.read(WORK/(scene['name']+'.wav'))[1].astype(float)/32768
            fractional,_,_=reference_delay(encoded,dry)
            reference_audio=shifted_reference(encoded,[0,len(encoded)-1],[fractional,fractional])
        row={'scene':scene['name'],'group':scene['group'],'mode':mode,'requestedGain':gain,
             'peak':float(max(abs(wet))),'saturatedSampleCount':int(sum(abs(wet)>=1)),
             'referenceCorrelation':alignment['correlation'],'frames':len(dry),
             'maxAbsWetDry':float(np.max(abs(wet-dry))),'tapFile':str(tap.relative_to(ROOT)),
             'tapSha256':digest(tap),'registrationStatus':'PASS' if registration_pass else 'UNVERIFIED',
             'registrationError':entry.get('registrationError'),
             'dryReferenceBandCorrelation':band_correlations(reference_audio,dry),
             'bandCorrelationMap':alignment['method'] if registration_pass else 'constant-dry-offset diagnostic only; registration failed'}
        if not registration_pass:
            if scene['group']=='compound':
                row['targetActiveProjectionDb']={k:None for k in (*TAGS,'combinedTarget')}
                row['bandError']={k:{'debrisProjectionDb':None,'errorDbfs':None,'changeVsDryErrorDb':None} for k in BANDS}
                row['residualVsBedDb']=None
                if scene['name']=='burst-and-independent':row['independentEventProjectionDb']={k:None for k in TAGS}
                if mode=='reduce':row['reduceGate']={k:None for k in ('targetAtLeast6Db','debrisAtLeast6Db','debrisAbove8kAtLeast6Db','speechAndMusicWithin1Db')}
                if mode=='reduce' and scene['name']=='burst-and-independent':row['reduceGate']['independentExplosionWithin1Db']=None
                if mode=='boost':row['boostGate']={k:None for k in ('targetAtLeast3Db','speechAndMusicWithin1Db')}
            else:
                row['projectionDb']=None;row['sourceProjectionDb']={k:None for k in raw_tracks}
                if scene['name']!='only-body' and mode!='original':row['preservationWithin1Db']=None
            if scene['group']=='compound' or scene['name']=='only-unrelated-explosion':
                write_audio(out/f"listen-{scene['name']}-{mode}.wav",wet)
                if mode!='original':write_audio(out/f"compare-{scene['name']}-{mode}.wav",np.concatenate([dry,np.zeros(RATE//2),wet]))
            rows.append(row)
            continue
        if scene['group']=='compound':
            write_audio(out/f"listen-{scene['name']}-{mode}.wav",wet)
            target=sum(tracks[k] for k in ('body','debris','blast'))
            active=np.repeat(frame_rms(target)>10**(-60/20),480)
            row['targetActiveProjectionDb']=fit(dry,wet,tracks,active)
            row['targetActiveProjectionDb']['combinedTarget']=fit(dry,wet,
                {'combinedTarget':target,'speech':tracks['speech'],'music':tracks['music'],
                 'independentBlast':tracks['independentBlast']},active)['combinedTarget']
            # Build ideal from a joint fit of raw capture; retain capture residual.
            names=[k for k,y in tracks.items() if rms(y)>1e-6]
            X=np.column_stack([tracks[k] for k in names])
            coefficients=np.linalg.lstsq(X,dry,rcond=None)[0]
            fitted_target=sum(tracks[k]*coefficients[names.index(k)] for k in ('body','debris','blast'))
            ideal=dry+(gain-1)*fitted_target
            fitted=np.linalg.lstsq(X[active],wet[active],rcond=None)[0]
            bed=tracks['speech']+tracks['music']
            row['residualVsBedDb']=db(rms(wet[active]-X[active]@fitted)/rms(bed[active]))
            row['bandError']={}
            for band,sos in BANDS.items():
                baseline=sosfilt(sos,dry-ideal)[active]
                error=sosfilt(sos,wet-ideal)[active]
                fidelity=row['dryReferenceBandCorrelation'][band]
                measured=fidelity is not None and fidelity>=.95
                row['bandError'][band]={'errorDbfs':db(rms(error)) if measured else None,
                    'changeVsDryErrorDb':db(rms(error)/rms(baseline)) if gain!=1 and measured else None}
            debris_active=np.repeat(frame_rms(tracks['debris'])>10**(-70/20),480)
            for band,sos in BANDS.items():
                filtered={k:sosfilt(sos,y) for k,y in tracks.items()}
                fidelity=row['dryReferenceBandCorrelation'][band]
                row['bandError'][band]['debrisProjectionDb']=fit(sosfilt(sos,dry),sosfilt(sos,wet),filtered,debris_active)['debris'] if fidelity is not None and fidelity>=.95 else None
            if rms(tracks['independentBlast'])>1e-6:
                isolated=np.repeat(frame_rms(tracks['independentBlast'])>10**(-60/20),480)
                row['independentEventProjectionDb']=fit(dry,wet,tracks,isolated)
            if mode!='original':
                write_audio(out/f"compare-{scene['name']}-{mode}.wav",np.concatenate([dry,np.zeros(RATE//2),wet]))
            if mode=='reduce':
                write_audio(out/f"ideal-{scene['name']}.wav",np.concatenate([dry,np.zeros(RATE//2),ideal]))
                row['reduceGate']={'targetAtLeast6Db':threshold(row['targetActiveProjectionDb']['combinedTarget'],-6,'below'),
                    'debrisAtLeast6Db':threshold(row['targetActiveProjectionDb']['debris'],-6,'below'),
                    'debrisAbove8kAtLeast6Db':threshold(row['bandError']['above8k']['debrisProjectionDb'],-6,'below'),
                    'speechAndMusicWithin1Db':preserved(row['targetActiveProjectionDb'],('speech','music'))}
                if 'independentEventProjectionDb' in row:
                    row['reduceGate']['independentExplosionWithin1Db']=preserved(row['independentEventProjectionDb'],('independentBlast',))
            if mode=='boost':
                row['boostGate']={'targetAtLeast3Db':threshold(row['targetActiveProjectionDb']['combinedTarget'],3,'above'),
                    'speechAndMusicWithin1Db':preserved(row['targetActiveProjectionDb'],('speech','music'))}
        else:
            if scene['name']=='only-unrelated-explosion':
                write_audio(out/f"listen-{scene['name']}-{mode}.wav",wet)
            active=np.repeat(frame_rms(dry)>10**(-60/20),480)
            row['projectionDb']=db(np.dot(dry[active],wet[active])/np.dot(dry[active],dry[active]))
            row['sourceProjectionDb']=fit(dry,wet,tracks,active)
            row.update(dip_counts(dry,wet))
            if scene['name']!='only-body' and mode!='original':
                required=[k for k,y in tracks.items() if rms(y[active])>1e-5]
                row['preservationWithin1Db']=preserved(row['sourceProjectionDb'],required)
            if mode=='reduce' and scene['name'] in ('only-unrelated-explosion','rifle-linked-without-report'):
                write_audio(out/f"compare-{scene['name']}-reduce.wav",np.concatenate([dry,np.zeros(RATE//2),wet]))
        rows.append(row)
    json_write(out/'chrome.json',{'archiveSha256':receipt['archiveSha256'],'caseManifestSha256':digest(INPUT),
        'browser':receipt['browser'],'algorithmDelaySamples':receipt['algorithmDelaySamples'],
        'offlineDuringCapture':receipt['offlineDuringCapture'],'rows':rows})
    for row in rows:
        if row['mode']=='reduce':
            print(row['scene'],row.get('targetActiveProjectionDb',row.get('sourceProjectionDb')),flush=True)


async def capture(args):
    source=subprocess.check_output(['git','rev-parse',args.source_commit],cwd=ROOT,text=True).strip()
    evaluator=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    reservation=EVIDENCE/(args.label+'-frozen-inputs.json')
    record=EVIDENCE/(args.label+('-resume-inputs.json' if args.resume else '-frozen-inputs.json'))
    if record.exists():raise FileExistsError('Capture reservation already exists; do not rerun candidate evaluation')
    initial_records=None
    if args.resume:
        previous=json.loads(reservation.read_bytes())
        assert previous['archiveSha256']==digest(args.archive) and previous['inputManifestSha256']==digest(INPUT)
        assert args.label=='contextv3fixed','Only the interrupted old-archive baseline may resume'
        initial_records=recover_baseline(args.label)
    json_write(record,{'sourceCommit':source,'archiveSha256':digest(args.archive),'inputManifestSha256':digest(INPUT),
                       'evaluatorCommit':evaluator,'protocolSha256':digest(EVIDENCE/'protocol.md'),
                       'evaluatorScriptSha256':{name:digest(ROOT/'tools/qa'/name) for name in
                           ('context_chrome.py','layered_chrome.py','layered_p90.py','layered_score.py')},
                       'candidate':args.label,'command':' '.join(__import__('sys').argv),'scoringAttemptsBefore':0,
                       'resumedRecords':initial_records,'originalReservationSha256':digest(reservation) if args.resume else None})
    await run(args.browser,args.archive,args.label,manifest_path=INPUT,working_dir=WORK,gains=GAINS,
              dry_registration=registration,unity_mismatch_is_fatal=True,
              continue_on_alignment_failure=True,initial_records=initial_records)


def recover_baseline(label):
    """Reconstruct the interrupted unity-only records, never replaying their audio."""
    folder=WORK/'capture'/label
    info=json.loads(INPUT.read_bytes());records=[]
    assert not any(folder.glob('reduce-*.npz')) and not any(folder.glob('mute-*.npz')) and not any(folder.glob('boost-*.npz'))
    for scene in info['cases']:
        attempts=[]
        for index in (1,2):
            tap=folder/f"original-{scene['name']}-{index}.npz"
            if not tap.exists():continue
            with np.load(tap) as f:dry,wet=[f[k].astype(float) for k in ('dry','wet')]
            assert np.array_equal(dry,wet),'Unity mismatch cannot be resumed past'
            encoded=wavfile.read(WORK/(scene['name']+'.wav'))[1].astype(float)/32768
            fractional,corr,integer=reference_delay(encoded,dry)
            alignment=registration(WORK/(scene['name']+'.wav'),tap)
            attempts.append({'tapFile':tap.name,'tapSha256':digest(tap),'referenceCorrelation':corr,
                'referenceIntegerCorrelation':integer,'referenceDelaySamples':fractional,'maxAbsWetDry':0.,
                'dryRegistration':alignment})
        if not attempts:continue
        passed=attempts[-1]['dryRegistration']['correlation']>=.98
        assert passed or len(attempts)==2,'Incomplete technical attempt requires explicit handling'
        records.append({'scene':scene['name'],'mode':'original','targetGain':1,'attempts':attempts,
            'registrationStatus':'PASS' if passed else 'UNVERIFIED',
            'registrationError':None if passed else 'Both dry-reference clock registrations failed',
            'reconstructedFromImmutableTaps':True})
    ledger=EVIDENCE/'baseline-recovered-records.json'
    if ledger.exists():
        assert records==json.loads(ledger.read_bytes()),'Previously registered baseline tap reconstruction changed'
    else:json_write(ledger,records)
    return records


def pair(baseline,candidate):
    before=json.loads((EVIDENCE/baseline/'chrome.json').read_bytes())
    after=json.loads((EVIDENCE/candidate/'chrome.json').read_bytes())
    assert before['caseManifestSha256']==after['caseManifestSha256']==digest(INPUT)
    assert before['browser']['product']==after['browser']['product']
    indexed=lambda data:{(r['scene'],r['mode']):r for r in data['rows']}
    old,new=indexed(before),indexed(after)
    receipts={label:json.loads((WORK/'capture'/label/'receipt.json').read_bytes()) for label in (baseline,candidate)}
    technical={label:{'recordedConditions':len(receipt['captures']),
        'recordedTakes':sum(len(r['attempts']) for r in receipt['captures']),
        'registeredConditions':sum(r.get('registrationStatus','PASS')=='PASS' for r in receipt['captures']),
        'unverifiedConditions':sum(r.get('registrationStatus','PASS')!='PASS' for r in receipt['captures'])}
        for label,receipt in receipts.items()}
    lines=['# Actual Google Chrome paired context check','',
           'Each row compares the frozen archive outputs on identical registered inputs. Negative values are quieter. The scenes are constructed source mixtures, not a natural-video recall benchmark.','',
           f"Browser: `{after['browser']['product']}`. Input SHA-256: `{digest(INPUT)}`.",'',
           '| 15% scene / version | Target dB | Debris dB | Debris >8 kHz dB | Dialogue dB | Music dB |',
           '|---|---:|---:|---:|---:|---:|']
    fmt=lambda x:'UNVERIFIED' if x is None else f'{x:+.3f}'
    for scene in ('rifle-linked','burst-and-independent'):
        for label,bank in ((baseline,old),(candidate,new)):
            r=bank[scene,'reduce'];g=r['targetActiveProjectionDb']
            vals=[g['combinedTarget'],g['debris'],r['bandError']['above8k']['debrisProjectionDb'],g['speech'],g['music']]
            lines.append(f"| {scene} / {label} | "+' | '.join(map(fmt,vals))+' |')
    for scene in ('rifle-linked','burst-and-independent','only-unrelated-explosion'):
        with np.load(ROOT/old[scene,'reduce']['tapFile']) as earlier, np.load(ROOT/new[scene,'reduce']['tapFile']) as recent:
            wave=np.concatenate([recent['dry'],np.zeros(RATE//2),earlier['wet'],np.zeros(RATE//2),recent['wet']])
        write_audio(EVIDENCE/f'compare-{scene}-original-old-new.wav',wave)
    lines+=['','| Preservation check at 15% | Earlier dB | Candidate dB |','|---|---:|---:|']
    controls=['only-unrelated-explosion','only-speech','only-music','only-debris',
              'rifle-linked-without-report','burst-and-independent-without-report']
    for scene in controls:
        lines.append(f"| {scene} | {fmt(old[scene,'reduce']['projectionDb'])} | {fmt(new[scene,'reduce']['projectionDb'])} |")
    for label,bank in ((baseline,old),(candidate,new)):
        r=bank['burst-and-independent','reduce']
        lines.append(f"\n{label}: separate explosion during dialogue/music changed {fmt(r['independentEventProjectionDb']['independentBlast'])} dB.")
    lines+=['','The 25-second three-way files contain original 8 seconds, 0.5 seconds silence, earlier output 8 seconds, 0.5 seconds silence, candidate output 8 seconds. Every part has the same fixed 0.8 playback scale. The candidate folder also includes 16.5-second original/processed pairs. An original/ideal pair at 15% is provided only when source registration passed.','',
            'Component projection and total mix level are different measurements. Counterfactual aggregate changes can hide opposite changes in different sources; consult `sourceProjectionDb` in the JSON. Waveform residual, band errors and per-scene release checks are retained there.']
    (EVIDENCE/'chrome-comparison.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    files=list(EVIDENCE.glob('compare-*-original-old-new.wav'))
    files+=list((EVIDENCE/baseline).glob('*.wav'))+list((EVIDENCE/candidate).glob('*.wav'))
    media={p.relative_to(EVIDENCE).as_posix():{'sha256':digest(p),'bytes':p.stat().st_size,
            'frames':len(wavfile.read(p)[1]),'seconds':len(wavfile.read(p)[1])/RATE,'sampleRate':RATE}
           for p in sorted(files)}
    cards=[]
    scene_labels={'rifle-linked':'연발 발사음 + 실제 탄피 + 대사·음악',
                  'burst-and-independent':'연발 소리 + 파편 + 따로 난 폭발음'}
    for scene,title in scene_labels.items():
        path=f'compare-{scene}-original-old-new.wav'
        solo=''.join(f'<p>{caption}<br><audio controls preload="none" src="{html.escape(candidate)}/listen-{scene}-{mode}.wav"></audio></p>'
                     for mode,caption in [('original','원본'),('reduce','새 버전 · 15% 설정'),('mute','새 버전 · 0% 설정'),('boost','새 버전 · 200% 설정')])
        cards.append(f'<section><h2>{title}</h2><p>0–8초 원본 · 8.5–16.5초 이전 버전 · 17–25초 새 버전</p><audio controls preload="none" src="{path}"></audio><details><summary>각 음원 따로 듣기</summary>{solo}</details></section>')
    solo=''.join(f'<p>{caption}<br><audio controls preload="none" src="{html.escape(candidate)}/listen-only-unrelated-explosion-{mode}.wav"></audio></p>'
                 for mode,caption in [('original','원본'),('reduce','새 버전 · 15% 설정')])
    cards.append(f'<section><h2>총성 없이 난 독립 폭발음</h2><p>0–8초 원본 · 8.5–16.5초 이전 버전 · 17–25초 새 버전 · 15% 설정</p><audio controls preload="none" src="compare-only-unrelated-explosion-original-old-new.wav"></audio><details><summary>각 음원 따로 듣기</summary>{solo}</details></section>')
    page='''<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>총성 성분 비교 · 실제 Chrome 출력</title><style>body{font:17px/1.65 system-ui,sans-serif;max-width:900px;margin:40px auto;padding:0 20px;background:#f8f7f4;color:#222}h1{font-size:28px}h2{font-size:21px}section{background:#fff;border:1px solid #ddd;border-radius:12px;padding:22px;margin:22px 0}audio{width:100%;max-width:720px}summary{cursor:pointer}code{overflow-wrap:anywhere}a{color:#17618a}</style><h1>총성 성분 비교 · 실제 Chrome 출력</h1><p>같은 입력을 실제 Chrome 확장으로 재생한 결과입니다. 대사·음악과 효과음을 각각 합친 검증 장면이며, 실제 게임 전체의 성능을 뜻하지 않습니다. 모든 구간은 같은 재생 배율을 씁니다. 소리가 작아졌다고 자동으로 배경 보존에 성공한 것은 아닙니다.</p>'''+''.join(cards)+'''<p><a href="chrome-comparison.md">측정 비교</a> · <a href="SOURCES.md">원본 출처·이용 조건</a> · <a href="chrome-pair.json">파일 해시와 판정</a></p></html>'''
    (EVIDENCE/'listen.html').write_text(page,encoding='utf8')
    json_write(EVIDENCE/'chrome-pair.json',{'inputManifestSha256':digest(INPUT),'baselineArchive':before['archiveSha256'],
        'candidateArchive':after['archiveSha256'],'browser':after['browser'],
        'denominators':{'uniqueScenes':9,'secondsPerScene':8,'uniqueInputSeconds':72,'gainSettingsPerArchive':4,
                        'capturesPerArchive':36,'inputPlaybackSecondsPerArchive':288,'archivesCompared':2,
                        'totalPairedInputPlaybackSeconds':576,'independentNaturalNegativeMinutes':None,
                        'note':'The 288/576-second figures count each registered condition once; technical re-takes are counted separately below.'},
        'captureAccounting':technical,
        'actualTakeInputSecondsIncludingTechnicalRetakes':sum(r['recordedTakes'] for r in technical.values())*8,
        'audioFiles':media,'listeningPage':'listen.html',
        'threeWayAudio':{k:v for k,v in media.items() if k.endswith('-original-old-new.wav')},
        'candidateReduceGates':{s:new[s,'reduce']['reduceGate'] for s in ('rifle-linked','burst-and-independent')},
        'candidateBoostGates':{s:new[s,'boost']['boostGate'] for s in ('rifle-linked','burst-and-independent')},
        'candidatePreservationGates':{r['scene']:r['preservationWithin1Db'] for r in after['rows'] if r['mode']=='reduce' and 'preservationWithin1Db' in r}})


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['capture','score','pair']);p.add_argument('--label',required=True)
    p.add_argument('--archive',type=Path);p.add_argument('--browser');p.add_argument('--source-commit')
    p.add_argument('--baseline',default='contextv3')
    p.add_argument('--resume',action='store_true')
    args=p.parse_args()
    if args.action=='capture':asyncio.run(capture(args))
    elif args.action=='score':score(args.label)
    else:pair(args.baseline,args.label)
