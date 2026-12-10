import { describe, expect, it } from 'vitest';
import { CLASS_IDS, defaultConfig, sensitivityThreshold } from '@selective-hush/engine';
import { defaults, sanitize, type Settings } from '../src/shared';

describe('saved sensitivity settings', () => {
  it.each([[0.30, 'high'], [0.45, 'med'], [0.60, 'low']] as const)(
    'migrates the old %s cutoff to the %s tier for each class', (threshold, tier) => {
      const oldRules = Object.fromEntries(CLASS_IDS.map(id =>
        [id, { enabled: true, action: 'reduce', level: 0.22, threshold }]));
      const upgraded = sanitize({ rules: oldRules, guard: false, preDelayMs: 70 } as Partial<Settings>);
      expect(upgraded.guard).toBe(false);
      expect(upgraded.preDelayMs).toBe(70);
      for (const id of CLASS_IDS) {
        expect(upgraded.rules[id]).toEqual({
          enabled: true, action: 'reduce', level: 0.22,
          sensitivity: tier, threshold: sensitivityThreshold(id, tier),
        });
      }
    });

  it('uses the named tier across builds and the release guard default on fresh installs', () => {
    const saved = defaults();
    expect(saved.guard).toBe(defaultConfig().transientGuard.enabled);
    saved.rules.scream.sensitivity = 'high';
    saved.rules.scream.threshold = 0.60;
    expect(sanitize(saved).rules.scream.threshold).toBe(sensitivityThreshold('scream', 'high'));
  });
});
