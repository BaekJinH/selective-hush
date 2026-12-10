import assert from 'node:assert/strict';
import { access, mkdir, open, readFile, writeFile } from 'node:fs/promises';
import { checkSplitAudio, engineSourceHash, git, sourceKey } from './freeze-utils.mjs';
import { loadCore, nativeBackend, sha256 } from './release-replay.mjs';
import { assertSeparate, evaluate, evaluationInputsHash, inventory, verifyDevelopmentRows } from './r5-measure.mjs';
import { rules } from './r5-truth.mjs';

const output = 'eval/r5', devResult = output+'/dev-results.json', receipt = output+'/holdout.receipt.json';
const result = output+'/holdout-results.json', journalFile = 'work/r5-holdout.rows.jsonl';
const completion=output+'/holdout-completion.json';
const encode = data => JSON.stringify(data,null,2)+'\n';
const read = async f => JSON.parse(await readFile(f,'utf8'));
const [mode, freeze, extra] = process.argv.slice(2);
const isDev = ['--dev','--dev-preview-c'].includes(mode);
assert.ok(!extra && ((isDev && !freeze) ||
  (['--preflight','--frozen'].includes(mode) && /^[0-9a-f]{40}$/.test(freeze))),
  'Use --dev, --dev-preview-c, --preflight <full commit>, or --frozen <full commit>');

// No inference in inventory checks. Read the desk-review verdict FIRST, even
// when somebody attempts to invoke the evaluator manually on a pending split.
for (const split of isDev ? ['dev'] : ['dev','holdout']) {
  const root = 'fixtures/r5-'+split;
  assert.equal((await read(root+'/scenes/review-method.json')).status, 'complete',
    'BLIND_REVIEW_REQUIRED: '+split+'; holdout unconsumed');
  assert.equal(git(['status','--porcelain','--untracked-files=all','--',root]), '',
    'Commit blind references, source attribution, audio and placement manifests before inference');
  git(['ls-files','--error-unmatch',root+'/scenes/labels.json',root+'/scenes/review-method.json',
    root+'/positives/labels.csv',root+'/mixed/labels.csv']);
}
await mkdir(output,{recursive:true});
const dev = await inventory('dev');
if (isDev) {
  const preview = mode === '--dev-preview-c';
  const measured = await evaluate('dev',dev,undefined,preview);
  await writeFile(preview ? output+'/dev-candidate-c.json' : devResult,encode(measured));
  console.log(JSON.stringify(measured.gates));
} else {
  assert.equal(git(['rev-parse','HEAD']),freeze);
  git(['merge-base','--is-ancestor',rules.reference,freeze]);
  assert.equal(git(['status','--porcelain','--untracked-files=all']), '', 'Require a clean freeze commit');
  const pinned = ['packages/detector-yamnet','packages/engine/src/resampler.ts','tools/eval/infer.py',
    'tools/eval/requirements.txt','tools/eval/release-protocol.json','tools/eval/release-replay.mjs',
    'fixtures/audio','fixtures/labels.csv','fixtures/dev','fixtures/r3-holdout','fixtures/r4-dev','fixtures/r4-holdout'];
  assert.equal(git(['diff','--name-only',rules.reference,freeze,'--',...pinned]), '', 'Locked input or earlier split changed');
  const protocolCommit='7bfb60c3a12d2fa25e14844475b79db8ac51cb12';
  git(['merge-base','--is-ancestor',protocolCommit,freeze]);
  assert.equal(git(['diff','--name-only',protocolCommit,freeze,'--','tools/eval/r5-protocol.json']), '',
    'Release criteria differ from pre-registration');
  git(['ls-files','--error-unmatch',devResult]);
  assert.equal(git(['log','--all','--reflog','-1','--format=%H','--',receipt,result,completion,journalFile]), '', 'Prior committed use of this holdout');
  for (const file of [receipt,result,completion,journalFile]) {
    try {await access(file);} catch(e) {if (e.code === 'ENOENT') continue; throw e;}
    throw Error('Holdout already reserved: '+file);
  }
  const measured = await read(devResult), held = await inventory('holdout');
  assert.equal(measured.configuration,'production');
  const core=await loadCore();
  assert.deepEqual(measured.config,core.defaultConfig());
  assert.equal(measured.manifestSha256,dev.manifestSha256);
  assert.equal(measured.engineSourceSha256,await engineSourceHash());
  assert.equal(measured.evaluationInputsSha256,await evaluationInputsHash(),'Re-measure dev with the frozen build and scorer');
  const modelSha256 = sha256(await readFile('packages/detector-yamnet/assets/yamnet.tflite'));
  assert.equal(measured.modelSha256,modelSha256);
  verifyDevelopmentRows(core,measured,dev);
  assert.ok(Object.values(measured.gates).every(Boolean),'Development gate failed; preserve untouched holdout');
  const sourceRows = p => p.rows.map(r=>r.source);
  assertSeparate(sourceRows(dev),sourceRows(held));
  const positiveCreators=p=>p.rows.filter(r=>r.group==='positives').map(r=>r.source.recordist);
  const devCreators=new Set(positiveCreators(dev));
  assert.ok(positiveCreators(held).every(id=>!devCreators.has(id)), 'Shared isolated positive recordist');
  const publishers=p=>new Set(p.rows.filter(r=>r.group==='scenes').map(r=>r.source.author));
  const devPublishers=publishers(dev);
  const sharedScenePublishers=[...publishers(held)].filter(p=>devPublishers.has(p)).sort();
  const credits = git(['show',rules.reference+':fixtures/SOURCES.md']);
  const previous = new Set([...credits.matchAll(/\]\((https?:\/\/[^\n]*?)\)\s*·/g)].map(m => sourceKey(m[1])));
  const previousHashes = new Set(credits.match(/\b[a-f0-9]{64}\b/g) || []);
  for (const partition of [dev,held]) assert.ok(partition.rows.every(({source:s}) =>
    !previous.has(sourceKey(s.source)) && !previousHashes.has(s.sha256)), 'Historical source or rendered hash reused');
  const historical=['fixtures/dev','fixtures/r3-holdout','fixtures/r4-dev','fixtures/r4-holdout']
    .flatMap(dir=>JSON.parse(git(['show',rules.reference+':'+dir+'/sources.json'])));
  for (const partition of [dev,held]) assertSeparate(historical,sourceRows(partition));
  assertSeparate([...(await read('fixtures/r5-supplement/all-sources.json')),
    ...(await read('fixtures/r5-supplement-mix/sources.json'))],sourceRows(held));
  const metadata = {freeze, modelSha256, engineSourceSha256:measured.engineSourceSha256,
    evaluationInputsSha256:measured.evaluationInputsSha256,devResultsSha256:sha256(await readFile(devResult)),
    sharedScenePublishers,devManifest:dev.manifestSha256, holdoutManifest:held.manifestSha256, expectedFiles:held.rows.length};
  const probe=nativeBackend();
  let deadline;
  try {
    const [sample]=await Promise.race([probe.classify([{frames:new Float32Array(15600),tStartMs:0,tEndMs:975}],core),
      new Promise((_,reject)=>{ deadline=setTimeout(()=>reject(Error('Native warm-up timed out')),30000); })]);
    assert.ok(core.CLASS_IDS.every(id=>Number.isFinite(sample.scores[id])));
  } finally { clearTimeout(deadline); probe.abort(); }
  if (mode === '--preflight') console.log(JSON.stringify({holdoutWaveformsOpened:0,...metadata}));
  else {
    // The original marker stays immutable even when inference or the machine stops.
    await mkdir('work',{recursive:true});
    await writeFile(receipt,encode({...metadata,startedAt:new Date().toISOString()}),{flag:'wx',flush:true});
    const journal = await open(journalFile,'wx');
    try {
      for (const dir of new Set(held.rows.map(e=>e.dir))) {
        const members=held.rows.filter(e=>e.dir===dir);
        await checkSplitAudio(dir,members.map(e=>e.label),new Map(members.map(e=>[e.label.file,e.source])));
      }
      const holdout = await evaluate('holdout',held,async row => {
        await journal.writeFile(JSON.stringify(row)+'\n');
        await journal.sync();
      });
      const evidence = encode({...holdout,freeze,heldoutPasses:1});
      await writeFile(result,evidence,{flag:'wx',flush:true});
      await writeFile(completion,encode({freeze,completedFiles:holdout.files.length,
        windows:holdout.files.reduce((n,r)=>n+r.windows,0),resultsSha256:sha256(Buffer.from(evidence))}),{flag:'wx',flush:true});
      console.log(JSON.stringify(holdout.gates));
    } finally {await journal.close();}
  }
}
