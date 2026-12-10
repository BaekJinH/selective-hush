import { COMPONENT_IDS, type ComponentId } from '../../../../packages/engine/src/component-contract';
import { idle } from '../shared';

export const levelsKey = 'componentLevels';
export const savedLevelsKey = 'componentSavedLevels';
export const referencesKey = 'componentReferences';
export type Levels = Record<ComponentId, number>;

const starter: Partial<Levels> = {gunshot: 0.15, explosion: 0.15, fragment: 0.15};

/** Missing key is a new installation. An empty object is a deliberate all-original selection. */
export function levelsFromStorage(value: unknown): Levels {
  const levels = value === undefined ? starter : value;
  return Object.fromEntries(COMPONENT_IDS.map(id => {
    const raw = levels && typeof levels === 'object' ? (levels as Partial<Levels>)[id] : undefined;
    return [id, typeof raw === 'number' && Number.isFinite(raw) ? Math.max(0, Math.min(1, raw)) : 1];
  })) as Levels;
}

export const componentIdle = () => ({
  ...idle(), ready: false, armed: false, editing: false, differenceRms: 0,
  levels: levelsFromStorage(undefined), latencySamples: 0, sampleRate: 0, editedRuns: 0,
  exactWorker: null as null | ReturnType<typeof import('./exact-stream').exactWorkerMetrics>,
  exactWorkerError: '',
});
export type ComponentStatus = ReturnType<typeof componentIdle>;
