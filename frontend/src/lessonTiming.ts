/**
 * Frames between the reveals of `count` items so that they are spread over `share` of the scene.
 * Long explanations therefore reveal slowly, in step with the voice, instead of all appearing at once.
 */
export function stagger(durationFrames: number, count: number, share = 0.6, cap = 120) {
  return Math.max(8, Math.min(cap, Math.floor((durationFrames * share) / Math.max(1, count))));
}

/** Which sentence of the narration is being spoken at time `t` (weighted by sentence length). */
export function sentenceIndexAt(sentences: string[], t: number, speechSeconds: number) {
  const weights = sentences.map((sentence) => Math.max(8, sentence.length));
  const total = weights.reduce((sum, weight) => sum + weight, 0) || 1;
  let end = 0;
  for (let i = 0; i < sentences.length; i += 1) {
    end += (weights[i] / total) * speechSeconds;
    if (t < end) return i;
  }
  return Math.max(0, sentences.length - 1);
}

export function splitSentences(text: string) {
  const parts = text.match(/[^.!?]+[.!?]+["')]*|[^.!?]+$/g) ?? [text];
  return parts.map((part) => part.trim()).filter(Boolean);
}

