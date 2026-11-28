import { useMemo } from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  Sequence,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import { LessonScene } from './LessonScene';
import { FrameAnimationRegistry } from './frameAnimationEngine';
import type {
  AnimationPosition,
  AnimationSpec,
  Scene,
  SceneConnection,
  SceneElement,
  Storyboard,
} from './types';

export const REMOTION_FPS = 24;
export const REMOTION_WIDTH = 960;
export const REMOTION_HEIGHT = 540;

export type RemotionStoryboardProps = {
  storyboard: Storyboard;
  renderAssets?: Record<string, string>;
  assetBaseUrl?: string;
  includeAudio?: boolean;
  reducedMotion?: boolean;
};

type RemotionSceneProps = Pick<
  RemotionStoryboardProps,
  'renderAssets' | 'assetBaseUrl' | 'includeAudio' | 'reducedMotion'
> & { scene: Scene };

function sceneFrames(scene: Scene, fps: number) {
  const audioDuration = scene.narrationAudio?.audioDuration || 0;
  return Math.max(1, Math.ceil(Math.max(scene.duration, audioDuration) * fps));
}

export function getStoryboardDurationInFrames(storyboard: Storyboard, fps = REMOTION_FPS) {
  return storyboard.scenes.reduce((sum, scene) => sum + sceneFrames(scene, fps), 0);
}

export function getSceneStartFrame(storyboard: Storyboard, sceneId: string, fps = REMOTION_FPS) {
  let startFrame = 0;
  for (const scene of storyboard.scenes) {
    if (scene.id === sceneId) return startFrame;
    startFrame += sceneFrames(scene, fps);
  }
  return startFrame;
}

function resolveAsset(
  key: string,
  remoteUrl: string | null | undefined,
  props: Pick<RemotionStoryboardProps, 'renderAssets' | 'assetBaseUrl'>,
) {
  const renderPath = props.renderAssets?.[key];
  if (renderPath) {
    return /^https?:\/\//.test(renderPath) ? renderPath : staticFile(renderPath);
  }
  if (props.renderAssets) return null;
  if (!remoteUrl) return null;
  return props.assetBaseUrl ? new URL(remoteUrl, props.assetBaseUrl).toString() : remoteUrl;
}

function positionsFor(elements: SceneElement[]) {
  const positions = new Map<string, AnimationPosition>();
  const count = Math.max(1, elements.length);
  elements.forEach((element, index) => {
    positions.set(element.id, element.position || {
      x: 15 + (count === 1 ? 35 : index * 70 / (count - 1)),
      y: 58,
    });
  });
  return positions;
}

function legacySpecs(
  instructions: SceneElement['animations'] | SceneConnection['animations'],
  position: AnimationPosition,
  fps: number,
  durationFrames: number,
  pathTarget = false,
): AnimationSpec[] {
  return instructions.flatMap((instruction): AnimationSpec[] => {
    const startFrame = Math.max(0, Math.round((instruction.delay * fps) / 1000));
    if (startFrame >= durationFrames) return [];
    const frames = Math.max(
      1,
      Math.min(durationFrames - startFrame, Math.round((instruction.duration * fps) / 1000)),
    );
    const timing = { startFrame, durationFrames: frames, easing: instruction.easing || 'ease-out' } as const;
    const offset = instruction.distance / 10;

    switch (instruction.type) {
      case 'fade-in':
        return [{ ...timing, action: 'fade', fromValue: 0, toValue: 1 }];
      case 'fade-out':
        return [{ ...timing, action: 'fade', fromValue: 1, toValue: 0 }];
      case 'slide-in':
      case 'character-move':
      case 'arrow-move': {
        const offsets = {
          left: [-offset, 0],
          right: [offset, 0],
          up: [0, -offset],
          down: [0, offset],
        } as const;
        const [dx, dy] = offsets[instruction.direction];
        return [{
          ...timing,
          action: 'move',
          fromValue: {
            x: Math.max(0, Math.min(100, position.x + dx)),
            y: Math.max(0, Math.min(100, position.y + dy)),
          },
          toValue: position,
        }];
      }
      case 'scale-in':
        return [{ ...timing, action: 'scale', fromValue: 0.72, toValue: 1 }];
      case 'zoom-in':
        return [{ ...timing, action: 'scale', fromValue: 0.2, toValue: 1 }];
      case 'zoom-out':
        return [{ ...timing, action: 'scale', fromValue: 1, toValue: 1.8 }];
      case 'rotate':
        return [{ ...timing, action: 'rotate', fromValue: 0, toValue: 360 }];
      case 'reveal':
        return [{ ...timing, action: 'reveal', fromValue: 0, toValue: 1 }];
      case 'path-draw':
        return pathTarget
          ? [{ ...timing, action: 'draw', fromValue: 0, toValue: 1 }]
          : [];
      case 'pulse':
      case 'highlight':
      case 'emphasis':
        return [{
          ...timing,
          action: 'pulse',
          fromValue: 0,
          toValue: 1,
          loop: instruction.type === 'pulse' && instruction.loop,
        }];
      case 'follow-path':
        return [];
      default:
        return [];
    }
  });
}

function specsForElement(
  element: SceneElement,
  position: AnimationPosition,
  fps: number,
  durationFrames: number,
) {
  return element.animationSpec?.length
    ? element.animationSpec
    : legacySpecs(element.animations, position, fps, durationFrames);
}

function specsForConnection(
  connection: SceneConnection,
  fps: number,
  durationFrames: number,
) {
  return connection.animationSpec?.length
    ? connection.animationSpec
    : legacySpecs(connection.animations, { x: 0, y: 0 }, fps, durationFrames, true);
}

function ObjectIcon({ type }: { type: string }) {
  if (type === 'client') {
    return (
      <svg viewBox="0 0 48 48" aria-hidden="true">
        <circle cx="24" cy="14" r="8" fill="currentColor" />
        <path d="M8 43c1-10 7-16 16-16s15 6 16 16" fill="currentColor" />
      </svg>
    );
  }
  if (type === 'server') {
    return (
      <svg viewBox="0 0 48 48" aria-hidden="true">
        <rect x="7" y="7" width="34" height="13" rx="3" fill="currentColor" />
        <rect x="7" y="27" width="34" height="13" rx="3" fill="currentColor" />
        <circle cx="14" cy="13.5" r="1.5" fill="#173e34" />
        <circle cx="14" cy="33.5" r="1.5" fill="#173e34" />
        <path d="M21 13.5h14M21 33.5h14" stroke="#173e34" strokeWidth="2" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 48 48" aria-hidden="true">
      <path d="M5 24h30M27 13l11 11-11 11" fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function SceneObject({
  element,
  position,
  frame,
  fps,
  durationFrames,
}: {
  element: SceneElement;
  position: AnimationPosition;
  frame: number;
  fps: number;
  durationFrames: number;
}) {
  const specifications = useMemo(
    () => specsForElement(element, position, fps, durationFrames),
    [durationFrames, element, fps, position],
  );
  const registry = useMemo(
    () => new FrameAnimationRegistry(specifications, durationFrames),
    [durationFrames, specifications],
  );
  const state = registry.stateAtFrame(frame);
  const x = state.x ?? position.x;
  const y = state.y ?? position.y;
  const isPacket = element.type === 'packet';
  return (
    <div
      style={{
        position: 'absolute',
        left: `${x}%`,
        top: `${y}%`,
        transform: `translate(-50%, -50%) scale(${state.scale}) rotate(${state.rotate}deg)`,
        opacity: state.opacity,
        clipPath: `inset(0 ${(1 - state.reveal * state.draw) * 100}% 0 0)`,
        display: 'flex',
        alignItems: 'center',
        gap: 12,
        minWidth: isPacket ? 30 : 150,
        padding: isPacket ? 8 : '14px 18px',
        border: `2px solid ${state.pulse > 0 ? '#d9f99e' : '#c5f29e88'}`,
        borderRadius: isPacket ? 999 : 14,
        background: isPacket ? '#d9f99e' : '#173e34',
        color: isPacket ? '#173e34' : '#eff9e9',
        boxShadow: state.pulse > 0
          ? `0 0 ${8 + state.pulse * 28}px rgba(197, 242, 158, ${state.pulse * 0.85})`
          : '0 10px 24px rgba(0, 0, 0, .22)',
        fontFamily: 'DM Sans, sans-serif',
        fontSize: 17,
        fontWeight: 600,
        whiteSpace: 'nowrap',
        textAlign: 'center',
        zIndex: isPacket ? 4 : 2,
      }}
    >
      {!isPacket && <span style={{ width: 36, height: 36 }}><ObjectIcon type={element.type} /></span>}
      {!isPacket && element.label}
    </div>
  );
}

function ScenePath({
  element,
  position,
  frame,
  fps,
  durationFrames,
}: {
  element: SceneElement;
  position: AnimationPosition;
  frame: number;
  fps: number;
  durationFrames: number;
}) {
  const specifications = useMemo(
    () => element.animationSpec?.length
      ? element.animationSpec
      : legacySpecs(element.animations, position, fps, durationFrames, true),
    [durationFrames, element, fps, position],
  );
  const registry = useMemo(
    () => new FrameAnimationRegistry(specifications, durationFrames),
    [durationFrames, specifications],
  );
  const state = registry.stateAtFrame(frame);
  const x = state.x === null ? 0 : state.x - position.x;
  const y = state.y === null ? 0 : state.y - position.y;
  const transform = [
    `translate(${x} ${y})`,
    `translate(${position.x} ${position.y})`,
    `rotate(${state.rotate})`,
    `scale(${state.scale})`,
    `translate(${-position.x} ${-position.y})`,
  ].join(' ');
  return (
    <path
      d={element.pathData || ''}
      transform={transform}
      fill="none"
      stroke={state.pulse > 0 ? '#d9f99e' : '#c5f29e'}
      strokeWidth="1.2"
      strokeDasharray="1"
      strokeDashoffset={1 - state.draw * state.reveal}
      pathLength={1}
      opacity={state.opacity}
    />
  );
}

export function RemotionScene({
  scene,
  renderAssets,
  assetBaseUrl,
  includeAudio = false,
  reducedMotion = false,
}: RemotionSceneProps) {
  const currentFrame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const durationFrames = Math.max(1, Math.ceil(scene.duration * fps));
  const frame = reducedMotion ? durationFrames - 1 : currentFrame;
  const objectElements = useMemo(
    () => scene.elements.filter((element) => element.type !== 'arrow' && element.type !== 'path'),
    [scene.elements],
  );
  const positions = useMemo(() => positionsFor(objectElements), [objectElements]);
  const connectionRegistries = useMemo(
    () => new Map(scene.connections.map((connection) => [
      connection.id,
      new FrameAnimationRegistry(
        specsForConnection(connection, fps, durationFrames),
        durationFrames,
      ),
    ])),
    [durationFrames, fps, scene.connections],
  );
  const resolvedProps = { renderAssets, assetBaseUrl };
  const background = resolveAsset(
    `image:${scene.visualAsset?.assetId || ''}`,
    scene.visualAsset?.url,
    resolvedProps,
  );
  const elapsedSeconds = frame / fps;
  const camera = scene.camera;
  const cameraEnd = camera?.endTime ?? scene.duration;
  const cameraRange = Math.max(0.001, cameraEnd - (camera?.startTime || 0));
  const cameraProgress = camera && camera.effect !== 'none'
    ? Math.max(0, Math.min(1, (elapsedSeconds - camera.startTime) / cameraRange))
    : 0;
  const cameraScale = camera?.effect === 'zoom-in' || camera?.effect === 'zoom-out'
    ? camera.startScale + (camera.endScale - camera.startScale) * cameraProgress
    : 1;
  const cameraPanX = camera?.effect === 'pan' && camera.direction === 'left'
    ? 18 * cameraProgress
    : camera?.effect === 'pan' && camera.direction === 'right'
      ? -18 * cameraProgress
      : 0;
  const cameraPanY = camera?.effect === 'pan' && camera.direction === 'up'
    ? 18 * cameraProgress
    : camera?.effect === 'pan' && camera.direction === 'down'
      ? -18 * cameraProgress
      : 0;
  const transition = scene.transition;
  const transitionStart = Math.round((transition.delay * fps) / 1000);
  const transitionDuration = Math.max(1, Math.round((transition.duration * fps) / 1000));
  const transitionProgress = Math.max(
    0,
    Math.min(1, (frame - transitionStart) / transitionDuration),
  );
  const sceneOpacity = transition.type === 'fade-in' ? transitionProgress : 1;
  const slideOffset = transition.type === 'slide-in'
    ? (1 - transitionProgress) * transition.distance
    : 0;

  return (
    <AbsoluteFill
      style={{
        background: scene.background || 'linear-gradient(135deg, #142f29, #1c4739)',
        color: '#eff9e9',
        fontFamily: 'DM Sans, sans-serif',
        overflow: 'hidden',
        opacity: sceneOpacity,
        transform: `scale(${cameraScale}) translate3d(${cameraPanX}px, ${cameraPanY + slideOffset}px, 0)`,
        transformOrigin: '50% 50%',
      }}
    >
      {background && (
        <Img
          src={background}
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', opacity: 0.18 }}
        />
      )}
      <div style={{ position: 'absolute', top: 28, left: 36, right: 36, zIndex: 5 }}>
        <div style={{ fontSize: 12, letterSpacing: 2, opacity: 0.7 }}>
          {scene.visualType.replace('-', ' ').toUpperCase()}
        </div>
        <h1 style={{ fontSize: 30, margin: '8px 0' }}>{scene.title}</h1>
      </div>
      <div style={{ position: 'absolute', inset: 0, top: 72 }}>
        <svg
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', overflow: 'visible', zIndex: 1 }}
        >
          <defs>
            <marker id={`arrow-${scene.id}`} markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">
              <path d="M0,0 L0,7 L7,3.5 z" fill="#c5f29e" />
            </marker>
          </defs>
          {scene.connections.map((connection) => {
            const source = positions.get(connection.sourceId);
            const target = positions.get(connection.targetId);
            if (!source || !target) return null;
            const path = connection.pathData || `M ${source.x} ${source.y} L ${target.x} ${target.y}`;
            const state = connectionRegistries.get(connection.id)?.stateAtFrame(frame);
            if (!state) return null;
            return (
              <path
                key={connection.id}
                d={path}
                fill="none"
                stroke="#c5f29e"
                strokeWidth="0.7"
                strokeDasharray="1"
                strokeDashoffset={1 - state.draw}
                pathLength={1}
                markerEnd={`url(#arrow-${scene.id})`}
              />
            );
          })}
          {scene.elements
            .filter((element) => element.type === 'arrow' || element.type === 'path')
            .map((element) => {
              const position = element.position || { x: 0, y: 0 };
              return (
                <ScenePath
                  key={element.id}
                  element={element}
                  position={position}
                  frame={frame}
                  fps={fps}
                  durationFrames={durationFrames}
                />
              );
            })}
        </svg>
        {(scene.foregroundLayers || []).map((layer) => {
          const asset = resolveAsset(
            `layer:${scene.id}:${layer.id}`,
            layer.asset,
            resolvedProps,
          );
          if (!asset) return null;
          return (
            <Img
              key={layer.id}
              src={asset}
              style={{
                position: 'absolute',
                left: `${layer.position?.x ?? 50}%`,
                top: `${layer.position?.y ?? 50}%`,
                width: 150,
                transform: 'translate(-50%, -50%)',
                zIndex: layer.zIndex,
              }}
            />
          );
        })}
        {objectElements.map((element) => {
          const position = positions.get(element.id);
          return position ? (
            <SceneObject
              key={element.id}
              element={element}
              position={position}
              frame={frame}
              fps={fps}
              durationFrames={durationFrames}
            />
          ) : null;
        })}
      </div>
      {(scene.subtitles || []).filter((subtitle) => {
        return elapsedSeconds >= subtitle.startTime && elapsedSeconds <= subtitle.endTime;
      }).map((subtitle, index) => (
        <div
          key={`${subtitle.startTime}-${index}`}
          style={{
            position: 'absolute',
            left: 48,
            right: 48,
            bottom: 30,
            padding: '10px 16px',
            borderRadius: 8,
            background: '#173e34dd',
            textAlign: 'center',
            fontSize: 18,
            zIndex: 6,
          }}
        >
          {subtitle.text}
        </div>
      ))}
      {scene.annotations.map((annotation) => (
        <div
          key={annotation.id}
          style={{
            position: 'absolute',
            left: `${annotation.position.x}%`,
            top: `${annotation.position.y}%`,
            padding: '7px 10px',
            borderRadius: 6,
            background: annotation.kind === 'warning' ? '#7f1d1d' : '#173e34dd',
            border: '1px solid #c5f29e88',
            fontSize: 13,
            zIndex: 6,
          }}
        >
          {annotation.text}
        </div>
      ))}
      {scene.characterAnimation && (
        <CharacterOverlay
          character={scene.characterAnimation}
          elapsedSeconds={elapsedSeconds}
        />
      )}
      {includeAudio && scene.narrationAudio?.generationStatus === 'ready' && (
        (() => {
          const audio = resolveAsset(
            `audio:${scene.narrationAudio.assetId || ''}`,
            scene.narrationAudio.audioAssetUrl,
            resolvedProps,
          );
          return audio ? <Audio src={audio} /> : null;
        })()
      )}
    </AbsoluteFill>
  );
}

function SceneAudio({
  scene,
  renderAssets,
  assetBaseUrl,
}: { scene: Scene } & Pick<RemotionStoryboardProps, 'renderAssets' | 'assetBaseUrl'>) {
  const audio = scene.narrationAudio;
  if (!audio || audio.generationStatus !== 'ready') return null;
  const src = resolveAsset(`audio:${audio.assetId || ''}`, audio.audioAssetUrl, { renderAssets, assetBaseUrl });
  return src ? <Audio src={src} /> : null;
}

function CharacterOverlay({
  character,
  elapsedSeconds,
}: {
  character: NonNullable<Scene['characterAnimation']>;
  elapsedSeconds: number;
}) {
  const active = elapsedSeconds >= character.startTime
    && (character.endTime == null || elapsedSeconds <= character.endTime);
  const speaking = active && character.lipSync
    && character.visemes.some((viseme) => (
      elapsedSeconds >= viseme.startTime && elapsedSeconds <= viseme.endTime
    ));
  const gestureOffset = active && character.gesture === 'wave'
    ? Math.sin(elapsedSeconds * 6) * 10
    : 0;
  return (
    <div
      aria-label={`${character.expression} character${speaking ? ' speaking' : ''}`}
      style={{
        position: 'absolute',
        right: 48,
        bottom: 86,
        width: 52,
        height: 74,
        borderRadius: 26,
        background: '#d9f99e55',
        boxShadow: '0 0 18px #d9f99e55',
        transform: `translateY(${gestureOffset}px)`,
        zIndex: 6,
      }}
    />
  );
}

export function RemotionStoryboard(props: RemotionStoryboardProps) {
  let startFrame = 0;
  return (
    <AbsoluteFill>
      {props.storyboard.scenes.map((scene) => {
        const durationInFrames = sceneFrames(scene, REMOTION_FPS);
        const from = startFrame;
        startFrame += durationInFrames;
        return (
          <Sequence
            key={scene.id}
            from={from}
            durationInFrames={durationInFrames}
            name={scene.title}
          >
            {scene.lesson ? (<>
              <LessonScene scene={scene} />
              {props.includeAudio && (
                <SceneAudio scene={scene} renderAssets={props.renderAssets} assetBaseUrl={props.assetBaseUrl} />
              )}
            </>) : <RemotionScene
              scene={scene}
              renderAssets={props.renderAssets}
              assetBaseUrl={props.assetBaseUrl}
              includeAudio={props.includeAudio}
              reducedMotion={props.reducedMotion}
            />}
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
}
