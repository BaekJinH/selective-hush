"""Decompose real captured output using a waveform-verified replay of the same mixture mask."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from component_chrome import LEVELS
from component_inputs import MANIFEST, OUT, WORK
from component_score import power_ratio
from layered_p90 import shifted_reference
from layered_stems import RATE, ROOT, digest, json_write


def masked(x, masks, pad):
    size=(masks.shape[1]-1)*2
    hop=size//2
    window=np.sin(np.pi*(np.arange(size)+.5)/size)
    full=np.pad(x,(pad+hop,3*size))
    removal=np.zeros(len(full))
    for frame,mask in enumerate(masks):
        i=frame*hop
        if i+size>len(full):break
        spec=np.fft.rfft(full[i:i+size]*window)
        removal[i:i+size]+=np.fft.irfft(spec*mask,size)*window
    start=pad+hop
    return x-removal[start:start+len(x)]


def ratios(stems,changed,include,selected):
    row={k:power_ratio(changed[k][include],v[include]) for k,v in stems.items()
         if np.linalg.norm(v[include])>1e-5}
    present=[k for k in stems if k in selected]
    if present:
        row['selectedCombined']=power_ratio(sum(changed[k][include] for k in present),
                                            sum(stems[k][include] for k in present))
    return row


def run(label, *, working_dir=WORK, evidence_dir=OUT, manifest=MANIFEST, engine_entry=None):
    receipt=json.loads((evidence_dir/(label+'-captures.json')).read_bytes())
    cases={r['name']:r for r in json.loads(manifest.read_bytes())['cases']}
    rows=[]
    for r in receipt['captures']:
        scene=cases[r['scene']]
        final=r['takes'][-1]
        path=working_dir/'capture'/label/final['file']
        assert digest(path)==final['sha256']
        reg=final['registration'];levels=LEVELS[r['mode']] if label!='legacy' else LEVELS['reduce']
        info={'scene':r['scene'],'mode':r['mode'],'registration':reg['correlation']}
        rows.append(info)
        if reg['correlation']<.98:continue
        with np.load(path) as f:
            dry=f['dry'].astype(float);wet=f['wet'].astype(float)
            if label!='legacy':
                preroll=f['dryPreroll']
                clk=int(f['inputStartFrame'])
        with np.load(working_dir/(r['scene']+'.npz')) as src:
            stems={k:shifted_reference(src[k],reg['centers'],reg['offsets']) for k in src}
        if label=='legacy':
            good=np.flatnonzero(abs(dry)>1e-5)
            gain=np.interp(np.arange(len(dry)),good,wet[good]/dry[good])
            rebuild=dry*gain
            changed={k:v*gain for k,v in stems.items()}
        else:
            hop=r['delaySamples']//2
            assert hop%128==0
            # Worklet construction begins on a 128-sample Chrome quantum boundary,
            # which leaves two possible phases of the 256-sample mask hop at 48 kHz.
            offsets=list(range((clk-len(preroll))%128,hop,128))
            with tempfile.TemporaryDirectory(dir=working_dir) as dirname:
                folder=Path(dirname)
                (folder/'control.json').write_text(json.dumps(dict(levels=levels,preroll=len(preroll),offsets=offsets,engineEntry=engine_entry)),encoding='utf8')
                np.concatenate([preroll,dry]).astype('<f4').tofile(folder/'input.f32')
                subprocess.run(['node','tools/qa/component_masks.mjs',str(folder)],cwd=ROOT,check=True)
                errors={}
                for offset in offsets:
                    tmp=np.fromfile(folder/f'{offset}.wet.f32','<f4')
                    errors[offset]=float(np.linalg.norm(tmp-wet))
                offset=min(errors,key=errors.get)
                info['phaseErrorsVsWetDb']={str(k):float(20*np.log10(max(1e-15,v)/max(1e-12,np.linalg.norm(wet)))) for k,v in errors.items()}
                info['selectedQuantumPhase']=offset
                masks=np.fromfile(folder/f'{offset}.masks.f32','<f4').reshape(-1,hop+1)
                rebuild=masked(np.concatenate([preroll,dry]),masks,offset)[len(preroll):]
                changed={k:masked(v,masks,offset+len(preroll)) for k,v in stems.items()}
        reconstruction=power_ratio(wet-rebuild,wet)
        source_error=power_ratio(sum(stems.values())-dry,dry)
        source_wet_error=power_ratio(sum(changed.values())-wet,wet)
        info.update(replayedWetErrorVsWetDb=reconstruction,dryStemSumErrorVsDryDb=source_error,
                    processedStemSumErrorVsWetDb=source_wet_error)
        info['accepted']=bool(reconstruction is not None and reconstruction<=-45 and
                              source_error is not None and source_error<=-18 and
                              source_wet_error is not None and source_wet_error<=-18)
        if not info['accepted']:continue
        active=np.zeros(len(dry),bool)
        for event in scene['events']:
            if event['class'] in (levels or LEVELS['reduce']):
                active[round(RATE*event['start']):round(RATE*event['end'])]=True
        if not any(active):active[:]=True
        info['activeRmsChangeDb']=ratios(stems,changed,active,levels)
        info['activeWaveformDifferenceRelativeToEachStemDb']={
            k:power_ratio((changed[k]-v)[active],v[active]) for k,v in stems.items()}
        if scene['events']:
            first=min(scene['events'],key=lambda e:e['start'])
            i=round(RATE*first['start'])
            info['firstTarget']=first['class']
            info['firstTargetRmsChangeDb']={str(ms):power_ratio(changed[first['class']][i:i+ms*RATE//1000],
                stems[first['class']][i:i+ms*RATE//1000]) for ms in (10,20,50)}
        if 'fragment' in stems:
            band=butter(4,8000,fs=RATE,btype='highpass',output='sos')
            info['fragmentAbove8kRmsDb']=power_ratio(sosfilt(band,changed['fragment']),sosfilt(band,stems['fragment']))
    json_write(evidence_dir/(label+'-mask-audit.json'),dict(archiveSha256=receipt['sha256'],method='Mono controlled scenes only. Fixed production mask replay validated against native wet. Source contributions derived by applying the same mixture mask separately to sample-aligned stems. Two possible worklet quantum phases checked; no model or acoustic parameter optimized. Require total replay error below -45 dB and registered stem-sum errors below -18 dB. These are estimates conditional on measured reconstruction.',rows=rows))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('label',choices=('legacy','component'))
    run(p.parse_args().label)
