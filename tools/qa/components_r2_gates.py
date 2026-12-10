"""Report the registered per-source gates and direct dry/wet continuity checks."""
import json

import numpy as np

from component_score import power_ratio
from components_r2_inputs import MANIFEST, OUT, WORK
from layered_stems import RATE, digest, json_write


def main(*,out=OUT,work=WORK,manifest=MANIFEST):
    tests=('burst','artillery','casings')
    results={}
    for release in ('baseline','candidate'):
        capture=json.loads((out/f'{release}-captures.json').read_bytes())
        assert digest(manifest)==capture['inputManifestSha256']
        audit=json.loads((out/f'{release}-mask-audit.json').read_bytes())
        assert capture['sha256']==audit['archiveSha256']
        values={(r['scene'],r['mode']):r for r in audit['rows']}
        direct=[]
        for c in capture['captures']:
            t=c['takes'][-1]
            path=work/'capture'/release/t['file']
            assert digest(path)==t['sha256']
            with np.load(path) as arr:
                dry,wet=arr['dry'].astype(float),arr['wet'].astype(float)
            size=RATE//100
            dry_rms=np.sqrt(np.mean(dry[:len(dry)//size*size].reshape(-1,size)**2,axis=1))
            wet_rms=np.sqrt(np.mean(wet[:len(wet)//size*size].reshape(-1,size)**2,axis=1))
            loud=dry_rms>=10**(-45/20)
            silent=loud & (wet_rms<10**(-70/20))
            direct.append(dict(scene=c['scene'],mode=c['mode'],rawSampleCount=len(dry),
                maxWetMinusDry=float(np.max(abs(wet-dry))),mixtureGainDb=power_ratio(wet,dry),
                sceneStart20msGainDb=power_ratio(wet[:RATE//50],dry[:RATE//50]),
                sceneStart170msGainDb=power_ratio(wet[:17*size],dry[:17*size]),
                aboveMinus45DbfsFrames=int(np.sum(loud)),
                newSilent10msFrames=int(np.sum(silent)),newSilentFrameStartMs=(10*np.flatnonzero(silent)).tolist(),
                above20DbDips=int(np.sum(loud & (wet_rms<.1*dry_rms)))))
        gates={}
        for mode,limit in [('reduce',-6),('mute',-40)]:
            if not all((t,mode) in values for t in tests):continue
            rows=[]
            for test in tests:
                r=values[test,mode]
                entry={'scene':test,'sourceAttribution':r.get('accepted',False)}
                rows.append(entry)
                if not entry['sourceAttribution']:
                    entry['decision']='UNVERIFIED'
                    continue
                d=r['activeRmsChangeDb'];first=r['firstTargetRmsChangeDb']['20']
                bed=abs(d['speech'])<=1 and abs(d['music'])<=1
                entry.update(earlyDb=first,overallDb=d['selectedCombined'],speechDb=d['speech'],musicDb=d['music'],
                             first20Pass=first<=limit,wholePass=d['selectedCombined']<=limit,backgroundPass=bed,
                             decision='PASS' if first<=limit and d['selectedCombined']<=limit and bed else 'FAIL')
            gates[mode]=dict(rows=rows,passCount=sum(x['decision']=='PASS' for x in rows),n=len(rows))
        cold=[dict(scene=r['scene'],mode=r['mode'],gain20msDb=r['sceneStart20msGainDb'],
                   gain170msDb=r['sceneStart170msGainDb'],
                   withinOneDbOnBoth=abs(r['sceneStart20msGainDb'])<=1 and abs(r['sceneStart170msGainDb'])<=1,
                   newSilentFramesFirst170ms=sum(ms<170 for ms in r['newSilentFrameStartMs']),
                   cleanControlWholeSilentFrames=r['newSilent10msFrames'] if r['scene']=='clean-bed' else None)
              for r in direct if r['scene'] in tests+('clean-bed',) and r['mode'] in ('reduce','mute')]
        results[release]=dict(captures=len(capture['captures']),sampleRate=RATE,
            browser=capture['browser'],pageErrors=capture.get('pageErrors'),archiveSha256=capture['sha256'],
            attemptedTakes=sum(len(c['takes']) for c in capture['captures']),sourceAccepted=sum(bool(r.get('accepted')) for r in audit['rows']),
            native=direct,sourceGates=gates,bedOnlyOnsets=cold)
    json_write(out/'native-gates.json',results)


if __name__=='__main__':
    main()
