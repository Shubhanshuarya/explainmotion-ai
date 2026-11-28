import { expect, test } from 'vitest';
import { clientServerTestStoryboard } from '../src/clientServerTestComposition';
import {
  buildFrameTimeline,
  durationToFrames,
  getSceneRequiredDurationFrames,
  PROJECT_FPS,
  secondsToFrames,
  validateFrameTimeline,
} from '../src/frameTimeline';
import type { Scene, Storyboard } from '../src/types';

function sceneWithId(id: string, duration: number): Scene {
  const template = clientServerTestStoryboard.scenes[0];
  return {
    ...template,
    id,
    order: 1,
    duration,
    elements: [],
    connections: [],
    transition: { ...template.transition, duration: 0, delay: 0 },
    narrationAudio: {
      sceneId: id,
      narrationText: 'A request arrives. The system responds.',
      voiceId: 'marin',
      assetId: `audio-${id}`,
      audioAssetUrl: `/audio/${id}.wav`,
      audioDuration: 3,
      wordTimestamps: [
        { word: 'request', startTime: 0, endTime: 0.5 },
        { word: 'arrives.', startTime: 0.5, endTime: 1 },
      ],
      generationStatus: 'ready',
      generationError: null,
    },
    subtitles: [
      { text: 'A request arrives.', startTime: 0, endTime: 1 },
      { text: 'The system responds.', startTime: 1, endTime: 3 },
    ],
  };
}

function storyboard(...scenes: Scene[]): Storyboard {
  return { ...clientServerTestStoryboard, scenes };
}

test('converts elapsed times to the project frame grid', () => {
  expect(PROJECT_FPS).toBe(24);
  expect(secondsToFrames(0.125)).toBe(3);
  expect(secondsToFrames(1)).toBe(24);
  expect(durationToFrames(0.101)).toBe(3);
  expect(() => secondsToFrames(-1)).toThrow(/non-negative/);
});

test('builds contiguous scene, audio, word, and sentence frame tracks', () => {
  const first = sceneWithId('scene-1', 2);
  const second = sceneWithId('scene-2', 4);
  const timeline = buildFrameTimeline(storyboard(first, second));

  expect(timeline.scenes.map(({ startFrame, endFrame }) => [startFrame, endFrame])).toEqual([
    [0, 72],
    [72, 168],
  ]);
  expect(timeline.durationFrames).toBe(168);
  expect(validateFrameTimeline(timeline).valid).toBe(true);
  expect(getSceneRequiredDurationFrames(first)).toBe(72);

  const words = timeline.narration.filter((segment) => (
    segment.sceneId === 'scene-1' && segment.kind === 'word'
  ));
  const sentences = timeline.narration.filter((segment) => (
    segment.sceneId === 'scene-1' && segment.kind === 'sentence'
  ));
  expect(words[0]).toMatchObject({ startFrame: 0, endFrame: 12 });
  expect(sentences[0].endFrame).toBe(sentences[1].startFrame);
});

test('includes object-level visual animation events in the master timeline', () => {
  const timeline = buildFrameTimeline(clientServerTestStoryboard);

  expect(timeline.visualEvents.some((event) => event.targetId === 'element:request-packet')).toBe(true);
});

test('duration edits shift later scenes without changing scene-local narration timing', () => {
  const first = sceneWithId('scene-1', 2);
  const second = sceneWithId('scene-2', 4);
  const timelineBefore = buildFrameTimeline(storyboard(first, second));
  const localStartBefore = timelineBefore.narration.find(
    (segment) => segment.sceneId === 'scene-1' && segment.kind === 'word',
  )!.localStartFrame;

  first.duration = 5;
  const timelineAfter = buildFrameTimeline(storyboard(first, second));
  const localStartAfter = timelineAfter.narration.find(
    (segment) => segment.sceneId === 'scene-1' && segment.kind === 'word',
  )!.localStartFrame;

  expect(timelineAfter.scenes[1].startFrame).toBe(120);
  expect(localStartAfter).toBe(localStartBefore);
  expect(first.narrationAudio?.wordTimestamps?.[0].startTime).toBe(0);
});

test('validates overlapping narration cues and audio bounds', () => {
  const scene = sceneWithId('scene-1', 2);
  scene.subtitles = [
    { text: 'First', startTime: 0, endTime: 1.2 },
    { text: 'Second', startTime: 1, endTime: 3.2 },
  ];

  const report = validateFrameTimeline(buildFrameTimeline(storyboard(scene)));

  expect(report.valid).toBe(false);
  expect(report.issues).toContain('scene-1:sentence narration segments overlap.');
  expect(report.issues).toContain('scene-1:sentence timing falls outside generated audio.');
});
