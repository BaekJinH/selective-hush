"""Measure first audible source reduction on the previously captured 0.8.2.0 Chrome scenes."""
import json
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from component_chrome import LEVELS
from component_mask_audit import masked
from component_score import power_ratio
from components_r3 import MANIFEST, OUT, ROOT, WORK
from layered_p90 import shifted_reference
from layered_stems import RATE, digest, json_write


def window_levels(original, changed, start, stop):
    step = RATE // 100
    count = (stop-start)//step
    dry = original[start:start+count*step].reshape(-1, step)
    wet = changed[start:start+count*step].reshape(-1, step)
    a = np.mean(dry**2, axis=1)
    b = np.mean(wet**2, axis=1)
    return a >= 10**(-55/10), 10*np.log10(np.maximum(1e-24,b)/np.maximum(1e-24,a))


def first_confirmed(eligible):
    pairs = np.flatnonzero(eligible[:-1] & eligible[1:])
    return int((pairs[0]+2)*10) if len(pairs) else None


def score():
    data = json.loads((OUT/'candidate-captures.json').read_bytes())
    audit = json.loads((OUT/'candidate-mask-audit.json').read_bytes())
    assert data['sha256'] == audit['archiveSha256']
    scenes = {s['name']:s for s in json.loads(MANIFEST.read_bytes())['cases']}
    engine = WORK/'engine-copies/c372925b60921a0203410dda1650f6ca2f771114/packages/engine/src/component-separator.ts'
    assert engine.is_file()
    rows = []
    for cut in data['captures']:
        name = cut['scene']
        if cut['mode'] != 'reduce' or not scenes[name]['events']:
            continue
        gate = next(r for r in audit['rows'] if r['scene']==name and r['mode']=='reduce')
        assert gate['accepted']
        take = cut['takes'][-1]
        path = WORK/'capture/candidate'/take['file']
        assert digest(path)==take['sha256']
        reg = take['registration']
        phase = gate['selectedQuantumPhase']
        with np.load(path) as f:
            dry,wet,pre = f['dry'],f['wet'],f['dryPreroll']
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            folder=Path(tmp)
            (folder/'control.json').write_text(json.dumps(dict(levels=LEVELS['reduce'],preroll=len(pre),
                    offsets=[phase],engineEntry=str(engine))),encoding='utf8')
            np.concatenate([pre,dry]).astype('<f4').tofile(folder/'input.f32')
            subprocess.run(['node','tools/qa/component_masks.mjs',tmp],cwd=ROOT,check=True)
            masks=np.fromfile(folder/f'{phase}.masks.f32','<f4').reshape(-1,257)
        rendered=masked(np.r_[pre,dry],masks,phase)[len(pre):]
        assert power_ratio(wet-rendered,wet) < -45
        with np.load(WORK/(name+'.npz')) as f:
            stems={k:shifted_reference(f[k],reg['centers'],reg['offsets']) for k in f}
        edits={k:masked(v,masks,phase+len(pre)) for k,v in stems.items()}
        for e in scenes[name]['events']:
            start,stop = (round(e[k]*RATE) for k in ('start','end'))
            key=e['class']
            active,gain=window_levels(stems[key],edits[key],start,stop)
            bed_ok=np.ones(len(active),dtype=bool)
            for bed in ('speech','music'):
                if bed in stems:
                    audible,bg=window_levels(stems[bed],edits[bed],start,stop)
                    bed_ok &= ~audible | (np.abs(bg)<=1)
            rows.append(dict(scene=name,sound=key,source=e['sourceId'],at=e['start'],
                sixDbMs=first_confirmed(active & (gain<=-6)),endpoint20PctMs=first_confirmed(active & (gain<=20*np.log10(.2))),
                sixDbWithBedMs=first_confirmed(active & (gain<=-6) & bed_ok)))
    groups={}
    for stage in ['compound','isolated']:
        selected=[r for r in rows if r['scene'].startswith('isolated')==(stage=='isolated')]
        for k in sorted({r['sound'] for r in selected}):
            sounds=[r for r in selected if r['sound']==k]
            entry={'events':len(sounds)}
            for metric in ('sixDbMs','endpoint20PctMs','sixDbWithBedMs'):
                lat=[float('inf') if r[metric] is None else r[metric] for r in sounds]
                med=float(np.median(lat))
                entry[metric]={'ever':int(np.count_nonzero(np.isfinite(lat))),'within150':sum(n<=150 for n in lat),
                    'medianMsIncludingMisses':med if np.isfinite(med) else None}
            groups[f'{stage}/{k}']=entry
    json_write(OUT/'component-endpoints.json',dict(archive=data['sha256'],
        method='Post-freeze diagnostic on already recorded native mono mixes. Start time is the registered onset. Count the end of the first two consecutive complete 10ms windows with original target >= -55 dBFS and specified gain ratio. In the bed-preserved variant require every concurrently active speech/music window within ±1 dB. Missing endpoints count as infinity (null if the median is infinite). Repeated uses of the same sources do not estimate population recall or original detector A4.',summary=groups,events=rows))
    print(json.dumps(groups))


if __name__=='__main__':
    score()
