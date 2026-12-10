import {readFile} from 'node:fs/promises';

// Candidate B is a research preview. The shipped calibration.json has neither setting.
export const candidateB=Object.freeze({
  spectralImpulse:Object.freeze({minDbfs:-24,immediateShare:.90,decayShare:.70,decayDb:6}),
  priorSupport:Object.freeze({fraction:.5,required:5})
});

export function applyCandidateB(config) {
  config.transientGuard.spectralImpulse={...candidateB.spectralImpulse};
  config.confirmation.priorSupport={...candidateB.priorSupport};
  return config;
}

/** Preview build hook; intercept the engine's JSON import without writing to the checkout. */
export function candidateBPlugin() {
  return {name:'hush-r5-research-candidate-b',setup(builder) {
    builder.onLoad({filter:/packages[/\\]engine[/\\]src[/\\]calibration\.json$/},async({path})=>{
      const settings=JSON.parse(await readFile(path,'utf8'));
      settings.spectralImpulse={...candidateB.spectralImpulse};
      settings.confirmation={...settings.confirmation,priorSupport:{...candidateB.priorSupport}};
      return {loader:'json',contents:JSON.stringify(settings)};
    });
  }};
}
