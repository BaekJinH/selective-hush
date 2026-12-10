"""Check the independent onset observer on known schedules, including no 800 Hz marker."""
from pathlib import Path
import json
import numpy as np
from timing_tones import analyse


def run():
    rate=48000; rows=[]
    duration=round(.055*rate)
    for delay_ms,amplitude,rise_ms in [(0,.08,0),(20,.08,0),(72,.01,0),(103,.004,0),
                                        (137,.02,8),(245,.008,3),(82,0,0)]:
        mix=np.zeros(rate*4)
        frame=np.arange(duration)
        target=amplitude*np.sin(2*np.pi*800*frame/rate)*np.minimum(1,frame/max(1,rise_ms*.001*rate))
        control=.08*np.sin(2*np.pi*2200*frame/rate)
        for i in range(7):
            t=round((.25+i*.45)*rate)
            mix[t:t+duration]+=control
            t+=round(delay_ms*.001*rate)
            mix[t:t+duration]+=target
        quantized=np.rint(mix*32767)/32768
        result=analyse(quantized,rate)
        observed=result['medianMs']
        error=abs(observed-delay_ms) if observed is not None else None
        passed=(len(result['controlOnsetsMs'])==7 and
                (len(result['testOnsetsMs'])==7 and error<=4 if amplitude else not result['testOnsetsMs']))
        rows.append({'expectedMs':delay_ms if amplitude else None,'targetAmplitude':amplitude,'targetRiseMs':rise_ms,
            'observedMs':observed,'count':len(result['testOnsetsMs']),'referenceCount':len(result['controlOnsetsMs']),
            'absErrorMs':error,'passed':passed})
    out=Path(__file__).resolve().parents[2]/'eval/components-r2/timing-observer-calibration.json'
    out.write_text(json.dumps({'generatedStimuliOnly':True,'rateHz':rate,'cases':rows},indent=2)+'\n',encoding='utf8')
    if not all(row['passed'] for row in rows):raise RuntimeError(repr(rows))
    print(rows)

if __name__=='__main__':run()
