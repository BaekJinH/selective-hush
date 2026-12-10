import type { ClassId, Detection, TopFamily } from '@selective-hush/engine';
import mapping from './mapping.json';
import families from './families.json';

const classes = Object.keys(mapping) as ClassId[];
export const classIndices = Object.fromEntries(classes.map(id => [id, Object.values(mapping[id])])) as Record<ClassId, number[]>;
const indexToClass = new Map(classes.flatMap(id => classIndices[id].map(index => [index, id] as const)));
const speech = new Set<number>(Object.values(families.speech));
const music = new Set<number>(Object.values(families.music));

export function topFamilyFromIndex(index: number): TopFamily {
  if (speech.has(index)) return 'speech';
  if (music.has(index)) return 'music';
  return 'other';
}

export function topFamilyFromDense(scores: ArrayLike<number>): TopFamily {
  if (scores.length !== 521) throw new Error('Expected 521 YAMNet output scores');
  let top = 0;
  for (let i = 1; i < scores.length; i++) if (scores[i] > scores[top]) top = i;
  return topFamilyFromIndex(top);
}

/** The SDK may order tied categories differently from the native result tensor. */
export function topFamilyFromCategories(categories: Iterable<{ index: number; score: number }>): TopFamily {
  let best = -Infinity;
  let top = Infinity;
  for (const {index, score} of categories) {
    if (score > best || (score === best && index < top)) {
      top = index;
      best = score;
    }
  }
  return topFamilyFromIndex(top);
}

export function mapCategoryScores(categories: Iterable<{ index: number; score: number }>): Record<ClassId, number> {
  const scores = Object.fromEntries(classes.map(id => [id, 0])) as Record<ClassId, number>;
  for (const { index, score } of categories) {
    const id = indexToClass.get(index);
    if (id !== undefined) scores[id] = Math.max(scores[id], score);
  }
  return scores;
}

export function mapDenseScores(scores: ArrayLike<number>): Record<ClassId, number> {
  if (scores.length !== 521) throw new Error('Expected 521 YAMNet output scores');
  return Object.fromEntries(classes.map(id =>
    [id, Math.max(...classIndices[id].map(index => scores[index]))]
  )) as Record<ClassId, number>;
}

export const SAMPLE_RATE = 16_000;
export const WINDOW_SAMPLES = 15_600;
export const HOP_SAMPLES = 1_600;
export const WINDOW_MS = WINDOW_SAMPLES * 1000 / SAMPLE_RATE;

export interface Detector {
  classify(frames16k: Float32Array, tEndMs?: number): Detection;
}

interface AnalysisWindow {
  frames: Float32Array;
  tStartMs: number;
  tEndMs: number;
}

/** Timestamp is the exclusive end of the input block on the capture clock. */
export class WindowStream {
  private readonly ring = new Float32Array(WINDOW_SAMPLES);
  private write = 0;
  private untilNext = WINDOW_SAMPLES;
  private lastEndMs: number | undefined;

  push(chunk: Float32Array, tEndMs: number): AnalysisWindow[] {
    if (!Number.isFinite(tEndMs)) throw new Error('A finite capture timestamp is required');
    const startMs = tEndMs - chunk.length * 1000 / SAMPLE_RATE;
    // Resampler rounding accounts for less than 1 ms. A gap must not splice
    // unrelated audio into one window, e.g. when a busy worker drops a block.
    if (this.lastEndMs !== undefined && Math.abs(this.lastEndMs - startMs) > 1) {
      this.write = 0;
      this.untilNext = WINDOW_SAMPLES;
    }
    this.lastEndMs = tEndMs;
    const windows: AnalysisWindow[] = [];
    let pos = 0;
    while (pos < chunk.length) {
      const n = Math.min(chunk.length - pos, this.ring.length - this.write, this.untilNext);
      this.ring.set(chunk.subarray(pos, pos + n), this.write);
      this.write = (this.write + n) % this.ring.length;
      pos += n;
      this.untilNext -= n;
      if (this.untilNext === 0) {
        const frames = new Float32Array(WINDOW_SAMPLES);
        frames.set(this.ring.subarray(this.write));
        frames.set(this.ring.subarray(0, this.write), WINDOW_SAMPLES - this.write);
        const endMs = startMs + pos * 1000 / SAMPLE_RATE;
        windows.push({ frames, tStartMs: endMs - WINDOW_MS, tEndMs: endMs });
        this.untilNext = HOP_SAMPLES;
      }
    }
    return windows;
  }
}
