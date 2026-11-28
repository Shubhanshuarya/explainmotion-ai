import type { AnimationInstruction, Scene } from './types';

export type AnimationTarget = {
  animate: (frames: Keyframe[], options: KeyframeAnimationOptions) => Animation;
  style: { strokeDasharray: string };
  getTotalLength?: () => number;
};

export type AnimationTrack = {
  targetId: string;
  instruction: AnimationInstruction;
  order: number;
};

export function getSceneTransition(scene: Scene): AnimationInstruction {
  if (scene.transition.type === 'fade-in' || scene.transition.type === 'slide-in') {
    return scene.transition;
  }
  return {
    type: 'fade-in',
    duration: 400,
    delay: 0,
    direction: 'up',
    distance: 0,
    loop: false,
  };
}

function tracksFor(
  targetId: string,
  instructions: AnimationInstruction[],
  order: number,
): AnimationTrack[] {
  return instructions.map((instruction, index) => ({
    targetId,
    instruction,
    order: order + index,
  }));
}

export function createAnimationTimeline(scene: Scene): AnimationTrack[] {
  let order = 0;
  const tracks: AnimationTrack[] = [];
  const append = (targetId: string, instructions: AnimationInstruction[]) => {
    tracks.push(...tracksFor(targetId, instructions, order));
    order += instructions.length;
  };

  append(`scene:${scene.id}`, [scene.transition]);
  if (scene.visualAsset) append(`asset:${scene.visualAsset.assetId}`, scene.visualAsset.animations);
  scene.elements.forEach((element) => append(`element:${element.id}`, element.animations));
  scene.connections.forEach((connection) => append(`connection:${connection.id}`, connection.animations));
  scene.annotations.forEach((annotation) => append(`annotation:${annotation.id}`, annotation.animations));

  return tracks.sort((a, b) => (
    a.instruction.delay - b.instruction.delay || a.order - b.order
  ));
}

export function getSceneAnimationDuration(scene: Scene): number {
  return createAnimationTimeline(scene)
    .filter(({ instruction }) => !instruction.loop)
    .reduce(
      (duration, { instruction }) => Math.max(duration, instruction.delay + instruction.duration),
      0,
    );
}

export function getTimelineProgress(instruction: AnimationInstruction, elapsedMilliseconds: number): number {
  if (elapsedMilliseconds < instruction.delay) return 0;
  if (instruction.duration === 0) return 1;
  const elapsed = elapsedMilliseconds - instruction.delay;
  return instruction.loop
    ? (elapsed % instruction.duration) / instruction.duration
    : Math.min(1, elapsed / instruction.duration);
}

export function getAnimationFrames(
  target: AnimationTarget,
  instruction: AnimationInstruction,
): Keyframe[] | null {
  const { direction, distance, type } = instruction;
  const offsets = {
    left: [-distance, 0],
    right: [distance, 0],
    up: [0, -distance],
    down: [0, distance],
  } as const;
  const [x, y] = offsets[direction];
  const offsetTransform = `translate3d(${x}px, ${y}px, 0)`;

  switch (type) {
    case 'fade-in':
      return [{ opacity: 0 }, { opacity: 1 }];
    case 'fade-out':
      return [{ opacity: 1 }, { opacity: 0 }];
    case 'slide-in':
      return [{ opacity: 0, transform: offsetTransform }, { opacity: 1, transform: 'translate3d(0, 0, 0)' }];
    case 'slide-out':
      return [{ opacity: 1, transform: 'translate3d(0, 0, 0)' }, { opacity: 0, transform: offsetTransform }];
    case 'scale-in':
      return [{ opacity: 0, transform: 'scale(0.72)' }, { opacity: 1, transform: 'scale(1)' }];
    case 'zoom-in':
      return [{ opacity: 0, transform: 'scale(0.2)' }, { opacity: 1, transform: 'scale(1)' }];
    case 'zoom-out':
      return [{ opacity: 1, transform: 'scale(1)' }, { opacity: 0, transform: 'scale(1.8)' }];
    case 'character-move':
      return [
        { transform: `${offsetTransform} rotate(-3deg)` },
        { transform: 'translate3d(0, 0, 0) rotate(0deg)' },
      ];
    case 'arrow-move':
      return [{ transform: offsetTransform }, { transform: 'translate3d(0, 0, 0)' }];
    case 'path-draw': {
      if (!target.getTotalLength) return null;
      const length = target.getTotalLength();
      target.style.strokeDasharray = `${length}`;
      return [{ strokeDashoffset: length }, { strokeDashoffset: 0 }];
    }
    case 'highlight':
      return [{ filter: 'brightness(1)' }, { filter: 'brightness(1.7)' }, { filter: 'brightness(1)' }];
    case 'emphasis':
      return [{ transform: 'scale(1)' }, { transform: 'scale(1.08)' }, { transform: 'scale(1)' }];
    case 'pulse':
      return [
        { boxShadow: '0 8px 18px rgba(9, 28, 23, .44), inset 0 1px rgba(255, 255, 255, .09)' },
        { boxShadow: '0 8px 18px rgba(9, 28, 23, .44), 0 0 14px 3px rgba(197, 242, 158, .62), inset 0 1px rgba(255, 255, 255, .09)' },
        { boxShadow: '0 8px 18px rgba(9, 28, 23, .44), inset 0 1px rgba(255, 255, 255, .09)' },
      ];
    case 'flow': {
      if (!target.getTotalLength) return null;
      const length = target.getTotalLength();
      target.style.strokeDasharray = '3 10';
      return [
        { opacity: 0, strokeDashoffset: 0, offset: 0 },
        { opacity: 1, strokeDashoffset: -5, offset: 0.2 },
        { opacity: 1, strokeDashoffset: -14, offset: 0.85 },
        { opacity: 0, strokeDashoffset: -length, offset: 1 },
      ];
    }
    case 'bounce':
      return [
        { transform: 'translate3d(0, 0, 0)', offset: 0 },
        { transform: 'translate3d(0, -12px, 0)', offset: 0.45 },
        { transform: 'translate3d(0, 0, 0)', offset: 1 },
      ];
    case 'float':
      return [
        { transform: 'translate3d(0, 4px, 0)' },
        { transform: 'translate3d(0, -6px, 0)' },
        { transform: 'translate3d(0, 4px, 0)' },
      ];
    case 'reveal':
      return [
        { opacity: 0, clipPath: 'inset(0 100% 0 0)' },
        { opacity: 1, clipPath: 'inset(0 0 0 0)' },
      ];
    case 'rotate':
      return [
        { transform: 'rotate(0deg)' },
        { transform: 'rotate(360deg)' },
      ];
    case 'follow-path':
      return [
        { offsetDistance: '0%' },
        { offsetDistance: '100%' },
      ];
  }
}

export class AnimationRegistry {
  private animations: Animation[] = [];
  private timedAnimations: Animation[] = [];
  private readonly originalDasharray: string;
  private readonly target: AnimationTarget;
  private readonly instructions: AnimationInstruction[];
  private readonly reducedMotion: boolean;

  constructor(
    target: AnimationTarget,
    instructions: AnimationInstruction[],
    reducedMotion: boolean,
  ) {
    this.target = target;
    this.instructions = instructions;
    this.reducedMotion = reducedMotion;
    this.originalDasharray = target.style.strokeDasharray;
  }

  play(): void {
    if (this.reducedMotion) return;
    if (this.animations.length === 0) {
      this.animations = this.instructions.flatMap((instruction) => {
        const frames = getAnimationFrames(this.target, instruction);
        if (!frames) return [];
        const animation = this.target.animate(frames, {
          duration: instruction.duration,
          delay: instruction.delay,
          iterations: instruction.loop ? Infinity : 1,
          easing: 'ease-out',
          fill: 'both',
        });
        animation.pause();
        this.timedAnimations.push(animation);
        return [animation];
      });
    }
    this.animations.forEach((animation) => animation.play());
  }

  seek(elapsedMilliseconds: number): void {
    this.timedAnimations.forEach((animation) => {
      animation.currentTime = Math.max(0, elapsedMilliseconds);
    });
  }

  pause(): void {
    this.animations.forEach((animation) => animation.pause());
  }

  dispose(): void {
    this.animations.forEach((animation) => animation.cancel());
    this.animations = [];
    this.timedAnimations = [];
    this.target.style.strokeDasharray = this.originalDasharray;
  }
}

export class SceneTransitionManager {
  private sceneId: string | null = null;
  private cleanups = new Set<() => void>();

  register(cleanup: () => void): () => void {
    this.cleanups.add(cleanup);
    return () => this.cleanups.delete(cleanup);
  }

  reset(): void {
    this.cleanups.forEach((cleanup) => cleanup());
    this.cleanups.clear();
  }

  transition(sceneId: string): boolean {
    if (this.sceneId === sceneId) return false;
    if (this.sceneId !== null) this.reset();
    this.sceneId = sceneId;
    return true;
  }

  dispose(): void {
    this.reset();
    this.sceneId = null;
  }
}
