import type {
  AnimationInstruction,
  AnimationSpec,
  Scene,
  Storyboard,
} from './types';

export const PROJECT_FPS = 24;

export type FrameRange = {
  startFrame: number;
  endFrame: number;
  durationFrames: number;
};

export type FrameTimelineScene = FrameRange & { sceneId: string };
export type FrameNarrationSegment = FrameRange & {
  sceneId: string;
  kind: 'audio' | 'word' | 'sentence';
  targetId: string;
  text?: string;
  localStartFrame: number;
  localEndFrame: number;
};
export type FrameVisualEvent = FrameRange & {
  sceneId: string;
  targetId: string;
  effect: string;
};
export type FrameTimeline = {
  fps: number;
  durationFrames: number;
  scenes: FrameTimelineScene[];
  narration: FrameNarrationSegment[];
  visualEvents: FrameVisualEvent[];
};

export function secondsToFrames(seconds: number, fps = PROJECT_FPS) {
  if (!Number.isFinite(seconds) || seconds < 0) {
    throw new RangeError('Timeline seconds must be a finite non-negative value.');
  }
  if (!Number.isInteger(fps) || fps <= 0) {
    throw new RangeError('Timeline FPS must be a positive integer.');
  }
  return Math.floor(seconds * fps + 0.5);
}

export function durationToFrames(seconds: number, fps = PROJECT_FPS) {
  if (!Number.isFinite(seconds) || seconds < 0) {
    throw new RangeError('Timeline duration must be a finite non-negative value.');
  }
  if (!Number.isInteger(fps) || fps <= 0) {
    throw new RangeError('Timeline FPS must be a positive integer.');
  }
  return Math.ceil(seconds * fps);
}

function frameInterval(startSeconds: number, endSeconds: number, fps: number) {
  const startFrame = secondsToFrames(startSeconds, fps);
  let endFrame = secondsToFrames(endSeconds, fps);
  if (endSeconds > startSeconds) endFrame = Math.max(startFrame + 1, endFrame);
  return { startFrame, endFrame, durationFrames: endFrame - startFrame };
}

function instructionFrames(instruction: AnimationInstruction, fps: number) {
  const startFrame = secondsToFrames(instruction.delay / 1000, fps);
  const durationFrames = Math.max(1, secondsToFrames(instruction.duration / 1000, fps));
  return { startFrame, endFrame: startFrame + durationFrames };
}

function sceneAnimations(scene: Scene) {
  const result: { targetId: string; specs: AnimationSpec[]; instructions: AnimationInstruction[] }[] = [];
  for (const element of scene.elements) {
    result.push({
      targetId: `element:${element.id}`,
      specs: element.animationSpec || [],
      instructions: element.animations,
    });
  }
  for (const connection of scene.connections) {
    result.push({
      targetId: `connection:${connection.id}`,
      specs: connection.animationSpec || [],
      instructions: connection.animations,
    });
  }
  return result;
}

function visualEventsForScene(
  scene: Scene,
  sceneStart: number,
  sceneEnd: number,
  fps: number,
): FrameVisualEvent[] {
  const events: FrameVisualEvent[] = [];
  for (const track of sceneAnimations(scene)) {
    if (track.specs.length) {
      for (const spec of track.specs) {
        const startFrame = sceneStart + spec.startFrame;
        const endFrame = Math.min(sceneEnd, startFrame + spec.durationFrames);
        if (endFrame > startFrame) {
          events.push({
            sceneId: scene.id,
            targetId: track.targetId,
            effect: spec.action,
            startFrame,
            endFrame,
            durationFrames: endFrame - startFrame,
          });
        }
      }
    } else {
      for (const instruction of track.instructions) {
        const { startFrame, endFrame } = instructionFrames(instruction, fps);
        const absoluteStart = sceneStart + startFrame;
        const absoluteEnd = Math.min(sceneEnd, sceneStart + endFrame);
        if (absoluteStart < sceneEnd && absoluteEnd > absoluteStart) {
          events.push({
            sceneId: scene.id,
            targetId: track.targetId,
            effect: instruction.type,
            startFrame: absoluteStart,
            endFrame: absoluteEnd,
            durationFrames: absoluteEnd - absoluteStart,
          });
        }
      }
    }
  }

  const transition = instructionFrames(scene.transition, fps);
  const transitionEnd = Math.min(sceneEnd, sceneStart + transition.endFrame);
  if (sceneStart + transition.startFrame < transitionEnd) {
    events.push({
      sceneId: scene.id,
      targetId: `scene:${scene.id}`,
      effect: scene.transition.type,
      startFrame: sceneStart + transition.startFrame,
      endFrame: transitionEnd,
      durationFrames: transitionEnd - sceneStart - transition.startFrame,
    });
  }

  if (scene.camera?.effect && scene.camera.effect !== 'none' && scene.camera.endTime != null) {
    const range = frameInterval(scene.camera.startTime, scene.camera.endTime, fps);
    const startFrame = sceneStart + range.startFrame;
    const endFrame = Math.min(sceneEnd, sceneStart + range.endFrame);
    if (endFrame > startFrame) {
      events.push({
        sceneId: scene.id,
        targetId: `camera:${scene.id}`,
        effect: scene.camera.effect,
        startFrame,
        endFrame,
        durationFrames: endFrame - startFrame,
      });
    }
  }
  const character = scene.characterAnimation;
  if (
    character
    && (character.gesture !== 'none' || character.expression !== 'neutral' || character.lipSync)
  ) {
    const endTime = character.endTime ?? (sceneEnd - sceneStart) / fps;
    const range = frameInterval(character.startTime, endTime, fps);
    const startFrame = sceneStart + range.startFrame;
    const endFrame = Math.min(sceneEnd, sceneStart + range.endFrame);
    if (endFrame > startFrame) {
      events.push({
        sceneId: scene.id,
        targetId: `character:${scene.id}`,
        effect: `gesture:${character.gesture}`,
        startFrame,
        endFrame,
        durationFrames: endFrame - startFrame,
      });
    }
  }
  if (character?.lipSync) {
    for (const [index, viseme] of character.visemes.entries()) {
      const range = frameInterval(viseme.startTime, viseme.endTime, fps);
      const startFrame = sceneStart + range.startFrame;
      const endFrame = Math.min(sceneEnd, sceneStart + range.endFrame);
      if (endFrame > startFrame) {
        events.push({
          sceneId: scene.id,
          targetId: `character:${scene.id}:viseme:${index}`,
          effect: `viseme:${viseme.viseme}`,
          startFrame,
          endFrame,
          durationFrames: endFrame - startFrame,
        });
      }
    }
  }
  return events;
}

export function getSceneRequiredDurationFrames(scene: Scene, fps = PROJECT_FPS) {
  const endFrames = [
    instructionFrames(scene.transition, fps).endFrame,
  ];
  const audio = scene.narrationAudio;
  if (audio?.generationStatus === 'ready' && audio.audioAssetUrl) {
    endFrames.push(durationToFrames(audio.audioDuration, fps));
  }
  for (const track of sceneAnimations(scene)) {
    if (track.specs.length) {
      endFrames.push(...track.specs.map((spec) => spec.startFrame + spec.durationFrames));
    } else {
      endFrames.push(...track.instructions
        .filter((instruction) => !instruction.loop)
        .map((instruction) => instructionFrames(instruction, fps).endFrame));
    }
  }
  if (scene.camera?.effect && scene.camera.effect !== 'none' && scene.camera.endTime != null) {
    endFrames.push(secondsToFrames(scene.camera.endTime, fps));
  }
  if (scene.characterAnimation?.endTime != null) {
    endFrames.push(secondsToFrames(scene.characterAnimation.endTime, fps));
  }
  endFrames.push(...(scene.characterAnimation?.visemes || []).map(({ endTime }) => (
    secondsToFrames(endTime, fps)
  )));
  return Math.max(0, ...endFrames);
}

export function getSceneDurationFrames(
  scene: Scene,
  fps = PROJECT_FPS,
  additionalDurationSeconds = 0,
) {
  return Math.max(
    1,
    durationToFrames(scene.duration, fps),
    durationToFrames(additionalDurationSeconds, fps),
    getSceneRequiredDurationFrames(scene, fps),
  );
}

export function buildFrameTimeline(
  storyboard: Storyboard,
  options: {
    fps?: number;
    additionalDurationByScene?: Record<string, number>;
  } = {},
): FrameTimeline {
  const fps = options.fps ?? PROJECT_FPS;
  if (fps !== PROJECT_FPS) {
    throw new RangeError(`Master timeline FPS is fixed at ${PROJECT_FPS}.`);
  }
  const scenes: FrameTimelineScene[] = [];
  const narration: FrameNarrationSegment[] = [];
  const visualEvents: FrameVisualEvent[] = [];
  let cursor = 0;

  for (const scene of storyboard.scenes) {
    const durationFrames = getSceneDurationFrames(
      scene,
      fps,
      options.additionalDurationByScene?.[scene.id] || 0,
    );
    const range = {
      sceneId: scene.id,
      startFrame: cursor,
      endFrame: cursor + durationFrames,
      durationFrames,
    };
    scenes.push(range);

    const audio = scene.narrationAudio;
    if (audio?.generationStatus === 'ready' && audio.audioAssetUrl && audio.audioDuration > 0) {
      const localEnd = durationToFrames(audio.audioDuration, fps);
      narration.push({
        ...range,
        kind: 'audio',
        targetId: `audio:${audio.assetId || scene.id}`,
        startFrame: cursor,
        endFrame: cursor + localEnd,
        durationFrames: localEnd,
        localStartFrame: 0,
        localEndFrame: localEnd,
      });
      for (const [index, word] of (audio.wordTimestamps || []).entries()) {
        const local = frameInterval(word.startTime, word.endTime, fps);
        narration.push({
          sceneId: scene.id,
          kind: 'word',
          targetId: `word:${scene.id}:${index}`,
          text: word.word,
          startFrame: cursor + local.startFrame,
          endFrame: cursor + local.endFrame,
          durationFrames: local.durationFrames,
          localStartFrame: local.startFrame,
          localEndFrame: local.endFrame,
        });
      }
    }

    for (const [index, subtitle] of (scene.subtitles || []).entries()) {
      const local = frameInterval(subtitle.startTime, subtitle.endTime, fps);
      narration.push({
        sceneId: scene.id,
        kind: 'sentence',
        targetId: `subtitle:${scene.id}:${index}`,
        text: subtitle.text,
        startFrame: cursor + local.startFrame,
        endFrame: cursor + local.endFrame,
        durationFrames: local.durationFrames,
        localStartFrame: local.startFrame,
        localEndFrame: local.endFrame,
      });
    }

    visualEvents.push(...visualEventsForScene(scene, cursor, range.endFrame, fps));
    cursor = range.endFrame;
  }

  return { fps, durationFrames: cursor, scenes, narration, visualEvents };
}

export function validateFrameTimeline(timeline: FrameTimeline) {
  const issues: string[] = [];
  let cursor = 0;
  const sceneRanges = new Map(timeline.scenes.map((scene) => [scene.sceneId, scene]));
  for (const scene of timeline.scenes) {
    if (
      scene.startFrame !== cursor
      || scene.durationFrames <= 0
      || scene.endFrame - scene.startFrame !== scene.durationFrames
    ) {
      issues.push(`Scene ${scene.sceneId} boundaries are not contiguous.`);
    }
    cursor = scene.endFrame;
  }
  if (cursor !== timeline.durationFrames) issues.push('Master duration does not match the final scene.');

  for (const event of timeline.visualEvents) {
    const scene = sceneRanges.get(event.sceneId);
    if (
      !scene
      || event.startFrame < scene.startFrame
      || event.endFrame > scene.endFrame
      || event.endFrame <= event.startFrame
    ) {
      issues.push(`Visual event ${event.targetId} falls outside its scene.`);
    }
  }
  const groupedSegments = new Map<string, FrameNarrationSegment[]>();
  const audioRanges = new Map<string, FrameNarrationSegment>();
  for (const segment of timeline.narration) {
    const scene = sceneRanges.get(segment.sceneId);
    if (
      !scene
      || segment.startFrame < scene.startFrame
      || segment.endFrame > scene.endFrame
      || segment.endFrame <= segment.startFrame
    ) {
      issues.push(`Narration segment ${segment.targetId} falls outside its scene.`);
    }
    if (segment.kind === 'audio') {
      audioRanges.set(segment.sceneId, segment);
    } else {
      const key = `${segment.sceneId}:${segment.kind}`;
      groupedSegments.set(key, [...(groupedSegments.get(key) || []), segment]);
    }
  }
  for (const [key, segments] of groupedSegments) {
    const ordered = [...segments].sort((a, b) => a.startFrame - b.startFrame);
    if (ordered.some((segment, index) => (
      index > 0 && segment.startFrame < ordered[index - 1].endFrame
    ))) {
      issues.push(`${key} narration segments overlap.`);
    }
    const audio = audioRanges.get(ordered[0]?.sceneId || '');
    if (audio && ordered.some((segment) => (
      segment.startFrame < audio.startFrame || segment.endFrame > audio.endFrame
    ))) {
      issues.push(`${key} timing falls outside generated audio.`);
    }
  }
  return { valid: issues.length === 0, issues };
}
