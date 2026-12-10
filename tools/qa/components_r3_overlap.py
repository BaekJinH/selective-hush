"""Describe registered source overlap at the actual attested event times after scoring."""
import json
import numpy as np
from component_score import power_ratio
from components_r3 import MANIFEST, OUT, REGISTRY, WORK
from layered_stems import RATE, json_write


def analyze():
    exact=json.loads((OUT/'reference-native.json').read_bytes())['rows']
    records={}
    for row in json.loads(MANIFEST.read_bytes())['cases']:
        if row['name'] not in REGISTRY:continue
        name=row['name'];_,kind,_=REGISTRY[name]
        native=next(r for r in exact if r.get('reference')==name and r.get('scene')==name)
        with np.load(WORK/(name+'.npz')) as inputs:
            target=inputs[kind];rest=sum(inputs[k] for k in inputs if k!=kind)
        events=[e for e in row['events'] if e['class']==kind]
        records[name]=[]
        for i,e in enumerate(events):
            begin=round(RATE*e['start'])
            windows={}
            for ms in (4,10,20,50):
                at=slice(begin,begin+round(ms*RATE/1000))
                s=target[at];b=rest[at]
                windows[str(ms)]=power_ratio(s,b)
            records[name].append(dict(startSeconds=e['start'],targetToAllOtherSourcesDb=windows,
                first20msNativeResidualDb=native.get('first20msResidualDb',[None]*len(events))[i]))
    json_write(OUT/'overlap.json',dict(method='Input-only RMS ratio of the known target source to the simultaneous sum of the four other known sources at registered target starts. Cross-referenced to captured exact-mode error for descriptive diagnostics only; the frozen production model and gate remain unchanged.',scenes=records))


if __name__=='__main__':
    analyze()
