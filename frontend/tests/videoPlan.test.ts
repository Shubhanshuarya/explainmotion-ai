import { describe, expect, it } from 'vitest';
import { MAX_SECONDS, MIN_SECONDS, splitFor } from '../src/videoPlan';

// These expectations mirror backend/tests/test_full_video.py: the popup must promise the same number of paid calls.
describe('splitFor', () => {
  it('matches the backend plan', () => {
    expect(splitFor(10)).toEqual([10]);
    expect(splitFor(15)).toEqual([15]);
    expect(splitFor(25)).toEqual([13, 12]);
    expect(splitFor(30)).toEqual([15, 15]);
    expect(splitFor(45)).toEqual([15, 15, 15]);
    expect(splitFor(120)).toEqual(Array(8).fill(15));
  });
  it('always adds up to the requested length in parts of at most 15 s', () => {
    for (let total = MIN_SECONDS; total <= MAX_SECONDS; total += 1) {
      const plan = splitFor(total);
      expect(plan.reduce((sum, part) => sum + part, 0)).toBe(total);
      expect(Math.max(...plan)).toBeLessThanOrEqual(15);
      expect(Math.min(...plan)).toBeGreaterThanOrEqual(3);
    }
  });
  it('clamps typing mistakes instead of breaking', () => {
    expect(splitFor(0)).toEqual([10]);
    expect(splitFor(Number.NaN)).toEqual([10]);
    expect(splitFor(99999).reduce((a, b) => a + b, 0)).toBe(600);
  });
});
