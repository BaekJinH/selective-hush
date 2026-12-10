"""Frequency-selective sustained onset estimates for the paired Chrome test tones."""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def detect(samples,rate,hz):
    # The generated tones last 55 ms. Each 10 ms window contains integral
    # cycles of *both* probes; unrelated leading/trailing edges last at most
    # one window. Require a longer run so an edge cannot count as a tone.
    window=round(.010*rate)
    hop=max(1,round(.001*rate))
    data=sliding_window_view(samples,window)[::hop]
    phase=2*np.pi*hz*np.arange(window)/rate
    cosine=np.cos(phase);sine=np.sin(phase)
    energy=np.hypot(np.einsum('ij,j->i',data,cosine),np.einsum('ij,j->i',data,sine))*2/window
    high=energy>=max(1e-6,.20*energy.max(initial=0.))
    edges=np.flatnonzero(np.diff(np.r_[False,high,False]))
    minimum=int(np.ceil(.018*rate/hop))
    first=[(i*hop+window/2)*1000/rate for i,j in zip(edges[::2],edges[1::2]) if j-i>=minimum]
    return first,float(energy.max(initial=0.))


def analyse(samples,rate):
    onsets=[detect(samples,rate,hz) for hz in (800,2200)]
    target,control=(x[0] for x in onsets)
    paired=[t-c for t,c in zip(target,control)] if len(target)==len(control) else []
    return {'sampleRate':rate,'testOnsetsMs':target,'controlOnsetsMs':control,'testMinusControlMs':paired,
            'medianMs':float(np.median(paired)) if paired else None,
            'peakFrequencyAmplitudes':[x[1] for x in onsets],
            'method':'10 ms sine/cosine projection at each marker frequency, 1 ms hop; first 20%-peak crossing sustained >=18 ms.'}
