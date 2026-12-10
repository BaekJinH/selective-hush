// Single scoring render of the nominated production DSP with six fixed development cases.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, writeFile} from 'node:fs/promises';
import {build} from 'esbuild';

const work = 'work/selective-music-probe';
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const [expected] = process.argv.slice(2);
assert.equal(process.argv.length, 3, 'Provide the completed candidate model SHA-256');
const bundle = await build({entryPoints:['packages/engine/src/selective-gunshot.ts'],
  bundle:true, platform:'node', format:'esm', write:false, metafile:true});
const models = Object.keys(bundle.metafile.inputs).filter(p=>/\/gunshot-mask-v\d+\.json$/.test(p));
assert.equal(models.length,1,'Expected one embedded model');
assert.equal(sha(await readFile(models[0])), expected);
const module = bundle.outputFiles[0].contents;
const {SelectiveGunshot} = await import('data:text/javascript;base64,'+Buffer.from(module).toString('base64'));
const manifest = await readFile(work+'/cases.json');
const rows = JSON.parse(manifest);
assert.equal(rows.length, 6);
const trace = {modelSha256:expected, dspBundleSha256:sha(module), casesSha256:sha(manifest), latencySamples:null};
const cases = [];
for (const row of rows) {
  const bytes = await readFile(work+'/'+row.case+'.f32');
  assert.equal(sha(bytes), row.sha256);
  const x = new Float32Array(Uint8Array.from(bytes).buffer);
  assert.equal(x.length, 8*16000);
  cases.push([row.case,x]);
}
await writeFile(work+'/run-start.json', JSON.stringify(trace)+'\n', {flag:'wx'});
for (const [id, input] of cases) {
  for (const [mode,gain] of Object.entries({mute:0,reduce:.15,original:1,boost:2})) {
    const dsp = new SelectiveGunshot(16000);
    dsp.setTargetGain(gain);
    dsp.setArmed(true);
    const delay = dsp.latencySamples;
    trace.latencySamples = delay;
    const out = new Float32Array(input.length+delay);
    const block = new Float32Array(128), left = new Float32Array(128), right = new Float32Array(128);
    for (let t=0; t<out.length; t+=block.length) {
      block.fill(0);
      block.set(input.subarray(t,t+block.length));
      dsp.process(block,block,left,right);
      out.set(left.subarray(0,Math.min(block.length,out.length-t)),t);
    }
    const aligned = out.subarray(delay);
    assert.ok(aligned.every(Number.isFinite));
    if (mode==='original') assert.ok(aligned.every((s,i)=>s===input[i]));
    await writeFile(work+'/'+id+'-'+mode+'.f32', Buffer.from(aligned.buffer,aligned.byteOffset,aligned.byteLength));
  }
}
await writeFile(work+'/render.json',JSON.stringify(trace,null,2)+'\n',{flag:'wx'});
console.log('Rendered the selected model and six registered music cases.');
