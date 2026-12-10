"""Signed regression vectors for multi-select stereo and stream re-entry after silence."""
import hashlib
import json
import numpy as np
import torch
import component_r3_data as data
from component_r2_parity import render,v1
from train_component_competition import CompetitiveNet
from score_component_r2 import read_layers

tr=data.tr


def vector():
    path=tr.MODEL.with_name("component-mask-v3.json")
    model=json.loads(path.read_bytes())
    if model["impactFeatures"]!="joint" or model["coherenceOffset"] or model["priorLevelOffset"]:
        raise ValueError("Unsupported frozen layout")
    # The v2 research parity renderer supports the same three-logit competitive
    # architecture under its earlier family name.
    model={**model,"impactFeatures":"competition"}
    base=read_layers(tr.Model(),model["layers"])
    net=read_layers(CompetitiveNet(),model["impactLayers"])
    old=json.loads((tr.ROOT/"packages/engine/test/selective/components-quantized.json").read_bytes())
    levels=old["levels"];ix=old["indices"]
    l,r=[render(v1.wave(8192,ch),levels,model,base,net) for ch in (False,True)]
    result={"modelSha256":hashlib.sha256(path.read_bytes()).hexdigest(),"levels":levels,"indices":ix,
            "left":l[ix].tolist(),"right":r[ix].tolist(),"rmsLeft":float(np.sqrt(np.mean(l*l))),
            "rmsRight":float(np.sqrt(np.mean(r*r)))}
    # At runtime a captured tab can emit many silent callbacks before speech or music.
    silent=24576
    source=np.r_[np.zeros(silent,"f"),v1.wave(4096,False)]
    start=render(source,{"gunshot":.15,"explosion":.15,"fragment":.15},model,base,net)
    idx=(silent+tr.N+np.array([0,7,18,96,270,441,790,945,1901,3104])).tolist()
    result["warmedStart"]={"leadingZeros":silent,"indices":idx,"output":start[idx].tolist(),
                           "first20Rms":float(np.sqrt(np.mean(start[silent+tr.N:silent+tr.N+960]**2)))}
    tr.dump(tr.ROOT/"packages/engine/test/selective/components-quantized-v3.json",result)


if __name__=="__main__":
    torch.set_num_threads(2);vector()
