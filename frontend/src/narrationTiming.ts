export type NarrationWordTiming = {
  word: string;
  start: number;
  end: number;
  revealAt: number;
};

type NarrationWord = Omit<NarrationWordTiming, 'revealAt'> & { weight: number };

function narrationWords(text: string): NarrationWord[] {
  const words: NarrationWord[] = [];
  const expression = /\S+/g;
  let match = expression.exec(text);

  while (match) {
    const word = match[0];
    const pauseWeight = /[.!?]["')\]]*$/.test(word)
      ? 2.8
      : /[,;:]["')\]]*$/.test(word)
        ? 1.7
        : 1;
    words.push({
      word,
      start: match.index,
      end: match.index + word.length,
      weight: pauseWeight,
    });
    match = expression.exec(text);
  }

  return words;
}

export function getNarrationWordTimings(text: string, durationMilliseconds: number): NarrationWordTiming[] {
  const words = narrationWords(text);
  const totalWeight = words.reduce((sum, word) => sum + word.weight, 0);
  let elapsedWeight = 0;

  return words.map(({ weight, ...word }) => {
    elapsedWeight += weight;
    return {
      ...word,
      revealAt: totalWeight
        ? (elapsedWeight / totalWeight) * durationMilliseconds
        : 0,
    };
  });
}

export function estimateNarrationDurationMilliseconds(text: string): number {
  return narrationWords(text).reduce((sum, word) => sum + word.weight, 0) * 420;
}
