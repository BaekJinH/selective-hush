"""Pinned source-reserved native tabCapture comparison, WAV export and mask replay."""
import argparse
import asyncio
import io
import json
import subprocess
from pathlib import Path
from zipfile import ZipFile

import numpy as np

import component_chrome
import component_live
import component_mask_audit
from component_score import write_audio
from components_r2_inputs import MANIFEST, OUT, ROOT, WORK
from layered_stems import RATE, digest, json_write

INPUT_SHA='cbd029b61a995a15c9a5098000753700da4fb4564276625f8d940e3c99aa8a82'
BASELINE_SHA='de17f9d9504091d4cad2809ba443e46b3eca3a4124589840d4536ddaf1ee8fba'
BASELINE_SOURCE='70be5e6c7492b172bf045535ae8f0569038c4828'


def audit(args, *, baseline_source=BASELINE_SOURCE,work=WORK,out=OUT,manifest=MANIFEST):
    # Import the fixed separator and local dependencies from the same source revision as each ZIP.
    commit=baseline_source if args.label=='baseline' else args.commit
    if not commit:
        raise ValueError('Supply the source freeze to replay the candidate')
    revision=subprocess.check_output(['git','rev-parse',commit+'^{commit}'],cwd=ROOT,text=True).strip()
    folder=work/'engine-copies'/revision
    folder.mkdir(parents=True,exist_ok=True)
    raw=subprocess.check_output(['git','archive','--format=zip',revision,'packages/engine/src'],cwd=ROOT)
    with ZipFile(io.BytesIO(raw)) as archive:
        archive.extractall(folder)
    component_mask_audit.run(args.label,working_dir=work,evidence_dir=out,manifest=manifest,
        engine_entry=str(folder/'packages/engine/src/component-separator.ts'))


def listen(*,work=WORK,out_dir=OUT,input_sha=INPUT_SHA,previous='0.8.0.1'):
    outputs=[]
    captures={}
    for label in ('baseline','candidate'):
        data=json.loads((out_dir/f'{label}-captures.json').read_bytes())
        assert data['inputManifestSha256']==input_sha
        for r in data['captures']:
            t=r['takes'][-1]
            path=work/'capture'/label/t['file']
            assert digest(path)==t['sha256']
            with np.load(path) as f:
                captures[label,r['mode'],r['scene']]=(f['dry'].copy(),f['wet'].copy(),t['registration']['correlation'])
    for name in ('burst','artillery','casings'):
        dry,reduce,_=captures['candidate','reduce',name]
        old=captures['baseline','reduce',name][1]
        mute=captures['candidate','mute',name][1]
        out=out_dir/(name+'-comparison.wav')
        gap=np.zeros(round(.65*RATE))
        write_audio(out,np.concatenate([dry,gap,old,gap,reduce,gap,mute]))
        outputs.append(dict(scene=name,file=out.name,sha256=digest(out),lengthSeconds=17.95,
            segmentStartsSeconds=[0,4.65,9.30,13.95],
            modes=['Chrome original',previous+' at 15%','candidate at 15%','candidate at mute'],
            dryRegistrations={k:captures[label,mode,name][2] for k,label,mode in (
                ('baseline','baseline','reduce'),('candidateReduce','candidate','reduce'),('candidateMute','candidate','mute'))}))
    json_write(out_dir/'listening.json',outputs)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=('capture','live','audit','listen'))
    p.add_argument('label',choices=('baseline','candidate'))
    p.add_argument('--browser')
    p.add_argument('--archive',type=Path)
    p.add_argument('--sha256')
    p.add_argument('--commit')
    p.add_argument('--resume',action='store_true')
    args=p.parse_args()
    assert digest(MANIFEST)==INPUT_SHA
    if args.operation in ('capture','live'):
        assert args.archive and args.browser and args.sha256
        if args.label=='baseline':
            assert args.sha256==BASELINE_SHA
        args.legacy=False
    if args.operation=='capture':
        asyncio.run(component_chrome.run(args,manifest=MANIFEST,manifest_sha=INPUT_SHA,
            working_dir=WORK,evidence_dir=OUT,archive_label=args.label,
            modes={'reduce'} if args.label=='baseline' else None))
    elif args.operation=='audit':
        audit(args)
    elif args.operation=='listen':
        listen()
    else:
        assert args.label=='candidate'
        burst=next(c for c in json.loads(MANIFEST.read_bytes())['cases'] if c['name']=='burst')
        asyncio.run(component_live.run(args,local=WORK/'burst.wav',local_sha=burst['inputSha256'],
            evidence_dir=OUT,measure_renderer_cpu=True))
