"""Run the second registered source-independent Chrome comparison after production freeze."""
import argparse
import asyncio
import concurrent.futures
import json
from pathlib import Path
import urllib.request

import component_chrome
import component_live
import components_r2_chrome as previous
import components_r2_exact as exact
import components_r2_gates as gates
from components_r2_inputs import REVISION, ROOT, build, historical_sources
from layered_stems import digest, json_write

OUT=ROOT/'eval/components-r3'
WORK=ROOT/'work/components-r3-qa'
MANIFEST=OUT/'inputs.json'
SOURCE='8fec8e8fcca6eb5195ad4b22803d05121f1a0b8b'
BASE_SHA='faa90548d5aff0c18fe668082e5cab2b8c871e7666c16dccf9fa27a6d7d66b1f'
INPUT_SHA='6510e9cce3aa065b2ff2eff158fa4b4ed370bc54ab4a5bbf1deec06551770909'
GUN='383796'
CANNON='125348'
REGISTRY={'burst':('isolated-burst','gunshot',GUN),'artillery':('isolated-cannon','explosion',CANNON)}
POOL={'383796':('eval','gunshot'),'259758':('eval','gunshot'),'340534':('dev','fragment'),
      '240273':('eval','fragment'),'277596':('dev','speech'),'411542':('dev','speech'),
      '54253':('dev','music'),'151178':('eval','music')}
SCENES=[('burst',GUN,'340534','277596','54253','gunshot'),
        ('artillery','259758','240273','411542','151178','explosion'),
        ('casings','259758','240273','277596','151178','fragment')]


def make(acquire):
    OUT.mkdir(exist_ok=True,parents=True); (WORK/'originals').mkdir(exist_ok=True,parents=True)
    historical_ids,historical_authors,historical_hashes=historical_sources(SOURCE,extra=['eval/components-r2/inputs.json'])
    meta={}
    for part,f in [('dev','dev/info.json'),('eval','eval_clips_info_FSD50K.json')]:
        meta[part]=json.loads((ROOT/'tools/eval/.cache'/f).read_bytes())
    rows={}
    for ident,(part,role) in POOL.items():
        m=meta[part][ident]
        rows[ident]=dict(title=m['title'],author=m['uploader'],role=role,license=m['license'],
            source=f'https://freesound.org/s/{ident}/',download=f'https://huggingface.co/datasets/Fhrozen/FSD50k/resolve/{REVISION}/clips/{part}/{ident}.wav')
    rows[CANNON]=dict(title='civl war canon fire.wav',author='adeluc4',role='explosion',
        license='https://creativecommons.org/publicdomain/zero/1.0/',source='https://freesound.org/people/adeluc4/sounds/125348/',
        download='https://cdn.freesound.org/previews/125/125348_2266204-hq.mp3',
        provenance='Public high-quality preview of a 2.502 s recording of a historic cannon fired at a US Civil War reenactment, specified by the Freesound author. No YouTube media.')
    assert set(rows).isdisjoint(historical_ids)
    assert {r['author'].casefold() for r in rows.values()}.isdisjoint(historical_authors)
    def materialize(item):
        ident,row=item
        path=WORK/'originals'/(ident+('.mp3' if ident==CANNON else '.wav'))
        if not path.exists():
            if not acquire:raise FileNotFoundError(path)
            request=urllib.request.Request(row['download'],headers={'User-Agent':'SelectiveHush-source-verification/1.0'})
            with urllib.request.urlopen(request,timeout=75) as response:body=response.read()
            assert len(body)>1000 and not body.startswith(b'<'),ident
            path.write_bytes(body)
        row.update(sha256=digest(path),original=path.relative_to(ROOT).as_posix())
        assert row['sha256'] not in historical_hashes
        assert '/by/' in row['license'] or '/zero/' in row['license']
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(materialize,rows.items()))
    assert len({r['sha256'] for r in rows.values()})==len(rows)
    build(rows,output=MANIFEST,work=WORK,baseline='0.8.1.0',boom=CANNON,scene_specs=SCENES)
    signature=digest(MANIFEST)
    if INPUT_SHA!='PENDING':
        assert signature==INPUT_SHA
    exact.prepare(registry=REGISTRY,manifest_path=MANIFEST,input_sha=signature,work=WORK,out=OUT)
    json_write(OUT/'source-veto.json',dict(baseline=SOURCE,sourceIds=list(rows),
        authorCount=len({r['author'].casefold() for r in rows.values()}),priorIdOverlap=0,priorAuthorOverlap=0,
        historicalDigestsScanned=len(historical_hashes),priorDigestOverlap=0,protectedAudioOpened=0,
        scope='Prior fixture text, original credits, 0.8 model ledger, 0.8.0 and 0.8.1 native sources. Source IDs, declared authors and digital digests only.'))
    print(signature)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=('prepare','capture','exact','audit','listen','score','live'))
    p.add_argument('--label',choices=('baseline','candidate'),default='candidate')
    p.add_argument('--acquire',action='store_true');p.add_argument('--resume',action='store_true')
    p.add_argument('--archive',type=Path);p.add_argument('--sha256');p.add_argument('--browser');p.add_argument('--commit')
    args=p.parse_args();args.legacy=False
    if args.operation=='prepare':make(args.acquire)
    else:
        assert digest(MANIFEST)==INPUT_SHA
        if args.label=='baseline' and args.operation=='capture':assert args.sha256==BASE_SHA
        if args.operation=='capture':
            asyncio.run(component_chrome.run(args,manifest=MANIFEST,manifest_sha=INPUT_SHA,working_dir=WORK,evidence_dir=OUT,
                archive_label=args.label,modes={'reduce','mute'} if args.label=='baseline' else None))
        elif args.operation=='exact':
            asyncio.run(exact.capture(args,registry=REGISTRY,manifest_path=MANIFEST,input_sha=INPUT_SHA,work=WORK,out=OUT))
        elif args.operation=='audit':
            previous.audit(args,baseline_source=SOURCE,work=WORK,out=OUT,manifest=MANIFEST)
        elif args.operation=='listen':
            previous.listen(work=WORK,out_dir=OUT,input_sha=INPUT_SHA,previous='0.8.1.0')
        elif args.operation=='score':
            gates.main(out=OUT,work=WORK,manifest=MANIFEST)
            exact.score(registry=REGISTRY,work=WORK,evidence_dir=OUT,export_isolated_cannon=True)
        elif args.operation=='live':
            local=next(r for r in json.loads(MANIFEST.read_bytes())['cases'] if r['name']=='burst')
            asyncio.run(component_live.run(args,local=WORK/'burst.wav',local_sha=local['inputSha256'],evidence_dir=OUT,measure_renderer_cpu=True))
