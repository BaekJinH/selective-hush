"""Re-run the historical seven scenes without replacing their original evidence."""
import argparse
import asyncio
import shutil
from pathlib import Path

import layered_score
from layered_chrome import run
from layered_stems import ROOT, WORK

EVIDENCE=ROOT/'eval/selective-context/regression'
INPUT=ROOT/'eval/selective-layered/chrome-inputs.json'

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['capture','score']);p.add_argument('--label',required=True)
    p.add_argument('--archive',type=Path);p.add_argument('--browser')
    args=p.parse_args()
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    if args.action=='capture':
        asyncio.run(run(args.browser,args.archive,args.label,manifest_path=INPUT,working_dir=WORK,
                        unity_mismatch_is_fatal=True))
    else:
        shutil.copyfile(INPUT,EVIDENCE/'chrome-inputs.json')
        layered_score.EVIDENCE=EVIDENCE
        layered_score.score(args.label)
