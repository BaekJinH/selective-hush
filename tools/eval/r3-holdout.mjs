import { executeHoldout } from './holdout-runner.mjs';
import { checkAllAudio, gates, rules, verifyFreeze } from './r3-freeze.mjs';

await executeHoldout({
  currentName: 'r3', baselineName: 'r2', baselineCommit: rules.r2Commit,
  rules, checkAllAudio, gates, verifyFreeze,
  summarizeComparison(gate, differences) {
    return {
      recallComparison: { sameHoldoutChangedDecisions: differences, historicalR2SeparateSample: rules.r2HistoricalTestRecallReference },
      audioGates: { ...gate, r2ClassifierParity: differences === 0 }
    };
  }
});
