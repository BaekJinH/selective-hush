"""Check native paired PCM for new gaps and large short-term dips on the mixed scenes."""
import json
import numpy as np
from component_inputs import OUT, WORK
from layered_stems import digest, json_write


def longest(flags):
    padded = np.r_[False, flags, False].astype(np.int8)
    start = np.flatnonzero(np.diff(padded) == 1)
    end = np.flatnonzero(np.diff(padded) == -1)
    return int(max(end - start, default=0))


rows = []
for variant in ('legacy', 'component'):
    receipt = json.loads((OUT/(variant+'-captures.json')).read_bytes())
    for take in receipt['captures']:
        if take['mode'] not in ('legacy','reduce','mute') or take['scene'] not in ('quiet-rifle','barrage','clean-bed'):
            continue
        last = take['takes'][-1]
        path = WORK/'capture'/variant/last['file']
        assert digest(path) == last['sha256']
        with np.load(path) as pair:
            dry, wet = (pair[k].astype(float) for k in ('dry', 'wet'))
        samples = len(dry)//480*480
        def rms(x):
            return np.sqrt(np.mean(x[:samples].reshape(-1,480)**2,axis=1))
        x,y = rms(dry),rms(wet)
        eligible = x >= 10**(-45/20)
        deep = eligible & (y <= x*10**(-20/20))
        quiet = eligible & (y <= 10**(-70/20))
        rows.append(dict(variant=variant,mode=take['mode'],scene=take['scene'],alignedFinalTake=last['file'],
                         inputActiveFrames=int(eligible.sum()),framesAttenuated20dB=int(deep.sum()),
                         maxConsecutiveDeepMs=10*longest(deep),newNearSilentFrames=int(quiet.sum()),
                         maxConsecutiveNewNearSilentMs=10*longest(quiet)))
json_write(OUT/'continuity.json',dict(
    method='Nonoverlapping 10 ms frames of simultaneously recorded dry and wet mixed output. Input RMS at least -45 dBFS, new near-silence below -70 dBFS; separately count gain dips of at least 20 dB. This does not measure listener-rated naturalness, individual background stems, or all possible clicks.',
    rows=rows))
