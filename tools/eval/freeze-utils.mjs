import { execFileSync } from 'node:child_process';
import path from 'node:path';
import assert from 'node:assert/strict';
import { lstat, readFile, readdir } from 'node:fs/promises';
import { sha256 } from './release-replay.mjs';
import { build } from 'esbuild';

export const git = args => execFileSync('git', args, { encoding: 'utf8', maxBuffer: 10 * 1024 * 1024 }).trim();
export async function loadEngineAt(revision) {
  const base = 'packages/engine/src/';
  const files = new Set(git(['ls-tree', '-r', '--name-only', revision, '--', base]).split('\n'));
  const bundle = await build({
    entryPoints: [base + 'index.ts'], platform: 'node', target: 'node20',
    format: 'esm', bundle: true, write: false,
    plugins: [{
      name: 'pinned-engine',
      setup(builder) {
        builder.onResolve({ filter: /.*/ }, args => {
          const relative = args.kind === 'entry-point' ? path.posix.normalize(args.path)
            : path.posix.join(path.posix.dirname(args.importer), args.path);
          const file = [relative, relative + '.ts'].find(f => files.has(f));
          if (!file) throw Error('Unexpected dependency in frozen engine: ' + relative);
          return { path: file, namespace: 'pinned-engine' };
        });
        builder.onLoad({ filter: /.*/, namespace: 'pinned-engine' }, args => ({
          contents: git(['show', revision + ':' + args.path]), loader: args.path.endsWith('.ts') ? 'ts' : 'json'
        }));
      }
    }]
  });
  return import('data:text/javascript;base64,' + Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
}

export const med = core => Object.fromEntries(core.CLASS_IDS.map(id => [id, core.defaultConfig().rules[id].threshold]));

/** Bind dev scores to the actual engine bytes, including as-yet-untracked source files. */
export async function engineSourceHash() {
  const root = 'packages/engine/src';
  const names = (await readdir(root, {recursive:true})).sort();
  const entries = [];
  for (const name of names) {
    const file = path.join(root, name);
    if ((await lstat(file)).isDirectory()) continue;
    const content = (await readFile(file, 'utf8')).replaceAll('\r\n', '\n');
    entries.push([name.split(path.sep).join('/'), sha256(Buffer.from(content))]);
  }
  return sha256(Buffer.from(JSON.stringify(entries)));
}

export function sourceKey(url) {
  // Canonicalize MediaWiki file-title encodings, fragment/query and host case.
  const u = new URL(url);
  const fsdId = u.hostname.replace(/^www\./, '') === 'freesound.org' &&
    (u.pathname.match(/\/(?:s|sounds)\/(\d+)\/?$/)?.[1]);
  if (fsdId) return 'freesound:' + fsdId;
  return u.hostname.toLowerCase() + decodeURIComponent(u.pathname).replaceAll(' ', '_').replace(/\/$/, '');
}

/** Called after acquiring the exclusive receipt, before the first model invocation on holdout PCM. */
export async function checkSplitAudio(split, labels, byFile) {
  for (const {file} of labels) {
    const filename = path.join(split, file);
    assert.ok((await lstat(filename)).isFile(), 'Require a regular file: ' + file);
    const bytes = await readFile(filename);
    assert.equal(sha256(bytes), byFile.get(file).sha256, 'Holdout byte digest mismatch: ' + file);
  }
}
