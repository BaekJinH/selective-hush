import { writeFile } from 'node:fs/promises';
import { developmentRows,pinnedCore } from './r4-dev-data.mjs';
import { pathToFileURL } from 'node:url';

// A second, independently rising frequency band can separate a broadband blast
// from a drum or voiced syllable. Use the same 10 ms spectral energy already
// computed on the audio thread. Keep a fixed absolute reference in quiet audio.
export function markFeatures(row) {
  const history=[], issues=[];
  let index=0,family='other';
  for (const tick of row.ticks) {
    for (const f of tick.features) {
      const highDb=f.rmsDbfs+10*Math.log10(Math.max(1e-16,f.hfRatio));
      let ref=-60, local=-60;
      for (let i=0;i<history.length-2;i++) {
        ref=Math.max(ref,history[i][0]); local=Math.max(local,history[i][1]);
      }
      f.highDb=highDb; f.highRise=highDb-ref; f.localRise=f.rmsDbfs-local;
      history.push([highDb,f.rmsDbfs]); if(history.length>12)history.shift();
      if (f.impactDbfs>=-18 && f.impactRiseDb>=9) {
        issues.push({at:f.endMs-row.onsetMs,family,...f});
      }
    }
    while(index<row.detections.length && row.detections[index].arrives<=tick.end) family=row.detections[index++].topFamily;
  }
  return issues;
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  const core=await pinnedCore(), {rows}=await developmentRows(core);
  const features=rows.filter(r=>['gunshot','explosion','negative'].includes(r.id)).map(r=>{
    const frames=markFeatures(r);
    return {file:r.file,id:r.id,frames:r.id==='negative'?frames:frames.filter(f=>f.at>=0&&f.at<150)};
  });
  await writeFile('work/r4-dev-onsets.json',JSON.stringify(features));
}
