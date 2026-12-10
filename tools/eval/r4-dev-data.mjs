import { execFileSync } from 'node:child_process';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { build } from 'esbuild';
import { nativeBackend, prepare, readLabels, sha256 } from './release-replay.mjs';

export const DEV_ROOT = 'fixtures/r4-dev';
export const MIX_ROOT = 'work/r4-dev-beds';
export const R3 = 'c3b288156f81e3fca91d8dbd734eced6dc8fc0d8';

export async function pinnedCore() {
  const result = await build({
    stdin: {contents: "export * from './packages/engine/src/index.ts'; export * from './packages/detector-yamnet/src/index.ts';", resolveDir: process.cwd()},
    platform: 'node', target: 'node20', format: 'esm', bundle: true, write: false,
    plugins: [{
      name: 'pinned-r3', setup(builder) {
        builder.onLoad({filter: /packages[/\\](engine|detector-yamnet)[/\\]src[/\\].*\.(ts|json)$/}, ({path: file}) => {
          const rel = path.relative(process.cwd(), file).split(path.sep).join('/');
          return {contents: execFileSync('git', ['show', R3 + ':' + rel]), loader: file.endsWith('.ts') ? 'ts' : 'json'};
        });
      }
    }]
  });
  return import('data:text/javascript;base64,' + Buffer.from(result.outputFiles[0].contents).toString('base64'));
}

// Cache only classifier batches for the new development corpus. The acoustic features
// are always recomputed by the supplied engine, and replay uses the original measured arrival times.
export async function developmentRows(core) {
  const labels = await readLabels(DEV_ROOT,core.CLASS_IDS);
  return {rows:await prepareDevelopment(core,labels.rows),labelsHash:labels.hash};
}

// Only the deterministic mixes built from the r4 development partition may use this path.
export async function developmentStressRows(core) {
  const labels = await readLabels(MIX_ROOT,core.CLASS_IDS);
  return prepareDevelopment(core,labels.rows,MIX_ROOT);
}

// The closed positive manifest may be precomputed during negative rendering.
// No metrics are published until the complete development manifest exists.
export async function warmPositiveWindows() {
  const core=await pinnedCore();
  const records=JSON.parse(await readFile(path.join(DEV_ROOT,'positive-sources.json'),'utf8'));
  const labels=records.map(r=>({file:r.file,id:r.label,onsetMs:r.onsetMs,offsetMs:r.offsetMs,sha256:r.sha256}));
  return prepareDevelopment(core,labels);
}

async function prepareDevelopment(core,labels,root=DEV_ROOT) {
  const modelHash = sha256(await readFile('packages/detector-yamnet/assets/yamnet.tflite'));
  const cache = path.join('work',root===MIX_ROOT ? 'r4-dev-stress-windows' : 'r4-dev-windows', R3 + '-' + modelHash.slice(0,16));
  await mkdir(cache,{recursive:true});
  const backend = nativeBackend(), rows = [];
  try {
    for (const label of labels) {
      const key = sha256(await readFile(path.join(root,label.file)));
      if (label.sha256 && key!==label.sha256) throw Error('Dev audio differs from manifest: '+label.file);
      const file = path.join(cache,key + '.json');
      let saved;
      try { saved = JSON.parse(await readFile(file,'utf8')); }
      catch (err) { if (err.code !== 'ENOENT') throw err; }
      const computed = [];
      let index = 0;
      const memo = {
        async classify(windows, core) {
          if (!saved) {
            const batch = await backend.classify(windows,core);
            computed.push(...batch);
            return batch;
          }
          const batch = saved.slice(index,index + windows.length);
          if (batch.length !== windows.length || batch.some((d,i) =>
            d.tStartMs !== windows[i].tStartMs || d.tEndMs !== windows[i].tEndMs)) throw Error('Dev cache window mismatch');
          index += windows.length;
          return batch;
        }
      };
      const row = await prepare(root,label,core,memo);
      if (saved && index !== saved.length) throw Error('Dev cache has extra windows');
      if (!saved) await writeFile(file,JSON.stringify(computed));
      rows.push(row);
    }
  } finally { backend.close(); }
  return rows;
}
