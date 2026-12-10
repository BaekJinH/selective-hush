// Verify the bundle-time configuration and report overruns on isolated dev only.
import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { build } from 'esbuild';
import { cachedPositiveRows } from './r5-positive-cache.mjs';
import { applyCandidateC, candidateCPlugin } from './r5-candidate-c.mjs';
import { configured, loadCore, replay, leakGroup, overrunGroup, sha256 } from './release-replay.mjs';
import { loadEngineAt } from './freeze-utils.mjs';
import { rules, versionRow } from './r5-truth.mjs';

const core = await loadCore();
const bundle = await build({entryPoints:['packages/engine/src/index.ts'],plugins:[candidateCPlugin()],
  platform:'node',target:'node20',format:'esm',bundle:true,write:false});
const preview = await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
assert.deepEqual(preview.defaultConfig(),applyCandidateC(core.defaultConfig()),'Bundle calibration differs from scored preview');
assert.equal(core.defaultConfig().transientGuard.spectralImpulse,undefined);

const rows = [], baseline = [];
const r4 = await loadEngineAt(rules.reference);
for (const source of await cachedPositiveRows()) {
  const row = versionRow(preview,source);
  rows.push({id:row.id,...replay(preview,row,configured(preview,[row.id],true))});
  const reference = versionRow(r4,source);
  baseline.push({id:reference.id,...replay(r4,reference,configured(r4,[reference.id],true))});
}
const sustained = rows.filter(r => !preview.TRANSIENT_IDS.includes(r.id));
const dir = 'eval/evidence/v5-preview-c/';
const archive = await readFile('dist/r5-preview-c/selective-hush.zip');
const result = {archiveSha256:sha256(archive),previewDefaultEqualsScoredConfig:true,split:'r5-dev isolated positives',
  config:preview.defaultConfig(),total:rows.length, A5:leakGroup(sustained),overrun:overrunGroup(rows),
  pairedR4:{commit:rules.reference, overrun:overrunGroup(baseline)},
  byClass:Object.fromEntries(preview.CLASS_IDS.map(id => [id,overrunGroup(rows.filter(r=>r.id===id))]))};
await writeFile(dir+'config-and-overrun.json',JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify({A5:result.A5,overrun:result.overrun,pairedR4:result.pairedR4}));
