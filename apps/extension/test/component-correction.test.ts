import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest';
import { ComponentSeparator } from '../../../packages/engine/src/component-separator';

interface CorrectionWorklet {
  process(inputs: Float32Array[][], outputs: Float32Array[][]): boolean;
}

let Worklet: new (settings: AudioWorkletNodeOptions) => CorrectionWorklet;

beforeAll(async () => {
  vi.stubGlobal('sampleRate', 48000);
  vi.stubGlobal('AudioWorkletProcessor', class { port = {postMessage() {}}; });
  vi.stubGlobal('registerProcessor', (_: string, constructor: typeof Worklet) => { Worklet = constructor; });
  await import('../src/component/worklet');
});
afterAll(() => vi.unstubAllGlobals());

describe('permanently connected dry path', () => {
  it('emits zero correction for an unselected mixture', () => {
    const node = new Worklet({processorOptions:{levels:{}}});
    const tone = Float32Array.from({length:128}, (_, i) => Math.sin(i * 0.1) * 0.5);
    for (let k=0; k<12; k++) {
      const left = new Float32Array(128), right = new Float32Array(128);
      node.process([[tone, tone]], [[left, right]]);
      expect(left.every(value => value === 0) && right.every(value => value === 0)).toBe(true);
    }
  });

  it('reconstructs the selected stereo engine output after adding its correction to aligned dry', () => {
    const levels = {gunshot:0, explosion:.15, fragment:0, dog_bark:.4};
    const node = new Worklet({processorOptions:{levels}});
    const engine = new ComponentSeparator(48000);
    engine.setLevels(levels);
    const n = 4096;
    const inputs = [
      Float32Array.from({length:n}, (_,i) => .3 * Math.sin(i*.047) + .13*Math.sin(i*1.2)),
      Float32Array.from({length:n}, (_,i) => .2 * Math.cos(i*.21) + .17*Math.sin(i*.48)),
    ];
    const expected = [new Float32Array(n), new Float32Array(n)];
    engine.process(inputs[0], inputs[1], expected[0], expected[1]);
    let peakError = 0, peakCorrection = 0;
    for (let start=0; start<n; start+=128) {
      const block = inputs.map(channel => channel.subarray(start, start + 128));
      const correction = [new Float32Array(128), new Float32Array(128)];
      node.process([block], [correction]);
      for (let channel=0; channel<2; channel++) {
        for (let i=0; i<128; i++) {
          const index = start+i, dry = inputs[channel][index-engine.latencySamples] ?? 0;
          const value = correction[channel][i];
          peakError = Math.max(peakError, Math.abs(Math.fround(dry+value)-expected[channel][index]));
          peakCorrection = Math.max(peakCorrection, Math.abs(value));
        }
      }
    }
    expect(peakCorrection).toBeGreaterThan(.001);
    expect(peakError).toBeLessThan(5e-8);
  });
});
