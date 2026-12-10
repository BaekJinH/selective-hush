"""Independent quantized-PyTorch vectors for the full-band streaming mask adapter."""
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import torch

spec=importlib.util.spec_from_file_location("context",Path(__file__).with_name("train-context-gunshot.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
torch.set_num_threads(2)
packed=json.loads(m.MODEL.read_bytes())
net=m.load_weights(packed)
cases=[]
configurations=[(rate,n,pattern,"settled") for rate,n in [(16000,256),(44100,1024),(48000,1024),(96000,2048)] for pattern in ("legacy","fullband")]
configurations.extend([(16000,256,"fullband","cold"),(48000,1024,"fullband","cold")])
for rate,n,pattern,phase in configurations:
    frames=30 if phase=="cold" else 86 if pattern=="fullband" else 90
    k=np.arange(n//2+1)
    hz=k*rate/n
    values=[]
    for t in range(frames):
        attack=np.exp(-(t%13)/1.8) if t>=13 else 0
        bg=.008*np.exp(-((hz-(430+24*np.sin(t*.15)))/80)**2)+.00007
        burst=attack*(.042*np.exp(-hz/850)+.006*np.exp(-((hz-2700)/1900)**2))*(.45+.55*np.sin(.23*k+.39*t)**2)
        fragment_attack=np.exp(-((t-2)%13)/3.1) if t>=15 and pattern=="fullband" else 0
        fragments=fragment_attack*(.011*np.exp(-((hz-10500)/1800)**2)+.008*np.exp(-((hz-15700)/2200)**2)+.004*np.exp(-((hz-20500)/1700)**2))*(.35+.65*np.sin(.131*k+.27*t)**2)
        values.append(bg+burst+fragments)
    # Model input samples native FFT magnitudes at the physical training grid.
    native=np.stack(values)
    mag=m.grid(native,rate,n)
    with torch.no_grad():
        logits=net(torch.from_numpy(m.inputs(mag)[None].astype(np.float32)))[0,frames-1-4].numpy()
    probability=1/(1+np.exp(-np.clip(logits-packed["logitOffset"],-20,20)))
    indices=sorted(set([1,6,16,37,60,90,min(n//2-1,180),min(n//2-1,250),min(n//2-1,400),n//2-1]))
    expected=np.interp(hz[indices],m.FREQUENCIES,probability)
    expected[hz[indices]>m.FREQUENCIES[-1]]=0
    cases.append(dict(rate=rate,n=n,pattern=pattern,phase=phase,inputFrames=frames,indices=indices,expected=expected.tolist()))
m.save(Path("packages/engine/test/selective/context-mask-parity.json"),dict(modelSha256=hashlib.sha256(m.MODEL.read_bytes()).hexdigest(),cases=cases))
print("wrote ten native-rate parity vectors, including two cold-history cases")
