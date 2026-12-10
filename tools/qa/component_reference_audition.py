"""Assemble equal-scale Chrome process-loopback captures of a generated playback fixture."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile


def main():
    p=ArgumentParser(description=__doc__)
    for key in ('baseline-audio','candidate-audio','baseline-json','candidate-json','output'):
        p.add_argument('--'+key,type=Path,required=True)
    a=p.parse_args()
    baseline=json.loads(a.baseline_json.read_text(encoding='utf8'));candidate=json.loads(a.candidate_json.read_text(encoding='utf8'))
    for name in ('reference-controls.json','mixture-0.f32','mixture-4.f32'):
        assert baseline['fixtures'][name]==candidate['fixtures'][name],name
    parts=[];entries=[];total=0;gain_scale=1.
    for run,folder,mode in [(baseline,a.baseline_audio,'original'),(baseline,a.baseline_audio,'four-registered'),
                            (candidate,a.candidate_audio,'four-registered')]:
        f=folder/(mode+'.wav');digest=sha256(f.read_bytes()).hexdigest()
        row=next(x for x in run['audition'] if x['mode']==mode)
        assert row['sha256']==digest
        rate,x=wavfile.read(f);assert x.shape==(rate*4,2)
        if np.issubdtype(x.dtype,np.integer):x=x.astype(float)/max(-np.iinfo(x.dtype).min,np.iinfo(x.dtype).max)
        if parts:parts.append(np.zeros((rate//2,2)));total+=rate//2
        parts.append(x);entries.append({'startSeconds':total/rate,'durationSeconds':len(x)/rate,'mode':mode,
            'archive':run['zip'],'archiveSha256':run['sha256'],'inputWavSha256':digest,
            'dryBedCorrelation':row['dryBedCorrelation']});total+=len(x)
    pcm=np.concatenate(parts)*gain_scale
    assert np.max(abs(pcm))<1
    wavfile.write(a.output,rate,np.rint(pcm*32768).clip(-32768,32767).astype('<i2'))
    meta={'file':a.output.name,'sha256':sha256(a.output.read_bytes()).hexdigest(),'sampleRate':rate,
        'durationSeconds':total/rate,'commonGain':gain_scale,'stereo':True,'sequence':entries}
    a.output.with_suffix('.json').write_text(json.dumps(meta,indent=2)+'\n',encoding='utf8')


if __name__=='__main__':main()
