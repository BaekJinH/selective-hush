"""Regenerate the bundled v4 model credits from its frozen source roster."""
import hashlib
import json
import argparse
from pathlib import Path

root=Path(__file__).resolve().parents[2]
model=root/'packages/engine/src/gunshot-mask-v4.json'
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--manifest',type=Path,default=Path('fixtures/selective-context-dev/sources.json'))
args=parser.parse_args()
roster=root/args.manifest
data=json.loads(roster.read_bytes())
selection=json.loads((root/'eval/selective-context/model-selection.json').read_bytes())
assert selection['sourceManifestSha256']==hashlib.sha256(roster.read_bytes()).hexdigest()
assert selection['finalModelSha256']==hashlib.sha256(model.read_bytes()).hexdigest()
rates={}
for row in data['sources']:
    rate=row['originalInfo']['sampleRate']
    rates[rate]=rates.get(rate,0)+1
lines=['Selective Hush full-band context gunshot mask v4',
       'Model JSON SHA-256: '+hashlib.sha256(model.read_bytes()).hexdigest(),
       'Development source roster SHA-256: '+hashlib.sha256(roster.read_bytes()).hexdigest(), '',
       'Locally trained from credited development recordings and procedural',
       'gunfire overlaps, blast tails, metallic fragments, music and percussion.',
       'Independent explosions, speech and music are background preservation examples.',
       'Source sample rates: '+', '.join(f'{count} recordings at {rate} Hz' for rate,count in sorted(rates.items()))+'.',
       'Original recordings are not included in this archive.',
       'Per-recording source licenses and attribution follow. Training and author-reserved',
       'development validation are listed separately; no release holdout was used.', '']
for split in ('train','validation'):
    lines.extend([split,''])
    for row in sorted((r for r in data['sources'] if r['partition']==split),key=lambda r:(r['author'],r['source'])):
        lines.extend([row['title']+' — '+row['author'],row['source']+'  |  '+row['license'],''])
(root/'packages/engine/assets/GUNSHOT-MASK-NOTICE.txt').write_bytes(('\n'.join(lines).rstrip()+'\n').encode('utf8'))
print(lines[1])
