import { expect, test } from 'vitest';
import {
  AnimationRegistry,
  createAnimationTimeline,
  getAnimationFrames,
  getSceneAnimationDuration,
  getSceneTransition,
  getTimelineProgress,
  SceneTransitionManager,
  type AnimationTarget,
} from '../src/animationEngine.ts';
import type { AnimationInstruction, Scene } from '../src/types.ts';

function instruction(
  type: AnimationInstruction['type'],
  delay = 0,
  duration = 500,
  loop = false,
): AnimationInstruction {
  return { type, delay, duration, loop, direction: 'right', distance: 20 };
}

function sceneFixture(): Scene {
  return {
    id: 'scene-1',
    order: 1,
    title: 'Example',
    narration: 'Example narration',
    visualPrompt: 'Example visual',
    visualType: 'process-flow',
    duration: 2,
    animation: 'fade-in',
    transition: instruction('fade-in', 0, 400),
    elements: [{
      id: 'first',
      type: 'service',
      label: 'First',
      role: 'service',
      animations: [instruction('slide-in', 150, 300)],
    }],
    connections: [{
      id: 'edge',
      sourceId: 'first',
      targetId: 'first',
      label: 'packet',
      animations: [instruction('flow', 250, 600, true)],
    }],
    annotations: [{
      id: 'note',
      text: 'Note',
      position: { x: 50, y: 50 },
      kind: 'note',
      animations: [instruction('highlight', 700, 200)],
    }],
    visualAsset: null,
    imageGenerationStatus: 'disabled',
    imageGenerationError: null,
  };
}

function mockAnimation() {
  let playCount = 0;
  let pauseCount = 0;
  let cancelCount = 0;
  let currentTime = 240;
  const animation = {
    get currentTime() { return currentTime; },
    set currentTime(value: number | null) { currentTime = value ?? 0; },
    play() { playCount += 1; },
    pause() { pauseCount += 1; },
    cancel() { cancelCount += 1; },
  } as unknown as Animation;
  return {
    animation,
    get playCount() { return playCount; },
    get pauseCount() { return pauseCount; },
    get cancelCount() { return cancelCount; },
  };
}

test('builds a stable, JSON-driven timeline including sequential delays', () => {
  const timeline = createAnimationTimeline(sceneFixture());
  expect(timeline.map(({ targetId }) => targetId)).toEqual([
    'scene:scene-1',
    'element:first',
    'connection:edge',
    'annotation:note',
  ]);
  expect(timeline.map(({ instruction: item }) => item.delay)).toEqual([0, 150, 250, 700]);
  expect(getSceneAnimationDuration(sceneFixture())).toBe(900);
});

test('scene transitions never leave the full canvas hidden', () => {
  const scene = sceneFixture();
  scene.transition = instruction('fade-out', 0, 1);

  expect(getSceneTransition(scene)).toEqual({
    type: 'fade-in',
    duration: 400,
    delay: 0,
    direction: 'up',
    distance: 0,
    loop: false,
  });
  scene.transition = instruction('slide-in');
  expect(getSceneTransition(scene)).toBe(scene.transition);
});

test('maps visual animation types to Web Animations API keyframes', () => {
  const target: AnimationTarget = {
    style: { strokeDasharray: '' },
    animate: () => mockAnimation().animation,
  };
  expect(getAnimationFrames(target, instruction('fade-in'))).toEqual([{ opacity: 0 }, { opacity: 1 }]);
  expect(getAnimationFrames(target, instruction('zoom-in'))?.[0]).toEqual({
    opacity: 0,
    transform: 'scale(0.2)',
  });
  expect(String(getAnimationFrames(target, instruction('character-move'))?.[0].transform)).toMatch(/translate3d/);
  expect(getAnimationFrames(target, instruction('path-draw'))).toBeNull();

  const pathTarget: AnimationTarget = {
    ...target,
    getTotalLength: () => 120,
  };
  expect(getAnimationFrames(pathTarget, instruction('path-draw'))).toEqual([
    { strokeDashoffset: 120 },
    { strokeDashoffset: 0 },
  ]);
  expect(pathTarget.style.strokeDasharray).toBe('120');
});

test('animation registry pauses, resumes without replacement, and restores SVG styles on cleanup', () => {
  const mock = mockAnimation();
  const target: AnimationTarget = {
    style: { strokeDasharray: 'original' },
    getTotalLength: () => 80,
    animate: () => mock.animation,
  };
  const registry = new AnimationRegistry(target, [instruction('path-draw')], false);

  registry.play();
  registry.pause();
  registry.play();

  expect(mock.playCount).toBe(2);
  expect(mock.pauseCount).toBe(2);
  expect(mock.animation.currentTime).toBe(240);
  registry.dispose();
  expect(mock.cancelCount).toBe(1);
  expect(target.style.strokeDasharray).toBe('original');
});

test('animation registry seeks to the playback timeline', () => {
  const mock = mockAnimation();
  const target: AnimationTarget = {
    style: { strokeDasharray: '' },
    animate: () => mock.animation,
  };
  const registry = new AnimationRegistry(target, [instruction('slide-in', 200, 500)], false);

  registry.play();
  registry.seek(650);

  expect(mock.animation.currentTime).toBe(650);
  registry.dispose();
});

test('reduced motion prevents Web Animations API instances from being created', () => {
  let created = 0;
  const registry = new AnimationRegistry({
    style: { strokeDasharray: '' },
    animate: () => {
      created += 1;
      return mockAnimation().animation;
    },
  }, [instruction('fade-in')], true);

  registry.play();
  expect(created).toBe(0);
});

test('timeline progress supports delayed, completed, and looping data packets', () => {
  const packet = instruction('flow', 200, 400, true);
  expect(getTimelineProgress(packet, 100)).toBe(0);
  expect(getTimelineProgress(packet, 400)).toBe(0.5);
  expect(getTimelineProgress(packet, 700)).toBe(0.25);
  expect(getTimelineProgress(instruction('fade-in', 0, 100), 200)).toBe(1);
});

test('scene transitions cancel registered animations once and ignore the current scene', () => {
  const manager = new SceneTransitionManager();
  let cleaned = 0;
  manager.register(() => { cleaned += 1; });

  expect(manager.transition('scene-1')).toBe(true);
  expect(cleaned).toBe(0);
  manager.register(() => { cleaned += 1; });
  expect(manager.transition('scene-1')).toBe(false);
  expect(manager.transition('scene-2')).toBe(true);
  expect(cleaned).toBe(2);

  manager.register(() => { cleaned += 1; });
  manager.dispose();
  expect(cleaned).toBe(3);
});
