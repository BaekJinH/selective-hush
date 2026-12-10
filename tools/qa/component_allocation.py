"""Attribute retained target-aligned amplitude in the frozen model’s two registered quiet examples."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import numpy as np
from component_mask_audit import masked

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'eval/component-preview'
WORK=ROOT/'work/component-preview-qa'
RATE=48000
CLASSES=['gunshot','explosion','fragment','glass_break','dog_bark','scream','chewing','siren','baby_cry']


def read_json(name):
    return json.loads((OUT/name).read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ratio_db(a,b):
    return float(20*np.log10(max(1e-15,np.linalg.norm(a))/max(1e-15,np.linalg.norm(b))))


def report():
    frozen=read_json('source-build.json')
    receipt=read_json('component-captures.json')
    audit=read_json('component-mask-audit.json')
    case_list=read_json('inputs.json')['cases']
    assert digest(ROOT/'artifacts'/receipt['archive'])==receipt['sha256']==frozen['rebuilt']==audit['archiveSha256']
    findings=[]
    for scene in ['quiet-gunshot-alone','quiet-cannon-alone']:
        case=next(q for q in case_list if q['name']==scene)
        capture=next(q for q in receipt['captures'] if q['scene']==scene and q['mode']=='reduce')
        proof=next(q for q in audit['rows'] if q['scene']==scene and q['mode']=='reduce')
        take=capture['takes'][-1]
        path=WORK/'capture/component'/take['file']
        assert digest(path)==take['sha256'] and proof['accepted']
        with np.load(path) as f:
            pre=f['dryPreroll'];dry=f['dry'].astype(float);wet=f['wet'].astype(float)
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            tmp=Path(tmp)
            phase=proof['selectedQuantumPhase']
            (tmp/'control.json').write_text(json.dumps({'sourceCommit':frozen['sourceCommit'],'phase':phase,'preroll':len(pre)}),encoding='utf8')
            np.concatenate((pre,dry)).astype('<f4').tofile(tmp/'input.f32')
            subprocess.run(['node','tools/qa/component_allocation.mjs',str(tmp)],cwd=ROOT,check=True)
            def rendered(k):return np.fromfile(tmp/(k+'.f32'),'<f4').astype(float)
            components={k:dry-rendered(k) for k in CLASSES}
            remaining=rendered('everything')
            replayed=rendered('native-default')
            priors=rendered('pre-refinement').reshape(-1,257)
            full=np.r_[pre,dry].astype(float)
            upstream=dry-masked(full,priors,phase)[len(pre):]
        total=remaining+sum(components.values())
        default_prediction=dry-.85*sum(components[k] for k in CLASSES[:3])
        replay_error=ratio_db(replayed-wet,wet)
        additive_error=ratio_db(default_prediction-wet,wet)
        assert replay_error<=-45 and additive_error <= -45, (scene,replay_error,additive_error)
        event=case['events'][0]
        a=round(RATE*event['start']);b=round(RATE*event['end'])
        event_energy=np.dot(dry[a:b],dry[a:b])
        windows={}
        for label,stop in [('first20ms',a+int(.02*RATE)),('first50ms',a+int(.05*RATE)),('event',b)]:
            x=dry[a:stop];denom=np.dot(x,x)
            def projected(v):return float(np.dot(v[a:stop],x)/denom)
            shares={k:projected(v) for k,v in components.items()}
            shares['unassigned']=projected(remaining)
            selected=sum(shares[k] for k in CLASSES[:3])
            others=sum(shares[k] for k in CLASSES[3:])
            windows[label]={'startSample':a,'endSampleExclusive':stop,'inputRms':float(np.sqrt(denom/len(x))),
                'inputPeak':float(np.max(abs(x))),'fractionOfEventInputEnergy':float(denom/event_energy),
                'signedProjection':shares,'impactGroup':selected,'preRefinementImpactGroupProjection':projected(upstream),'otherSixClasses':others,'sumIncludingUnassigned':sum(shares.values()),
                'chromeOutputSignedProjection15pct':projected(wet),
                'predictedOutputSignedProjection15pct':1-.85*selected,
                'chromeRmsChangeDb15pct':ratio_db(wet[a:stop],x)}
        findings.append({'scene':scene,'sourceId':event['sourceId'],'capture':take['file'],'captureSha256':take['sha256'],
            'registeredEvent':event,'dryPrerollSamples':len(pre),'hop':256,'quantumPhase':phase,
            'registeredSourceCorrelation':take['registration']['correlation'],
            'defaultReplayErrorVsNativeWetDb':replay_error,'sumOfThreeVsNativeWetDb':additive_error,
            'allNinePlusResidualErrorVsDryDb':ratio_db(total-dry,dry),'windows':windows})
    payload={'archiveSha256':receipt['sha256'],'sourceCommit':frozen['sourceCommit'],'sampleRate':RATE,
        'method':'Post-freeze diagnostic. Per scene, replay the same dry Chrome PCM and preroll at the previously waveform-verified hop phase. For class c set its level to zero and leave all other levels at one; estimate s_c = dry - output. Unassigned is the output when all nine levels are zero. Signed projection = dot(s_c,dry) / dot(dry,dry) on the registered placement intervals. Pre-refinement is a read-only observation of the base nine-class spectral ownership, just before the dedicated impact estimator adjusts it, reconstructed with the native WOLA window. These coefficients measure target-aligned mixture amplitude, not energy fractions, reference stems, or independent class probability. Only the registered default was recorded live for this audit; the nine single-class outputs are exact frozen-model replays. Each example is one associated labeled source with no added bed; source recordings can contain incidental sounds.',
        'cases':findings}
    (OUT/'allocation.json').write_text(json.dumps(payload,indent=2)+'\n',encoding='utf8')
    for rec in findings:
        print(rec['scene'],[(k,round(v['impactGroup'],4),round(v['otherSixClasses'],4),round(v['signedProjection']['unassigned'],4)) for k,v in rec['windows'].items()])


if __name__=='__main__':report()
