import { createHash } from 'node:crypto';
import { describe, expect, it } from 'vitest';
import { RepeatedSoundMatcher } from '../src/repeated-sound';
import { repeatedFrames } from './repeated-frames';

// Computed with the frozen pre-optimization implementation at c372925.
// Changing cache policy must preserve negative stereo gains, fractional
// alignments, overlapping voices, edits, release tails and historical reads.
const previous = [
  [8000, '427ba1702f990ae2b5ed88cf0904917b5b1384a41cb46f7f455df7d22eec0a4b'],
  [16000, '90aa875e69a0104efa724335ef822f2764ad3ff8c46806fbe6c9f8cfc69572a8'],
  [44100, '204bdfa1a8eaa7934dadc61c2576cd1bbda5d12ebed2b4f3a25e186189c42fec'],
  [48000, 'a39735989d8556c715d638fb772cb9420d26f85b37f1cc69dc32a00410e30364'],
  [96000, 'f1355049fb1d14ea6d6558c9fafb08b1884ce9d41d22e439a6f81b0bdf32a9f5'],
  [192000, '5346306a5ad67a9b2f1231b76d440ee38583e4633a03328d227b225e14855534'],
] as const;

describe('registered effect cache equivalence', () => {
  it.each(previous)('preserves the signed reference sequence at %i Hz', (rate, expected) => {
    const output = repeatedFrames(RepeatedSoundMatcher,rate);
    const digest = createHash('sha256').update(Buffer.from(output.buffer)).digest('hex');
    expect(digest).toBe(expected);
  }, 40000);
});
