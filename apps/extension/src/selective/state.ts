import { idle, type Status } from '../shared';

export const gainKey = 'selectiveGunshotGain';
export const defaultGain = 0.15;
export function validGain(value: unknown): number {
  return typeof value === 'number' && Number.isFinite(value) ? Math.max(0, Math.min(2, value)) : defaultGain;
}
export interface SelectiveStatus extends Status {
  armed: boolean;
  ready: boolean;
  targetGain: number;
  estimatedShare: number;
  latencySamples: number;
  sampleRate: number;
  editing: boolean;
  editedRuns: number;
  differenceRms: number;
}
export const selectiveIdle = (): SelectiveStatus => ({...idle(), armed:false, ready:false,
  targetGain:defaultGain, estimatedShare:0, latencySamples:0, sampleRate:0,
  editing:false, editedRuns:0, differenceRms:0});
