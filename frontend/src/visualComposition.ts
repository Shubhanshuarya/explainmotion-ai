import type { VisualType } from './types';

export type VisualComposition =
  | 'process-flow'
  | 'architecture'
  | 'data-flow'
  | 'timeline'
  | 'comparison'
  | 'sequence-diagram';

export function selectVisualComposition(visualType: VisualType): VisualComposition {
  if (visualType === 'user-flow') return 'process-flow';
  if (visualType === 'summary') return 'timeline';
  return visualType;
}

export const supportedVisualTypes: VisualType[] = [
  'process-flow',
  'architecture',
  'data-flow',
  'timeline',
  'comparison',
  'sequence-diagram',
  'user-flow',
  'summary',
];
