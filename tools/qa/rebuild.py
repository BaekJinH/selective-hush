"""Rebuild an identified Git revision from the offline dependency store and compare ZIP bytes."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[2]
INPUTS=['apps/extension','packages','tools/build.mjs','tsconfig.json','package.json','pnpm-lock.yaml','pnpm-workspace.yaml']


def verify(revision,preview=None,delivery=None):
    commit=subprocess.check_output(['git','rev-parse','--verify',revision+'^{commit}'],cwd=ROOT,text=True).strip()
    local=ROOT/'work'
    local.mkdir(exist_ok=True)
    target=Path(tempfile.mkdtemp(prefix='source-build-',dir=local))
    inputs=INPUTS+(['tools/eval/r5-candidate.mjs'] if preview in ('r5-preview','r5-preview-c','fast-preview') else [])
    if preview in ('r5-preview-c','fast-preview'):
        inputs.append('tools/eval/r5-candidate-c.mjs')
    tree=subprocess.check_output(['git','archive','--format=zip',commit,'--',*inputs],cwd=ROOT)
    with ZipFile(io.BytesIO(tree)) as z:
        for name in z.namelist():
            if 'test' not in Path(name).parts:
                z.extract(name,target)
    executable=shutil.which('pnpm.cmd' if os.name=='nt' else 'pnpm')
    if not executable:
        raise RuntimeError('pnpm is required')
    env={**os.environ,'CI':'true'}
    subprocess.run([executable,'install','--offline','--frozen-lockfile','--store-dir',str(ROOT/'.pnpm-store')],
                   cwd=target,env=env,check=True)
    subprocess.run([executable,'typecheck'],cwd=target,env=env,check=True)
    subprocess.run(['node','tools/build.mjs',*(['--'+preview] if preview else [])],cwd=target,env=env,check=True)
    archive=Path('dist')/(preview or '')/'selective-hush.zip'
    digest=lambda path:hashlib.sha256(path.read_bytes()).hexdigest()
    release_file=delivery.resolve() if delivery else ROOT/archive
    rebuilt,delivered=digest(target/archive),digest(release_file)
    if rebuilt!=delivered: raise RuntimeError(f'Rebuild {rebuilt} differs from delivered {delivered}')
    out=ROOT/'eval/evidence'/(preview.replace('r5','v5') if preview else 'v4')/'source-build.json'
    if preview=='fast-preview':
        out=ROOT/'eval'/preview/'source-build.json'
    if preview=='component-preview':
        with ZipFile(target/archive) as z:
            version=json.loads(z.read('manifest.json'))['version']
        evidence={'0.8.0.1':'component-preview','0.8.1.0':'components-r2','0.8.2.0':'components-r3',
                  '0.8.2.1':'components-rt','0.8.2.3':'components-rt/worker',
                  '0.8.2.4':'components-rt/hybrid'}[version]
        out=ROOT/'eval'/evidence/'source-build.json'
    if preview=='selective-gunshot':
        with ZipFile(target/archive) as z:
            version=json.loads(z.read('manifest.json'))['version']
        evidence={'0.6.0.1':'selective','0.6.0.2':'selective-layered','0.6.0.3':'selective-context'}[version]
        out=ROOT/'eval'/evidence/'source-build.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(dict(sourceCommit=commit,byteIdentical=True,rebuilt=rebuilt,delivered=delivered,
        bytes=(target/archive).stat().st_size,deliveryFile=release_file.name,install='pnpm install --offline --frozen-lockfile',
        method='Git archive of production and build inputs; no fixture directory exported.'),indent=2)+'\n',encoding='utf8')
    print(f'{commit}: {delivered}')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--commit',required=True)
    parser.add_argument('--delivered',type=Path,help='Compare the installed versioned artifact to the clean rebuild.')
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument('--r5-preview',dest='preview',action='store_const',const='r5-preview')
    flags.add_argument('--r5-preview-c',dest='preview',action='store_const',const='r5-preview-c')
    flags.add_argument('--selective-gunshot',dest='preview',action='store_const',const='selective-gunshot')
    flags.add_argument('--fast-preview',dest='preview',action='store_const',const='fast-preview')
    flags.add_argument('--component-preview',dest='preview',action='store_const',const='component-preview')
    args=parser.parse_args()
    verify(args.commit,args.preview,args.delivered)
