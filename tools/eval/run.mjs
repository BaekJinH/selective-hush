import { execFileSync } from 'node:child_process';
import { appendFile, readFile, rename, writeFile } from 'node:fs/promises';
import os from 'node:os';
import {
  average, frozenTextHash, loadCore, measureRow, median, modelPath, nativeBackend, prepare,
  protocol, readLabels, sha256, summarize
} from './release-replay.mjs';

const receiptFile='eval/release-test.receipt.json';
const resultsFile='eval/release-test.json';
const git = args => execFileSync('git',args,{encoding:'utf8'}).trim();
async function atomicallyWrite(file,value) {
  const temp=file+'.tmp';
  await writeFile(temp,JSON.stringify(value,null,2)+'\n');
  await rename(temp,file);
}
async function main() {
  const args=process.argv.slice(2).filter(x=>x!=='--');
  if (args.length!==2 || args[0]!=='--frozen' || !/^[0-9a-f]{7,40}$/i.test(args[1])) {
    throw Error('A pre-test freeze commit is required: pnpm eval --frozen <commit>. For dev use node tools/eval/calibrate.mjs.');
  }
  const freeze=git(['rev-parse','--verify',args[1]+'^{commit}']);
  if (git(['rev-parse','HEAD'])!==freeze) throw Error('Check out the frozen revision before test evaluation');
  const required=['packages/engine','packages/detector-yamnet','apps/extension','tools/eval','fixtures','eval/calibration.freeze.json'];
  if (git(['status','--porcelain','--',...required])) throw Error('Frozen source, config, fixtures or evaluator differ from HEAD');
  if (git(['diff','--name-only',protocol.baselineCommit,freeze,'--','fixtures/labels.csv','fixtures/audio'])) throw Error('Original test fixtures differ from baseline');
  const frozen=JSON.parse(await readFile('eval/calibration.freeze.json','utf8'));
  if (frozen.protocol!==protocol.protocol || frozen.modelSha256!==sha256(await readFile(modelPath))) throw Error('Freeze/model identity mismatch');
  for (const [p,h] of Object.entries(frozen.frozenFiles)) {
    if (h!==frozenTextHash(await readFile(p))) throw Error('Frozen content mismatch: '+p);
  }
  const core=await loadCore(), config=JSON.parse(await readFile('packages/engine/src/calibration.json','utf8'));
  if (core.HOP_SAMPLES!==1600 || core.WINDOW_SAMPLES!==15600) throw Error('Cadence differs from freeze');
  const labels=await readLabels('fixtures',core.CLASS_IDS);
  if (labels.hash!==protocol.testLabelSha256 || labels.rows.length!==100) throw Error('Original test manifest identity mismatch');
  const receipt={protocol:protocol.protocol,freeze,status:'started',startedAt:new Date().toISOString(),labelsSha256:labels.hash,
    devLabelsSha256:frozen.devLabelsSha256,modelSha256:frozen.modelSha256,classificationPasses:1};
  // Exclusive creation precedes reading any test WAV. An interrupted run keeps
  // its receipt and processed rows. A second invocation fails instead of retuning.
  await writeFile(receiptFile,JSON.stringify(receipt,null,2)+'\n',{flag:'wx'});
  const backend=nativeBackend(), files=[], inferenceMs=[];
  const journal='work/release-test-v2.rows.jsonl';
  try {
    const {mkdir}=await import('node:fs/promises');
    await mkdir('work',{recursive:true});
    await writeFile(journal,'',{flag:'wx'});
    for (const label of labels.rows) {
      const prepared=await prepare('fixtures',label,core,backend);
      inferenceMs.push(...prepared.detections.map(d=>d.ms));
      const result=measureRow(core,prepared,config);
      files.push(result);
      await appendFile(journal,JSON.stringify(result)+'\n');
    }
    backend.close();
  } catch(error) {
    backend.abort();
    Object.assign(receipt,{status:'interrupted',completedFiles:files.length,error:String(error)});
    await atomicallyWrite(receiptFile,receipt);
    throw error;
  }
  const metrics=summarize(core,files);
  const output={split:'test',receipt:receiptFile,freeze,config,measuredAt:new Date().toISOString(),metrics,
    machine:{cpu:os.cpus()[0].model,logicalCpus:os.availableParallelism(),node:process.version},
    inference:{windows:inferenceMs.length,medianMs:median(inferenceMs),meanMs:average(inferenceMs)},files};
  await atomicallyWrite(resultsFile,output);
  Object.assign(receipt,{status:'complete',completedAt:output.measuredAt,completedFiles:files.length,
    modelWindows:inferenceMs.length,outputSha256:sha256(await readFile(resultsFile))});
  await atomicallyWrite(receiptFile,receipt);
  console.log(JSON.stringify({freeze,metrics,config,inference:output.inference},null,2));
}
await main();
