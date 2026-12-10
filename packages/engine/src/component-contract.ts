/** Independent estimates exposed by the causal component preview. */
export const COMPONENT_IDS = ['gunshot','explosion','fragment','glass_break','dog_bark','scream','chewing','siren','baby_cry'] as const;
export type ComponentId = typeof COMPONENT_IDS[number];

export function componentLatencySamples(sampleRate: number): number {
  if (!Number.isFinite(sampleRate) || sampleRate < 8000 || sampleRate > 192000) {
    throw new RangeError('Sample rate must be between 8 and 192 kHz');
  }
  return 2 ** Math.round(Math.log2(sampleRate * (512 / 48000)));
}
