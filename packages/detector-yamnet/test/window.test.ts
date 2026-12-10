import { describe, expect, it } from 'vitest';
import { WindowStream, mapCategoryScores, mapDenseScores, topFamilyFromCategories, topFamilyFromDense } from '../src/index';

describe('YAMNet adapter', () => {
  it('uses a full first window, then exact overlapping hops across chunk boundaries', () => {
    const source = Float32Array.from({ length: 23_600 }, (_, i) => i);
    const stream = new WindowStream();
    const windows = [];
    for (let start = 0; start < source.length; start += 351) {
      const chunk = source.subarray(start, start + 351);
      windows.push(...stream.push(chunk, 6400 + (start + chunk.length) / 16));
    }
    expect(windows.map(w => [w.tStartMs, w.tEndMs])).toEqual([
      [6400, 7375], [6500, 7475], [6600, 7575], [6700, 7675], [6800, 7775], [6900, 7875],
    ]);
    windows.forEach(({ frames }, i) => {
      expect(frames).toEqual(source.subarray(i * 1600, i * 1600 + 15_600));
    });
  });

  it.each([[2, 'speech'], [137, 'music'], [11, 'other']] as const)(
    'finds the global top class %i in the full ontology and breaks ties by lower index', (index, family) => {
      const scores = new Float32Array(521);
      scores[index] = scores[400] = 0.9;
      const reversed = Array.from(scores, (score, i) => ({index:i, score})).reverse();
      expect(topFamilyFromDense(scores)).toBe(family);
      expect(topFamilyFromCategories(reversed)).toBe(family);
    });

  it('waits for a fresh complete window after dropped audio', () => {
    const stream = new WindowStream();
    stream.push(new Float32Array(15_599).fill(1), 15_599 / 16);
    expect(stream.push(new Float32Array(1), 1025)).toHaveLength(0);
    const [window] = stream.push(new Float32Array(15_599), 1025 + 15_599 / 16);
    expect(window.frames.every(sample => sample === 0)).toBe(true);
  });

  it('uses the maximum mapped category in both sparse and dense outputs', () => {
    const scores = new Float32Array(521);
    scores[70] = 0.9;
    scores[69] = 0.5;
    scores[73] = 0.7;
    scores[0] = 1;
    const categories = Array.from(scores, (score, index) => ({ index, score })).reverse();
    expect(mapCategoryScores(categories)).toEqual(mapDenseScores(scores));
    expect(mapCategoryScores(categories).dog_bark).toBeCloseTo(0.9);
    expect(mapCategoryScores(categories).chewing).toBe(0);
  });
});
