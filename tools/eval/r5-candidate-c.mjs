import {readFile} from 'node:fs/promises';
import {candidateB} from './r5-candidate.mjs';

// Fixed from the pre-existing development negatives/mixes and newly selected
// isolated development positives. This preview is separate from candidate B.
export const candidateC=Object.freeze({
  attackMs:5,
  spectralImpulse:Object.freeze({...candidateB.spectralImpulse,loud:Object.freeze({minDbfs:-15,share:.75})}),
  contextEvidence:Object.freeze({brightHighRiseDb:12,impactNovelShare:.25}),
  contextHoldMs:500,
  priorSupport:Object.freeze({...candidateB.priorSupport,contextOnly:true})
});

export function applyCandidateC(config) {
  config.transientGuard.attackMs=candidateC.attackMs;
  config.transientGuard.spectralImpulse={...candidateC.spectralImpulse,loud:{...candidateC.spectralImpulse.loud}};
  config.transientGuard.contextEvidence={...candidateC.contextEvidence};
  config.confirmation.contextHoldMs=candidateC.contextHoldMs;
  config.confirmation.priorSupport={...candidateC.priorSupport};
  return config;
}

export function candidateCPlugin() {
  return {name:'hush-r5-research-candidate-c',setup(builder) {
    builder.onLoad({filter:/packages[/\\]engine[/\\]src[/\\]calibration\.json$/},async({path})=>{
      const settings=JSON.parse(await readFile(path,'utf8'));
      settings.transientAttackMs=candidateC.attackMs;
      settings.spectralImpulse=candidateC.spectralImpulse;
      settings.contextEvidence=candidateC.contextEvidence;
      settings.confirmation={...settings.confirmation,contextHoldMs:candidateC.contextHoldMs,priorSupport:candidateC.priorSupport};
      return {loader:'json',contents:JSON.stringify(settings)};
    });
  }};
}
