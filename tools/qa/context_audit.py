"""Check the evaluator with known component gains and an independent dry delay."""
import numpy as np
from scipy.io import wavfile
from scipy.signal import sosfilt
from scipy.ndimage import fourier_shift

from context_chrome import registration, fit, frame_rms, BANDS, preserved, threshold
from context_stems import EVIDENCE, WORK, INPUT, RATE
from layered_stems import digest, json_write, rms

if __name__=='__main__':
    name='rifle-linked'
    with np.load(WORK/(name+'.npz')) as source: tracks={k:v for k,v in source.items()}
    target=sum(tracks[k] for k in ('body','debris','blast'))
    dry=sum(tracks.values());active=np.repeat(frame_rms(target)>.001,480)
    expected=20*np.log10(.15)
    measured=fit(dry,dry-.85*target,tracks,active)
    assert all(abs(measured[k]-expected)<1e-9 for k in ('body','debris','blast'))
    assert all(abs(measured[k])<1e-9 for k in ('speech','music'))
    rate,encoded=wavfile.read(WORK/(name+'.wav'));assert rate==RATE
    reference=encoded.astype(float)/32768
    delayed=np.concatenate([np.zeros(2),reference[:-2]])
    a=WORK/'registration-audit-a.npz';b=WORK/'registration-audit-b.npz'
    np.savez(a,dry=delayed,wet=np.zeros_like(delayed))
    np.savez(b,dry=delayed,wet=-delayed*1e5)
    first,second=registration(WORK/(name+'.wav'),a),registration(WORK/(name+'.wav'),b)
    assert first==second,'The output changed the fitted source clock'
    assert first['correlation']>.9999 and abs(np.median(first['offsets'])-2)<.01
    assert preserved({'a':None},['a']) is None
    assert preserved({'a':0,'b':None},['a','b']) is None
    assert threshold(None,-6,'below') is None
    dropout=delayed.copy();dropout[RATE:RATE+4800]=0
    c=WORK/'registration-audit-dropout.npz';np.savez(c,dry=dropout,wet=dropout)
    rejected=registration(WORK/(name+'.wav'),c)
    assert rejected['correlation']==0 and rejected['minimumEnergetic100msCorrelation']==0
    f=WORK/'registration-audit-fractional.npz'
    fractional=np.fft.ifft(fourier_shift(np.fft.fft(reference),.497)).real
    np.savez(f,dry=fractional,wet=np.zeros_like(fractional))
    recovered=registration(WORK/(name+'.wav'),f)
    assert recovered['method']=='constant-dry-offset'
    assert recovered['correlation']>.9999 and abs(recovered['offsets'][0]-.497)<.001
    json_write(EVIDENCE/'evaluator-audit.json',{
        'kind':'Synthetic evaluator verification, not Chrome playback',
        'inputManifestSha256':digest(INPUT),'knownOracleTargetDb':float(expected),'oracleProjectionDb':measured,
        'knownDryDelaySamples':2,'estimatedMedianDryDelaySamples':float(np.median(first['offsets'])),
        'dryReferenceCorrelation':first['correlation'],'wetSignalDoesNotAffectRegistration':first==second,
        'energetic100msDryDropoutRejected':rejected['correlation']==0,
        'unmeasurableComponentsAreUnverified':preserved({'a':None},['a']) is None,
        'independentFftFractionalDelaySamples':.497,'recoveredFractionalDelaySamples':recovered['offsets'][0],
        'fractionalRegistrationMethod':recovered['method'],'fractionalDryCorrelation':recovered['correlation'],
        'recordedCasingFilteredRmsOverFullbandRms':{name:float(rms(sosfilt(sos,tracks['debris']))/rms(tracks['debris'])) for name,sos in BANDS.items()}})
    print('oracle component gains and dry-only two-sample registration passed')
