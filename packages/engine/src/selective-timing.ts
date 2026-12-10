import { componentMixerLatencySamples } from './component-mixer';

// Shared with the dry fallback. This module must not initialize model weights.
export const gunshotLookaheadFrames = 4;

export function fftSizeAt(sampleRate: number): number {
  if (!Number.isFinite(sampleRate) || sampleRate < 8000 || sampleRate > 192000) {
    throw new RangeError('SelectiveGunshot needs a sample rate from 8000 to 192000 Hz');
  }
  return 2 ** Math.round(Math.log2(sampleRate * .020));
}

export function selectiveLatencySamples(sampleRate: number): number {
  const n = fftSizeAt(sampleRate);
  return n + n / 2 * gunshotLookaheadFrames + componentMixerLatencySamples(sampleRate);
}
