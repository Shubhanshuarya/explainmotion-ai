import type { AnimationPosition, AnimationSpec } from './types';

export type AnimationFrameState = {
  x: number | null;
  y: number | null;
  scale: number;
  rotate: number;
  opacity: number;
  reveal: number;
  draw: number;
  pulse: number;
};

const ACTIONS = new Set([
  'move',
  'scale',
  'rotate',
  'fade',
  'reveal',
  'draw',
  'pulse',
  'followPath',
]);
const EASINGS = new Set(['linear', 'ease-in', 'ease-out', 'ease-in-out']);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function validPosition(value: unknown): value is AnimationPosition {
  return isRecord(value)
    && Object.keys(value).length === 2
    && 'x' in value
    && 'y' in value
    && typeof value.x === 'number'
    && Number.isFinite(value.x)
    && value.x >= 0
    && value.x <= 100
    && typeof value.y === 'number'
    && Number.isFinite(value.y)
    && value.y >= 0
    && value.y <= 100;
}

function assertKeys(spec: Record<string, unknown>, required: string[]) {
  const allowed = new Set([
    'action',
    'startFrame',
    'durationFrames',
    'fromValue',
    'toValue',
    'path',
    'easing',
    'loop',
  ]);
  for (const key of Object.keys(spec)) {
    if (!allowed.has(key)) throw new TypeError(`Unsupported animation field: ${key}`);
  }
  for (const key of required) {
    if (!(key in spec)) throw new TypeError(`Missing animation field: ${key}`);
  }
}

export function validateAnimationSpec(
  input: unknown,
  sceneDurationFrames: number,
): AnimationSpec[] {
  if (!Array.isArray(input)) throw new TypeError('Animation specification must be an array');
  if (!Number.isInteger(sceneDurationFrames) || sceneDurationFrames < 1) {
    throw new TypeError('Scene duration must be a positive frame count');
  }

  return input.map((value, index) => {
    if (!isRecord(value) || typeof value.action !== 'string' || !ACTIONS.has(value.action)) {
      throw new TypeError(`Animation ${index} has an unsupported action`);
    }

    const action = value.action;
    const required = action === 'followPath'
      ? ['action', 'startFrame', 'durationFrames', 'path']
      : action === 'move'
        ? ['action', 'startFrame', 'durationFrames', 'fromValue', 'toValue']
        : ['action', 'startFrame', 'durationFrames', 'fromValue', 'toValue'];
    assertKeys(value, required);

    if (!Number.isInteger(value.startFrame) || (value.startFrame as number) < 0) {
      throw new TypeError(`Animation ${index} startFrame must be a non-negative integer`);
    }
    if (!Number.isInteger(value.durationFrames) || (value.durationFrames as number) < 1) {
      throw new TypeError(`Animation ${index} durationFrames must be a positive integer`);
    }
    if ((value.startFrame as number) + (value.durationFrames as number) > sceneDurationFrames) {
      throw new TypeError(`Animation ${index} exceeds the scene frame range`);
    }
    if (value.easing !== undefined && !EASINGS.has(String(value.easing))) {
      throw new TypeError(`Animation ${index} has an unsupported easing function`);
    }
    if (value.loop !== undefined && typeof value.loop !== 'boolean') {
      throw new TypeError(`Animation ${index} loop must be a boolean`);
    }
    if (value.loop === true && action !== 'pulse') {
      throw new TypeError('Only pulse animations can loop');
    }

    if (action === 'move') {
      if (!validPosition(value.fromValue) || !validPosition(value.toValue)) {
        throw new TypeError(`Animation ${index} move values must be canvas positions`);
      }
    } else if (action === 'followPath') {
      if (value.fromValue != null || value.toValue != null) {
        throw new TypeError(`Animation ${index} followPath cannot have fromValue or toValue`);
      }
      if (!Array.isArray(value.path) || value.path.length < 2 || !value.path.every(validPosition)) {
        throw new TypeError(`Animation ${index} followPath needs at least two valid positions`);
      }
    } else {
      if (value.path !== undefined && (!Array.isArray(value.path) || value.path.length > 0)) {
        throw new TypeError(`Animation ${index} ${action} action cannot include a path`);
      }
      if (
        typeof value.fromValue !== 'number'
        || !Number.isFinite(value.fromValue)
        || typeof value.toValue !== 'number'
        || !Number.isFinite(value.toValue)
      ) {
        throw new TypeError(`Animation ${index} values must be finite numbers`);
      }
      if (['fade', 'reveal', 'draw', 'pulse'].includes(action)) {
        if (value.fromValue < 0 || value.fromValue > 1 || value.toValue < 0 || value.toValue > 1) {
          throw new TypeError(`Animation ${index} values must be between 0 and 1`);
        }
      }
      if (action === 'scale' && (value.fromValue <= 0 || value.toValue <= 0)) {
        throw new TypeError(`Animation ${index} scale values must be greater than zero`);
      }
    }

    return value as unknown as AnimationSpec;
  });
}

function ease(progress: number, easing: AnimationSpec['easing'] = 'linear') {
  if (easing === 'ease-in') return progress * progress;
  if (easing === 'ease-out') return 1 - (1 - progress) ** 2;
  if (easing === 'ease-in-out') {
    return progress < 0.5
      ? 2 * progress * progress
      : 1 - ((-2 * progress + 2) ** 2) / 2;
  }
  return progress;
}

function interpolateNumber(from: number, to: number, progress: number) {
  return from + (to - from) * progress;
}

function interpolatePath(path: AnimationPosition[], progress: number): AnimationPosition {
  const lengths = path.slice(1).map((point, index) => (
    Math.hypot(point.x - path[index].x, point.y - path[index].y)
  ));
  const totalLength = lengths.reduce((sum, length) => sum + length, 0);
  if (totalLength === 0) return path[0];

  let distance = totalLength * progress;
  for (let index = 0; index < lengths.length; index += 1) {
    const segmentLength = lengths[index];
    if (distance <= segmentLength || index === lengths.length - 1) {
      const ratio = segmentLength === 0 ? 0 : distance / segmentLength;
      return {
        x: interpolateNumber(path[index].x, path[index + 1].x, ratio),
        y: interpolateNumber(path[index].y, path[index + 1].y, ratio),
      };
    }
    distance -= segmentLength;
  }
  return path[path.length - 1];
}

export class FrameAnimationRegistry {
  private readonly specifications: AnimationSpec[];

  constructor(input: unknown, private readonly sceneDurationFrames: number) {
    this.specifications = validateAnimationSpec(input, sceneDurationFrames);
  }

  stateAtFrame(frame: number): AnimationFrameState {
    if (!Number.isInteger(frame)) throw new TypeError('Frame must be an integer');
    const currentFrame = Math.max(0, Math.min(this.sceneDurationFrames - 1, frame));
    const state: AnimationFrameState = {
      x: null,
      y: null,
      scale: 1,
      rotate: 0,
      opacity: 1,
      reveal: 1,
      draw: 1,
      pulse: 0,
    };

    for (const specification of this.specifications) {
      const lastFrame = specification.startFrame + specification.durationFrames - 1;
      const rawProgress = specification.durationFrames === 1
        ? 1
        : Math.max(0, Math.min(1, (currentFrame - specification.startFrame) / (specification.durationFrames - 1)));
      const progress = ease(rawProgress, specification.easing);

      switch (specification.action) {
        case 'move': {
          const x = interpolateNumber(specification.fromValue.x, specification.toValue.x, progress);
          const y = interpolateNumber(specification.fromValue.y, specification.toValue.y, progress);
          state.x = x;
          state.y = y;
          break;
        }
        case 'followPath': {
          const position = interpolatePath(specification.path, progress);
          state.x = position.x;
          state.y = position.y;
          break;
        }
        case 'scale':
          state.scale *= interpolateNumber(specification.fromValue, specification.toValue, progress);
          break;
        case 'rotate':
          state.rotate += interpolateNumber(specification.fromValue, specification.toValue, progress);
          break;
        case 'fade':
          state.opacity *= interpolateNumber(specification.fromValue, specification.toValue, progress);
          break;
        case 'reveal':
          state.reveal *= interpolateNumber(specification.fromValue, specification.toValue, progress);
          break;
        case 'draw':
          state.draw *= interpolateNumber(specification.fromValue, specification.toValue, progress);
          break;
        case 'pulse': {
          const pulseProgress = specification.loop && currentFrame <= lastFrame
            ? Math.abs(Math.sin(rawProgress * Math.PI * 2))
            : Math.sin(rawProgress * Math.PI);
          state.pulse = Math.max(
            state.pulse,
            interpolateNumber(specification.fromValue, specification.toValue, pulseProgress),
          );
          break;
        }
      }
    }

    return state;
  }
}
