import { describe, expect, it } from 'vitest';
import { FastPeakReducer, fastPeakLatencySamples } from '../src/fast-peak';

describe('FastPeakReducer', () => {
  it('mutes loud events at their first sample and restores quiet playback after the burst', () => {
    const rate = 48000, dsp = new FastPeakReducer(rate), d = dsp.latencySamples;
    dsp.setCeiling(0.25);
    dsp.setMutePeaks(true);
    const input = new Float32Array(rate).fill(0.02);
    input[1500] = 0.8;
    input[4000] = -0.9;
    const l = new Float32Array(rate), r = new Float32Array(rate);
    dsp.process(input, input, l, r);
    expect(l[1000]).toBe(input[1000]);
    expect(l[1500 + d]).toBe(0);
    expect(l[2400 + d]).toBe(0);
    expect(l[4000 + d]).toBeCloseTo(0, 10);
    expect(l[rate - 1]).toBeCloseTo(0.02, 5);
    dsp.setCeiling(1);
    dsp.process(input, input, l, r);
    expect(l[1500 + d]).toBe(input[1500]);
  });
  it.each([8000, 16000, 44100, 48000, 96000, 192000])(
    'bounds the first and subsequent peaks in either channel at %i Hz',
    rate => {
      const dsp = new FastPeakReducer(rate);
      const delay = Math.round(rate * 0.002);
      expect(dsp.latencySamples).toBe(delay);
      dsp.setCeiling(0.2);
      const n = 8 * delay + 513;
      const l = new Float32Array(n).fill(0.03), r = new Float32Array(n).fill(-0.01);
      const outL = new Float32Array(n), outR = new Float32Array(n);
      // Startup, quantum boundary and clusters of conflicting stereo peaks.
      l[0] = -1;
      const boundary = Math.ceil(delay / 128 + 1) * 128 - 1;
      r[boundary] = 1.4;
      for (let i = boundary + 111; i < boundary + 111 + 4 * delay; i++) {
        r[i] = Math.cos(i * 1.19) * 1.2;
        l[i] = Math.sin(i * 0.31) * (i % 7) / 3;
      }
      for (let i = 0; i < n; i += 128) {
        dsp.process(l.subarray(i, i + 128), r.subarray(i, i + 128),
          outL.subarray(i, i + 128), outR.subarray(i, i + 128));
      }
      expect(outL.slice(0, delay)).toEqual(new Float32Array(delay));
      expect(outL[delay]).toBeCloseTo(-0.2, 6);
      let largest = 0, stereoRatioError = 0;
      for (let i = delay; i < n; i++) {
        largest = Math.max(largest, Math.abs(outL[i]), Math.abs(outR[i]));
        stereoRatioError = Math.max(stereoRatioError,
          Math.abs(outL[i] * r[i-delay] - outR[i] * l[i-delay]));
      }
      expect(largest).toBeLessThanOrEqual(Math.fround(0.2));
      expect(stereoRatioError).toBeLessThan(1e-7);
    }
  );

  it('keeps a quiet bed steady between rapid peaks, then recovers smoothly', () => {
    const rate = 48000;
    const dsp = new FastPeakReducer(rate);
    dsp.setCeiling(0.2);
    const l = new Float32Array(rate).fill(0.025);
    const r = new Float32Array(rate).fill(-0.05);
    const outL = new Float32Array(rate), outR = new Float32Array(rate);
    const first = 1000, spacing = Math.round(0.111 * rate), last = first + 2 * spacing;
    for (let i = first; i <= last; i += spacing) r[i] = 1;
    dsp.process(l, r, outL, outR);
    const delay = dsp.latencySamples;
    expect(outL[first - 1]).toBe(l[0]);
    const held = outL.subarray(first + delay, last + delay + 1);
    expect(Math.min(...held)).toBeCloseTo(0.005, 6);
    expect(Math.max(...held)).toBeCloseTo(0.005, 6);
    let maxGainStep = 0;
    for (let i = last + delay + 1; i < outL.length; i++) {
      const change = (outL[i] - outL[i-1]) / l[i];
      if (change < 0) throw new Error('Release became non-monotone');
      maxGainStep = Math.max(maxGainStep, change);
    }
    expect(maxGainStep).toBeLessThan(0.001);
    expect(outL[rate-1]).toBeCloseTo(l[0], 5);
  });

  it('passes unity exactly and applies ceiling edits even to audio inside the delay', () => {
    const dsp = new FastPeakReducer(48000);
    const d = dsp.latencySamples;
    const l = new Float32Array(d).fill(1.3), r = new Float32Array(d).fill(-0.67);
    const outL = new Float32Array(d), outR = new Float32Array(d);
    dsp.process(l, r, outL, outR);
    dsp.setCeiling(0.1);
    dsp.process(l, r, outL, outR);
    expect(Math.max(...outL)).toBeLessThanOrEqual(Math.fround(0.1));
    expect(dsp.minimumBlockGain).toBeCloseTo(0.1 / l[0], 6);
    dsp.setCeiling(1);
    dsp.process(l, r, outL, outR);
    expect(outL).toEqual(l);
    expect(outR).toEqual(r);
    expect(dsp.minimumBlockGain).toBe(1);
    dsp.setCeiling(0);
    dsp.process(l, r, outL, outR);
    expect(outL.every(x => x === 0) && outR.every(x => x === 0)).toBe(true);
    expect(dsp.minimumBlockGain).toBe(0);
    expect(() => fastPeakLatencySamples(NaN)).toThrow(RangeError);
    expect(() => dsp.setCeiling(NaN)).toThrow(RangeError);
  });
});
