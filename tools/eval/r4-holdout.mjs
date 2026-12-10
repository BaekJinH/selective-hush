import { executeHoldout } from './holdout-runner.mjs';
import { rules, gates, retained, verifyFreeze, checkAllAudio } from './r4-freeze.mjs';

await executeHoldout({
  currentName: 'r4', baselineName: 'r3', baselineCommit: rules.baselineCommit,
  rules, gates, verifyFreeze, checkAllAudio,
  summarizeComparison(gate, differences, current, reference) {
    return {
      recallComparison: {sameHoldoutChangedDecisions:differences},
      audioGates: {...gate, pairedRecallRetained:retained(current, reference)}
    };
  }
});
