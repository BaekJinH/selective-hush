import { describe, expect, it, vi } from 'vitest';
import { ExtraSoundPlayback } from '../src/extra-sounds/playback';
import { normalizeSelection } from '../src/extra-sounds/selection';
import { fastCategoryScores } from '../../../packages/detector-yamnet/src/fast-categories';
import labels from '../src/extra-sounds/labels.json';

describe('optional local categories', () => {
  it('validates saved selections and preserves a deliberate mute', () => {
    expect(normalizeSelection({indices: [424, 424, -1, 521, 2.5], level: 0})).toEqual({indices: [424], level: 0});
    expect(normalizeSelection(null)).toEqual({indices: [], level: 0.15});
  });

  it('includes artillery and fusillades in the fast gunfire rule while an independent explosion has its own score', () => {
    expect(labels.slice(423, 425)).toEqual(['Fusillade', 'Artillery fire']);
    for (const index of [423, 424]) {
      const scores = fastCategoryScores([{index, score: 0.66}, {index: 420, score: 0.8}]);
      expect(scores.gunshot).toBe(0.66);
      expect(scores.explosion).toBe(0.8);
    }
    expect(fastCategoryScores([{index: 420, score: 0.8}]).gunshot).toBe(0);
  });

  it('applies only current matches, releases on the audio clock, and restores a still active match after compare', () => {
    const gain = {cancelAndHoldAtTime: vi.fn(), linearRampToValueAtTime: vi.fn(), setValueAtTime: vi.fn()};
    const disconnect = vi.fn();
    const ctx = {currentTime: 1, createGain: () => ({gain, connect: vi.fn(), disconnect})};
    const stage = new ExtraSoundPlayback(ctx as unknown as AudioContext, {} as AudioNode);
    stage.configure({indices:[0], level:0});
    gain.linearRampToValueAtTime.mockClear();
    stage.onDetection({extraHits: [0], tEndMs: 500});
    stage.onDetection({extraHits: [4], tEndMs: 1000});
    expect(gain.linearRampToValueAtTime).not.toHaveBeenCalled();
    stage.onDetection({extraHits: [0], tEndMs: 1000});
    expect(gain.linearRampToValueAtTime).toHaveBeenCalledWith(0, 1.008);
    expect(gain.linearRampToValueAtTime.mock.lastCall?.[0]).toBe(1);
    expect(gain.linearRampToValueAtTime.mock.lastCall?.[1]).toBeCloseTo(1.36, 9);
    ctx.currentTime = 1.1;
    stage.compare(true);
    expect(gain.linearRampToValueAtTime).toHaveBeenLastCalledWith(1, 1.108);
    stage.compare(false);
    expect(gain.setValueAtTime).toHaveBeenLastCalledWith(0, 1.24);
    stage.close();
    expect(disconnect).toHaveBeenCalled();
  });
});
