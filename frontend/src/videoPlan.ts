export const MIN_SECONDS = 10;
export const MAX_SECONDS = 600; // a safety cap (40 paid calls), not a product limit

/** Same split the backend uses: equal parts of at most 15 s (30 -> 15 + 15, 45 -> 15 + 15 + 15, 25 -> 13 + 12). */
export function splitFor(seconds: number): number[] {
  const total = Math.max(MIN_SECONDS, Math.min(MAX_SECONDS, Math.floor(seconds) || 0));
  const parts = Math.ceil(total / 15);
  const base = Math.floor(total / parts);
  const extra = total % parts;
  return Array.from({ length: parts }, (_, i) => base + (i < extra ? 1 : 0));
}
