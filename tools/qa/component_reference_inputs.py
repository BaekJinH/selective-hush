"""Prepare two local development instances for the optional example-guided path."""
import json
import subprocess
import numpy as np
from layered_stems import ROOT, RATE, digest, foremost_peak_excerpt, music, put

WORK = ROOT / 'work/component-reference'
OUT = ROOT / 'eval/component-preview'


def prepare():
    roster = json.loads((OUT/'training-sources.json').read_bytes())['roster']
    used = []
    def read(source_id):
        row = next(r for r in roster if r['source'].rstrip('/').endswith('/'+source_id))
        path = ROOT / row['path']
        assert digest(path) == row['sha256']
        used.append(row)
        pcm = subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-t','30','-f','f32le','-ac','1','-ar','48000','-'])
        return np.frombuffer(pcm, dtype='<f4').copy()
    WORK.mkdir(parents=True, exist_ok=True)
    def scale(x, peak):
        return x * (peak/max(abs(x)))
    first = foremost_peak_excerpt(read('160590'),.45)
    other = foremost_peak_excerpt(read('371548'),.45)
    speech = read('60689')
    bed = scale(np.resize(speech,4*RATE),.115) + scale(music(1,4*RATE),.055)
    scale(first,.6).astype('<f4').tofile(WORK/'reference.f32')
    bed.astype('<f4').tofile(WORK/'bed.f32')
    for name,wave in [('same',first),('different',other)]:
        track = np.zeros(len(bed))
        for when in [1,2.2]: put(track,scale(wave,.105),when)
        track.astype('<f4').tofile(WORK/(name+'.f32'))
    (WORK/'sources.json').write_text(json.dumps(used,ensure_ascii=False,indent=2),encoding='utf8')


if __name__ == '__main__':
    prepare()
