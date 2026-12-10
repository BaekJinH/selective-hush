import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { build } from 'esbuild';
import { unzipSync } from 'fflate';
import { loadCore, nativeBackend, modelPath, sha256 } from '../eval/release-replay.mjs';

const core = await loadCore();
const bundle = await build({
  stdin:{contents:"export * from './packages/engine/src/resampler'; export * from './packages/engine/src/fast-peak';",resolveDir:process.cwd()},
  bundle:true, write:false, platform:'node', format:'esm',
});
const {Resampler, FastPeakReducer} = await import('data:text/javascript;base64,'+Buffer.from(bundle.outputFiles[0].contents).toString('base64'));
const evidence = 'eval/fast-preview';
const manifest = JSON.parse(await readFile(evidence+'/inputs.json','utf8'));
const chrome = JSON.parse(await readFile(evidence+'/chrome/results.json','utf8'));
const names = JSON.parse(await readFile('apps/extension/src/extra-sounds/labels.json','utf8'));
const selected = [['quiet-gunshot',['gunshot','explosion']],['quiet-cannon',['explosion','gunshot']],['quiet-dog_bark',['dog_bark','glass_break']]];
const rate = 48000;
const ceilings = [.0625,.125,.25,.5,10**(-3/20)];
const thresholds = Object.fromEntries(Object.entries(chrome.initialSettings.rules).map(([k,r]) => [k,r.threshold]));
const report = {
  sourceCommit:'0d1df257c791ad99b99abd49cb926cb29dcff9a5', archiveSha256:chrome.archiveSha256,
  inputManifestSha256:sha256(await readFile(evidence+'/inputs.json')), modelSha256:sha256(await readFile(modelPath)),
  classifier:'Single-thread native LiteRT 2.3.0 through tools/eval/infer.py; the original production resampler receives aligned dry Chrome PCM. 15,600 samples at 16 kHz; 1,600 sample hop. These scores were not recorded from the Chrome worker.',
  clock:'Aligned source/Chrome tap clip time. At phase 0 the first complete window ends at 975 ms and each following window ends 100 ms later. Phase checks additionally start the grid 25, 50 or 75 ms later. The Chrome recorder did not store the absolute worker packet or hop start. Window end excludes inference, UI, and audio transport time.',
  peakOnly:'Stereo duplicate of the same captured mono dry signal, production reducer in limit mode only. Output aligned by 96 samples with the dry input, 48 kHz. Ceiling levels are the five frozen UI presets. Whole-mix energy ratios are restricted to the registered event interval.',
  streamRate:rate, med:thresholds, windowColumns:['endMs','topLabelIndex','topFamily',...core.CLASS_IDS], scenes:[],
};

function readNpy(data) {
  assert.equal(data[6],1,'Unexpected NumPy array format version');
  const start=10+new DataView(data.buffer,data.byteOffset,data.byteLength).getUint16(8,true);
  const header=Buffer.from(data.subarray(10,start)).toString('ascii');
  assert.ok(header.includes("'<f4'") && header.includes("'fortran_order': False"));
  return new Float32Array(data.slice(start).buffer);
}

function peakOnly(dry, start, end) {
  return ceilings.map(ceiling => {
    const limiter=new FastPeakReducer(rate);
    limiter.setCeiling(ceiling);
    const padded=new Float32Array(dry.length+limiter.latencySamples);
    padded.set(dry);
    const wet=new Float32Array(padded.length);
    limiter.process(padded,padded,wet,new Float32Array(wet.length));
    let dryEnergy=0,wetEnergy=0,peak=0,over=0;
    for(let i=start;i<end;i++){
      const output=wet[i+limiter.latencySamples];
      dryEnergy+=dry[i]**2; wetEnergy+=output**2;
      peak=Math.max(peak,Math.abs(output));
      if(Math.abs(dry[i])>ceiling) over++;
    }
    return {ceiling,displayDbfs:Math.round(20*Math.log10(ceiling)),aboveCeilingInputSamples:over,
      eventOutputPeak:peak,eventGainDb:10*Math.log10(wetEnergy/dryEnergy)};
  });
}

const backend=nativeBackend();
try {
  for(const [scene, classIds] of selected){
    const row=manifest.cases.find(item=>item.name===scene);
    const observed=chrome.records.find(item=>item.scene===scene && item.mode==='classifier');
    assert.equal(sha256(await readFile('work/fast-qa/'+scene+'.wav')),row.inputSha256);
    const npz=await readFile('work/fast-qa/chrome/classifier-'+scene+'.npz');
    assert.equal(sha256(npz),observed.captureSha256);
    const dry=readNpy(unzipSync(npz)['dry.npy']);
    const frames=new Resampler().push(dry,rate);
    const [start,end]=row.eventSec.map(t=>1000*t);
    const firstSample=Math.round(start*rate/1000), lastSample=Math.round(end*rate/1000);
    const energy=new Float64Array(lastSample-firstSample+1);
    for(let j=firstSample;j<lastSample;j++) energy[j-firstSample+1]=energy[j-firstSample]+dry[j]**2;
    const energyPassed = ms => {
      const index=Math.max(0,Math.min(energy.length-1,Math.round((ms-start)*rate/1000)));
      return 100*energy[index]/energy[energy.length-1];
    };
    const sceneData={scene,eventMs:[start,end],sourceSha256:row.inputSha256,captureSha256:observed.captureSha256,
      actualChrome:{events:observed.events,eventGainDb:observed.metrics.eventGainDb,
        first20pct10msFrameFromEventMs:observed.metrics.first20pct10msFrameFromEventMs,dryPeak:observed.metrics.dryPeak},
      peakOnly:peakOnly(dry,Math.round(start*rate/1000),Math.round(end*rate/1000)),thresholdChecks:[],phase0Windows:[]};
    for(const phase of [0,25,50,75]){
      const windows=[];
      for(let offset=phase*16;offset+15600<=frames.length;offset+=1600) {
        windows.push({tStartMs:offset/16,tEndMs:(offset+15600)/16,frames:frames.subarray(offset,offset+15600)});
      }
      const detections=await backend.classify(windows,{...core,mapDenseScores(scores){
        const values=core.mapDenseScores(scores);
        values.gunshot=Math.max(values.gunshot,scores[423],scores[424]);
        let best=0;
        for(let i=1;i<scores.length;i++)if(scores[i]>scores[best])best=i;
        return {...values,topIndex:best};
      }});
      const summary={phaseMs:phase,classes:{}};
      for(const id of classIds){
        const first=detections.find(d=>d.tEndMs>=start && d.scores[id]>=thresholds[id]);
        const inside=detections.filter(d=>d.tEndMs>=start && d.tEndMs<=end);
        const peak=inside.reduce((best,d)=>d.scores[id]>best.scores[id]?d:best);
        summary.classes[id]={firstWindowEndMs:first?.tEndMs??null,firstFromOnsetMs:first?first.tEndMs-start:null,
          firstScore:first?.scores[id]??null,eventEnergyAlreadyPlayedPct:first?energyPassed(first.tEndMs):null,
          maxAtWindowEndInsideEvent:peak.scores[id],insidePeakWindowEndMs:peak.tEndMs,
          maxAcrossClip:Math.max(...detections.map(d=>d.scores[id]))};
      }
      sceneData.thresholdChecks.push(summary);
      if(!phase) {
        sceneData.phase0Windows=detections.map(d=>[d.tEndMs,d.scores.topIndex,d.topFamily,...core.CLASS_IDS.map(id=>d.scores[id])]);
        sceneData.phase0TopLabels=Object.fromEntries([...new Set(detections.map(d=>d.scores.topIndex))].map(i=>[i,names[i]]));
      }
    }
    report.scenes.push(sceneData);
  }
} finally {backend.close();}
await writeFile(evidence+'/quiet-diagnostics.json',JSON.stringify(report,null,2)+'\n');
for(const scene of report.scenes) console.log(scene.scene, JSON.stringify(scene.thresholdChecks), JSON.stringify(scene.peakOnly));
