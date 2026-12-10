"""Independent frozen Chrome test for opt-in identical-reference cancellation."""
import argparse
import asyncio
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile

import component_chrome
from component_score import power_ratio, write_audio
from components_r2_chrome import INPUT_SHA
from components_r2_inputs import MANIFEST, OUT, ROOT, WORK
from layered_p90 import shifted_reference
from layered_stems import RATE, digest, json_write

REGISTRY={
    'burst':('isolated-burst','gunshot','160773'),
    'artillery':('isolated-cannon','explosion','171475'),
}


def prepare(*, registry=REGISTRY,manifest_path=MANIFEST,input_sha=INPUT_SHA,work=WORK,out=OUT):
    assert digest(manifest_path)==input_sha
    master=json.loads(manifest_path.read_bytes())
    cases={c['name']:c for c in master['cases']}
    for name,(alone,kind,ident) in registry.items():
        event=next(e for e in cases[alone]['events'] if e['class']==kind)
        i,j=(round(event[k]*RATE) for k in ('start','end'))
        with np.load(work/(alone+'.npz')) as f:
            template=f[kind][i:j]
        ref=work/('reference-'+name+'.wav')
        write_audio(ref,template)
        subject=[dict(cases[key],modes=['unselected']) for key in (name,alone,'clean-bed')]
        json_write(out/('reference-'+name+'-inputs.json'),dict(inputManifestSha256=input_sha,
            isolatedId=ident,knownClass=kind,referenceFrames=len(template),referenceSha256=digest(ref),
            cases=subject,meaning='unselected disables all built-in classes; one exact reference is registered, enabled and set to 0%.'))


async def capture(args, *, registry=REGISTRY,manifest_path=MANIFEST,input_sha=INPUT_SHA,work=WORK,out=OUT):
    for name in registry:
        manifest=out/('reference-'+name+'-inputs.json')
        registered=json.loads(manifest.read_bytes())
        assert registered['inputManifestSha256']==digest(manifest_path)==input_sha
        ref=work/('reference-'+name+'.wav')
        assert digest(ref)==registered['referenceSha256']
        async def setup(ctx,sw,target):
            editor=await ctx.new_page()
            url=await sw.evaluate("chrome.runtime.getURL('reference-editor.html#ko')")
            await editor.goto(url)
            await editor.locator('#ref-file').set_input_files(str(ref))
            await editor.locator('#ref-name').fill('검증용 '+name)
            await editor.locator('#ref-exact').check()
            await editor.locator('#ref-submit').click()
            await editor.wait_for_function("""async()=>((await chrome.storage.local.get('componentReferences')).componentReferences?.length===1) ||
                (!document.querySelector('#ref-submit').disabled && !!document.querySelector('#status').textContent)""")
            count=await editor.evaluate("async()=>(await chrome.storage.local.get('componentReferences')).componentReferences?.length ?? 0")
            if count==0:
                reason=await editor.locator('#status').inner_text()
                await editor.close()
                await target.bring_to_front()
                return dict(supported=False,reason=reason)
            stored=await sw.evaluate("""async()=>{const a=(await chrome.storage.local.get('componentReferences')).componentReferences;
                  const r=a[0];await chrome.storage.local.set({componentReferences:[{...r,level:0}]});
                  const pcm=Uint8Array.from(atob(r.exact.pcm16),ch=>ch.charCodeAt(0));
                  const hash=new Uint8Array(await crypto.subtle.digest('SHA-256',pcm));
                  const check=(await chrome.storage.local.get('componentReferences')).componentReferences[0];
                  return {name:r.name,enabled:r.enabled,exactSamples:r.exact?.samples,originalLevel:r.level,selectedLevel:check.level,
                    storedPcm16Sha256:Array.from(hash,b=>b.toString(16).padStart(2,'0')).join('')};
                }""")
            assert stored['enabled'] and stored['exactSamples']>=256 and stored['selectedLevel']==0
            await editor.close()
            await target.bring_to_front()
            await asyncio.sleep(.6)
            return stored
        await component_chrome.run(args,manifest=manifest,manifest_sha=digest(manifest),
            working_dir=work,evidence_dir=out,archive_label='reference-'+name,modes={'unselected'},
            setup_profile=setup)


def score(*, registry=REGISTRY,work=WORK,evidence_dir=OUT,export_isolated_cannon=False):
    out=[]
    for name,(alone,kind,ident) in registry.items():
        receipt=json.loads((evidence_dir/f'reference-{name}-captures.json').read_bytes())
        manifest=evidence_dir/f'reference-{name}-inputs.json'
        assert receipt['inputManifestSha256']==digest(manifest)
        rows={x['name']:x for x in json.loads(manifest.read_bytes())['cases']}
        if receipt.get('profileSetup',{}).get('supported') is False:
            out.append(dict(reference=name,sourceId=ident,accepted=False,unsupported=True,
                            reason=receipt['profileSetup']['reason']))
            continue
        for r in receipt['captures']:
            scene=r['scene']
            row=rows[scene]
            t=r['takes'][-1]
            path=work/'capture'/('reference-'+name)/t['file']
            assert digest(path)==t['sha256']
            reg=t['registration']
            entry=dict(reference=name,sourceId=ident,scene=scene,dryRegistration=reg['correlation'],accepted=False)
            out.append(entry)
            if reg['correlation']<.98:
                continue
            with np.load(path) as f:
                dry,wet=f['dry'].astype(float),f['wet'].astype(float)
            with np.load(work/(scene+'.npz')) as f:
                stems={k:shifted_reference(f[k],reg['centers'],reg['offsets']) for k in f}
            reconstruction=power_ratio(sum(stems.values())-dry,dry)
            entry.update(dryStemSumErrorDb=reconstruction,actualChangeVsInputDb=power_ratio(wet-dry,dry),
                         newSilenceSamples=int(np.sum((abs(wet)<1e-9)&(abs(dry)>.001))))
            if reconstruction>-18:
                continue
            entry['accepted']=True
            target=stems.get(kind)
            if target is None:
                entry.update(maxAbsDifference=float(np.max(abs(wet-dry))),wholeGainDb=power_ratio(wet,dry))
                continue
            armed=np.zeros(len(target),bool)
            events=[e for e in row['events'] if e['class']==kind]
            for e in events:
                armed[round(RATE*e['start']):round(RATE*e['end'])]=True
            # Calibration uses the real dry path with only the registered target
            # subtracted; target residual and any collateral changes contribute to error.
            clean=dry-target
            error=wet-clean
            entry['combinedResidualAndCollateralDb']=power_ratio(error[armed],target[armed])
            truth=sum(v for k,v in stems.items() if k!=kind)
            if not np.isscalar(truth):
                entry['wetVsKnownCleanStemsRelativeTargetDb']=power_ratio((wet-truth)[armed],target[armed])
                entry['wetVsKnownCleanStemsRelativeCleanDb']=power_ratio((wet-truth)[armed],truth[armed])
            entry['first20msResidualDb']=[]
            for e in events:
                i=round(e['start']*RATE);seg=slice(i,i+RATE//50)
                entry['first20msResidualDb'].append(power_ratio(error[seg],target[seg]))
            if scene==name or (export_isolated_cannon and scene=='isolated-cannon'):
                filename=f'reference-{scene}-comparison.wav'
                write_audio(evidence_dir/filename,np.concatenate([dry,np.zeros(int(.65*RATE)),wet]))
                entry['listening']=dict(file=filename,
                    sha256=digest(evidence_dir/filename),startsSec=[0,4.65],durationSec=8.65)
    json_write(evidence_dir/'reference-native.json',dict(method='Post-freeze actual Chrome. Exact editor import, all built-ins off, registered reference 0%. Wet minus (actual dry minus registered aligned target) counts both surviving target and collateral changes against the output. Independent untouched stem sum also reported. Ratios reference the dry target amplitude over target-active sections. One retry only for a failed dry clock. Zero error is clipped at floating measurement floor.',rows=out))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('operation',choices=('prepare','capture','score'))
    p.add_argument('--browser');p.add_argument('--archive',type=Path);p.add_argument('--sha256')
    p.add_argument('--resume',action='store_true')
    args=p.parse_args()
    if args.operation=='prepare':
        prepare()
    elif args.operation=='capture':
        args.legacy=False
        asyncio.run(capture(args))
    else:
        score()
