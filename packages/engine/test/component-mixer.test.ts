import { describe, expect, it } from 'vitest';
import { StereoComponentMixer } from '../src/component-mixer';

describe('stereo component headroom', () => {
  it('passes both dry channels exactly and aligns an edit that has enough headroom', () => {
    const mix = new StereoComponentMixer(48000);
    expect(mix.latencySamples).toBe(120);
    for (let i = 0; i < 300; i++) {
      mix.push(0.125, -0.25, 0.0625, -0.125);
      expect(mix.left).toBe(i < 120 ? 0 : 0.1875);
      expect(mix.right).toBe(i < 120 ? 0 : -0.375);
    }
  });

  it('ramps the added component before a peak, preserves the dry bed and releases smoothly', () => {
    const mix = new StereoComponentMixer(48000);
    const gain: number[] = [];
    const peak = 300;
    for (let i = 0; i < 6000; i++) {
      const left = i === peak ? 1 : 0.5;
      mix.push(left, -0.25, 0.5, 0.25);
      const t = i - mix.latencySamples;
      if (t < 0) continue;
      const ratio = (mix.right + 0.25) / 0.25;
      expect(mix.left).toBeCloseTo((t === peak ? 1 : 0.5) + ratio * 0.5, 10);
      gain.push(ratio);
    }
    expect(gain[peak - 120]).toBe(1);
    expect(gain[peak - 60]).toBeCloseTo(0.5);
    expect(gain[peak]).toBe(0);
    expect(gain[peak + 1]).toBeLessThan(0.001);
    expect(gain[peak + 5000]).toBeGreaterThan(0.96);
  });

  it('bounds alternating overshoots when subtracting an estimate in opposite phase', () => {
    const mix = new StereoComponentMixer(44100);
    let peak = 0;
    for (let i = 0; i < 50000; i++) {
      const t = i / 44100;
      mix.push(Math.sin(t * 2700), Math.cos(t * 4750), Math.sin(t * 5044), Math.cos(t * 9420));
      peak = Math.max(peak, Math.abs(mix.left), Math.abs(mix.right));
    }
    expect(peak).toBeLessThanOrEqual(1.000001);
    expect(peak).toBeGreaterThan(0.99);
  });
});
