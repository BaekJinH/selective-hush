import { createHash } from 'node:crypto';
import { copyFile, mkdir, readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { unzipSync } from 'fflate';

const here = dirname(fileURLToPath(import.meta.url));
const source = join(here, 'assets');
const modelHash = '4d8b4a53282dc83ef04e3e7dbc4fbc98082e34e44ed798e16c3a0cdd4c584faf';

export async function verifyModel() {
  const bytes = await readFile(join(source, 'yamnet.tflite'));
  const digest = createHash('sha256').update(bytes).digest('hex');
  if (digest !== modelHash) throw new Error('YAMNet v1 SHA-256 mismatch: ' + digest);
  const names = unzipSync(bytes)['yamnet_label_list.txt'];
  const labels = new TextDecoder().decode(names).trimEnd().split(/\r?\n/);
  if (labels.length !== 521) throw new Error('Unexpected YAMNet label count');
  const mapping = JSON.parse(await readFile(join(here, 'src/mapping.json'), 'utf8'));
  const families = JSON.parse(await readFile(join(here, 'src/families.json'), 'utf8'));
  for (const namedIndices of [...Object.values(mapping), ...Object.values(families)]) {
    for (const [name, index] of Object.entries(namedIndices)) {
      if (labels[index] !== name) throw new Error('YAMNet label mismatch: ' + name);
    }
  }
}

/** Copy from the pinned package and vendored model. Fully offline. */
export async function stageAssets(distDir) {
  await verifyModel();
  const sdk = dirname(createRequire(import.meta.url).resolve('@mediapipe/tasks-audio'));
  const target = join(distDir, 'assets/models');
  await mkdir(join(target, 'wasm'), { recursive: true });
  for (const file of ['yamnet.tflite', 'LICENSE-Apache-2.0.txt', 'NOTICE.txt']) {
    await copyFile(join(source, file), join(target, file));
  }
  for (const suffix of ['internal', 'nosimd_internal']) {
    for (const format of ['js', 'wasm']) {
      const file = 'audio_wasm_' + suffix + '.' + format;
      await copyFile(join(sdk, 'wasm', file), join(target, 'wasm', file));
    }
  }
}
