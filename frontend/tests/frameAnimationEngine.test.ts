import { expect, test } from 'vitest';
import { FrameAnimationRegistry, validateAnimationSpec } from '../src/frameAnimationEngine';
import { clientServerTestStoryboard } from '../src/clientServerTestComposition';
import type { AnimationSpec } from '../src/types';

const duration = 120;

test('calculates explicit move frames and clamps values at animation boundaries', () => {
  const registry = new FrameAnimationRegistry([{
    action: 'move',
    startFrame: 10,
    durationFrames: 5,
    fromValue: { x: 10, y: 20 },
    toValue: { x: 50, y: 60 },
  } satisfies AnimationSpec], duration);

  expect(registry.stateAtFrame(9)).toMatchObject({ x: 10, y: 20 });
  expect(registry.stateAtFrame(12)).toMatchObject({ x: 30, y: 40 });
  expect(registry.stateAtFrame(14)).toMatchObject({ x: 50, y: 60 });
  expect(registry.stateAtFrame(duration)).toMatchObject({ x: 50, y: 60 });
});

test('composes overlapping actions on independent object properties', () => {
  const registry = new FrameAnimationRegistry([
    {
      action: 'move',
      startFrame: 0,
      durationFrames: 5,
      fromValue: { x: 0, y: 50 },
      toValue: { x: 100, y: 50 },
    },
    {
      action: 'scale',
      startFrame: 2,
      durationFrames: 3,
      fromValue: 1,
      toValue: 2,
    },
    {
      action: 'fade',
      startFrame: 2,
      durationFrames: 3,
      fromValue: 0,
      toValue: 1,
    },
  ] satisfies AnimationSpec[], duration);

  expect(registry.stateAtFrame(3)).toMatchObject({
    x: 75,
    y: 50,
    scale: 1.5,
    opacity: 0.5,
  });
});

test('follows a polyline and animates draw, reveal, rotate, and pulse values', () => {
  const registry = new FrameAnimationRegistry([
    {
      action: 'followPath',
      startFrame: 0,
      durationFrames: 5,
      path: [{ x: 0, y: 0 }, { x: 50, y: 0 }, { x: 50, y: 50 }],
    },
    { action: 'rotate', startFrame: 0, durationFrames: 5, fromValue: 0, toValue: 180 },
    { action: 'reveal', startFrame: 0, durationFrames: 5, fromValue: 0, toValue: 1 },
    { action: 'draw', startFrame: 0, durationFrames: 5, fromValue: 0, toValue: 1 },
    { action: 'pulse', startFrame: 0, durationFrames: 5, fromValue: 0, toValue: 1 },
  ] satisfies AnimationSpec[], duration);

  expect(registry.stateAtFrame(2)).toMatchObject({
    x: 50,
    y: 0,
    rotate: 90,
    reveal: 0.5,
    draw: 0.5,
    pulse: 1,
  });
});

test('rejects unknown actions, malformed paths, and animations outside the scene', () => {
  expect(() => validateAnimationSpec([{
    action: 'execute',
    startFrame: 0,
    durationFrames: 10,
  }], duration)).toThrow(/unsupported action/i);
  expect(() => validateAnimationSpec([{
    action: 'followPath',
    startFrame: 0,
    durationFrames: 10,
    path: [{ x: 0, y: 0 }],
  }], duration)).toThrow(/at least two/i);
  expect(() => validateAnimationSpec([{
    action: 'fade',
    startFrame: 110,
    durationFrames: 11,
    fromValue: 0,
    toValue: 1,
  }], duration)).toThrow(/frame range/i);
  expect(() => validateAnimationSpec([{
    action: 'fade',
    startFrame: 0,
    durationFrames: 10,
    fromValue: 0,
    toValue: 1,
    onComplete: 'run code',
  }], duration)).toThrow(/unsupported animation field/i);
  expect(() => validateAnimationSpec([{
    action: 'move',
    startFrame: 0,
    durationFrames: 10,
    fromValue: { x: -1, y: 50 },
    toValue: { x: 100, y: 50 },
  }], duration)).toThrow(/canvas positions/i);
});

test('test composition moves a request to the server and a response back', () => {
  const scene = clientServerTestStoryboard.scenes[0];
  const request = scene.elements.find((element) => element.id === 'request-packet')!;
  const response = scene.elements.find((element) => element.id === 'response-packet')!;
  const server = scene.elements.find((element) => element.id === 'server')!;

  const requestAtArrival = new FrameAnimationRegistry(request.animationSpec, 144).stateAtFrame(47);
  const serverHighlight = new FrameAnimationRegistry(server.animationSpec, 144).stateAtFrame(48);
  const responseAtArrival = new FrameAnimationRegistry(response.animationSpec, 144).stateAtFrame(113);

  expect(requestAtArrival).toMatchObject({ x: 70, y: 48, opacity: 1 });
  expect(serverHighlight.pulse).toBeGreaterThan(0.9);
  expect(responseAtArrival).toMatchObject({ x: 30, y: 68, opacity: 1 });
});
