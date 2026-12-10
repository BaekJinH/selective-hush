"""Measure sub-sample input phase sensitivity on the generated four-reference development workload."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile

import numpy as np
from scipy.fft import rfft, irfft, rfftfreq

from layered_stems import ROOT, json_write


def shifted(x, phase):
    if phase == 0:
        return x.copy()
    pad=4096
    z=np.pad(x,((pad,pad),(0,0)))
    rotation=np.exp(-2j*np.pi*rfftfreq(len(z))*phase)
    return irfft(rfft(z,axis=0)*rotation[:,None],axis=0,n=len(z))[pad:-pad]


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--fixtures',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    files=a.fixtures.resolve()
    mix=np.fromfile(files/'mixture-4.f32','<f4').reshape(-1,2)
    bed=np.fromfile(files/'mixture-0.f32','<f4').reshape(-1,2)
    results=[]
    with tempfile.TemporaryDirectory(dir=ROOT/'work') as tmp:
        folder=Path(tmp)
        # Export the already-frozen synchronous engine; inputs and rendering stay local.
        revision='b8274b8bcc8cfbcce79dbd6da24a99e37aaa5552'
        tree=subprocess.check_output(['git','archive','--format=zip',revision,'packages/engine/src'],cwd=ROOT)
        with ZipFile(io.BytesIO(tree)) as package:
            package.extractall(folder)
        module=folder/'render.mjs'
        source="""
import {ComponentSeparator} from './packages/engine/src/component-separator';
import {readFileSync,writeFileSync} from 'node:fs';
const path=process.argv[2], refs=JSON.parse(readFileSync(process.argv[3],'utf8'));
for(const phase of ['0','0.125','0.25','0.375','0.5']) {
  const data=readFileSync(path+'/'+phase+'.f32'), stereo=new Float32Array(data.buffer,data.byteOffset,data.length/4);
  const n=stereo.length/2, l=new Float32Array(n+512), r=new Float32Array(n+512);
  for(let i=0;i<n;i++){l[i]=stereo[i*2];r[i]=stereo[i*2+1];}
  const engine=new ComponentSeparator(48000), a=new Float32Array(n+512), b=new Float32Array(n+512);
  engine.setLevels({});
  engine.setRepeatedSounds(refs.slice(0,4).map(z=>({sound:z.exact,amount:1})));
  engine.process(l,r,a,b);
  const out=new Float32Array(n*2);
  for(let i=0;i<n;i++){out[i*2]=a[i+512];out[i*2+1]=b[i+512];}
  writeFileSync(path+'/'+phase+'-out.f32',Buffer.from(out.buffer));
}
"""
        # Use esbuild's JS API so relative imports resolve against the actual project root.
        tool="import {build} from 'esbuild'; await build({stdin:{contents:process.argv[1],resolveDir:process.argv[3]},outfile:process.argv[2],platform:'node',format:'esm',bundle:true});"
        subprocess.run(['node','--input-type=module','-e',tool,source,str(module),tmp],cwd=ROOT,check=True)
        phases=[0,.125,.25,.375,.5]
        for phase in phases:
            shifted(mix,phase).astype('<f4').tofile(folder/(str(phase)+'.f32'))
        subprocess.run(['node',str(module),tmp,str(files/'reference-controls.json')],check=True)
        for phase in phases:
            original=np.fromfile(folder/(str(phase)+'.f32'),'<f4').reshape(-1,2).astype(float)
            wet=np.fromfile(folder/(str(phase)+'-out.f32'),'<f4').reshape(-1,2)
            background=shifted(bed,phase)
            target=original-background
            active=np.any(abs(target)>1e-5,axis=1)
            residual=wet-background
            def ratio(mask):
                return float(10*np.log10(np.sum(residual[mask]**2)/max(np.sum(target[mask]**2),1e-24)))
            early=np.zeros(len(wet),dtype=bool)
            for start in range(16384,len(wet)-12000,24000):
                early[start:start+960]=True
            results.append(dict(shiftSamples=phase,wholeActiveResidualDb=ratio(active),first20MsResidualDb=ratio(early),
                changeOnUnselectedSamplesPeak=float(np.max(np.abs((wet-original)[~active])))))
    json_write(a.output,dict(method='Generated development fixture only. Apply a common band-limited fractional delay to both stereo channels, keeping the registered waveforms fixed. Four exact mutes, ordinary controls at unity. Measure signed residual relative to the ideal background and repeat over each first 20 ms. This controlled change cannot identify all the differences between native capture sessions.',rows=results))
    print(json.dumps(results))


if __name__=='__main__':
    main()
