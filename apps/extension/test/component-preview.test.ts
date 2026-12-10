import { describe, expect, it } from 'vitest';
import { COMPONENT_IDS } from '../../../packages/engine/src/component-contract';
import { levelsFromStorage } from '../src/component/state';

describe('component selection storage', () => {
  it('distinguishes a new install from a saved empty selection', () => {
    const initial = levelsFromStorage(undefined);
    expect(Object.keys(initial).sort()).toEqual([...COMPONENT_IDS].sort());
    expect(Object.entries(initial).filter(([, level]) => level < 1).map(([id]) => id).sort())
      .toEqual(['explosion', 'fragment', 'gunshot']);
    expect(Object.values(levelsFromStorage({})).every(level => level === 1)).toBe(true);
  });

  it('retains each requested mute or reduction, with unchanged gain for unknown or invalid entries', () => {
    const selection = levelsFromStorage({gunshot: 0, explosion: 0.45, siren: NaN, fragment: 5, unknown: 0});
    expect(selection.gunshot).toBe(0);
    expect(selection.explosion).toBe(0.45);
    expect(selection.siren).toBe(1);
    expect(selection.fragment).toBe(1);
    expect(selection).not.toHaveProperty('unknown');
  });
});
