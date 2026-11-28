import { describe, expect, it } from 'vitest';
import { sentenceIndexAt, splitSentences, stagger } from '../src/lessonTiming';

describe('stagger', () => {
  it('spreads the reveals of a long scene over most of it', () => {
    const frames = 24 * 25; // a 25 second scene
    const gap = stagger(frames, 5);
    expect(gap * 5).toBeGreaterThan(frames * 0.45);
    expect(gap * 5).toBeLessThanOrEqual(frames * 0.62);
  });
  it('never makes reveals instant or absurdly slow', () => {
    expect(stagger(10, 6)).toBe(8);
    expect(stagger(24 * 60, 2)).toBe(120);
    expect(stagger(240, 0)).toBeGreaterThan(0);
  });
});

describe('captions follow the voice', () => {
  const text = 'A spoon scoops soup. A fork pokes food so you can lift it. Which one would you pick for noodles?';
  const sentences = splitSentences(text);
  it('splits into whole sentences', () => {
    expect(sentences).toEqual(['A spoon scoops soup.', 'A fork pokes food so you can lift it.', 'Which one would you pick for noodles?']);
  });
  it('shows the first sentence at the start and the last at the end', () => {
    expect(sentenceIndexAt(sentences, 0, 12)).toBe(0);
    expect(sentenceIndexAt(sentences, 11.9, 12)).toBe(2);
    expect(sentenceIndexAt(sentences, 99, 12)).toBe(2);
  });
  it('moves through the sentences in order, longer sentences lasting longer', () => {
    const seen = Array.from({ length: 120 }, (_, i) => sentenceIndexAt(sentences, i / 10, 12));
    expect([...seen].sort()).toEqual(seen);
    expect(seen.filter((i) => i === 1).length).toBeGreaterThan(seen.filter((i) => i === 0).length);
  });
  it('handles text without punctuation', () => {
    expect(splitSentences('no punctuation here')).toEqual(['no punctuation here']);
  });
});
