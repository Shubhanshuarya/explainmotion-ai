import { Activity, Brain, Box, CreditCard, Database, FileText, Server, ShieldCheck, User, type LucideIcon } from 'lucide-react';
import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
  type RefObject,
} from 'react';
import gsap from 'gsap';
import type { AnimationInstruction, ElementRole, Scene, SceneElement, ScenePosition } from './types';
import { getAssetUrl } from './api';
import { getNarrationWordTimings } from './narrationTiming';
import { selectVisualComposition, type VisualComposition } from './visualComposition';
import {
  AnimationRegistry,
  getTimelineProgress,
  getSceneTransition,
  SceneTransitionManager,
  type AnimationTarget,
} from './animationEngine';

const roleIcons: Record<ElementRole, LucideIcon> = {
  actor: User,
  transaction: CreditCard,
  service: Server,
  data: Database,
  decision: ShieldCheck,
  model: Brain,
  output: FileText,
  metric: Activity,
  component: Box,
};

const SceneAnimationContext = createContext<SceneTransitionManager | null>(null);

function defaultPositions(composition: VisualComposition, count: number): ScenePosition[] {
  if (composition === 'data-flow') {
    return Array.from({ length: count }, (_, index) => ({ x: 50, y: 12 + index * 76 / Math.max(1, count - 1) }));
  }
  if (composition === 'architecture' && count === 3) {
    return [{ x: 50, y: 24 }, { x: 25, y: 74 }, { x: 75, y: 74 }];
  }
  if (composition === 'architecture' && count > 3) {
    return Array.from({ length: count }, (_, index) => {
      if (index === 0) return { x: 50, y: 50 };
      const angle = -Math.PI / 2 + (index - 1) * 2 * Math.PI / (count - 1);
      return { x: 50 + 34 * Math.cos(angle), y: 50 + 34 * Math.sin(angle) };
    });
  }
  if (composition === 'comparison') {
    if (count === 2) return [{ x: 27, y: 50 }, { x: 73, y: 50 }];
    if (count === 3) return [{ x: 24, y: 43 }, { x: 76, y: 43 }, { x: 50, y: 78 }];
  }
  if (composition === 'timeline') {
    return Array.from({ length: count }, (_, index) => ({
      x: 10 + index * 80 / Math.max(1, count - 1),
      y: index % 2 === 0 ? 43 : 62,
    }));
  }
  if (composition === 'sequence-diagram') {
    return Array.from({ length: count }, (_, index) => ({
      x: 12 + index * 76 / Math.max(1, count - 1),
      y: 15,
    }));
  }
  return Array.from(
    { length: count },
    (_, index) => ({ x: 10 + index * 80 / Math.max(1, count - 1), y: 50 }),
  );
}

function roleDescription(role: ElementRole) {
  return role === 'actor' ? 'PERSON'
    : role === 'transaction' ? 'TRANSACTION'
      : role === 'service' ? 'SERVICE'
        : role === 'data' ? 'DATA'
          : role === 'decision' ? 'SECURITY'
            : role === 'model' ? 'MODEL'
              : role === 'output' ? 'OUTPUT'
                : role === 'metric' ? 'SIGNAL'
                  : 'COMPONENT';
}

function wrapLabel(label: string, maxLineLength = 21) {
  const words = label.trim().split(/\s+/);
  const lines: string[] = [];
  let line = '';
  words.forEach((word) => {
    if (line && `${line} ${word}`.length > maxLineLength) {
      lines.push(line);
      line = word;
    } else {
      line = line ? `${line} ${word}` : word;
    }
  });
  if (line) lines.push(line);
  return lines.length > 3
    ? [...lines.slice(0, 2), `${lines.slice(2).join(' ').slice(0, maxLineLength - 3)}...`]
    : lines;
}

function useMotion<T extends AnimationTarget>(
  targetRef: RefObject<T | null>,
  instructions: AnimationInstruction[],
  runId: number,
  playing: boolean,
  elapsedMilliseconds: number,
  reducedMotion: boolean,
) {
  const transitionManager = useContext(SceneAnimationContext);
  const registry = useRef<AnimationRegistry | null>(null);
  const instructionKey = JSON.stringify(instructions);

  useEffect(() => {
    const target = targetRef.current;
    if (!target) return;
    const animationRegistry = new AnimationRegistry(target, instructions, reducedMotion);
    registry.current = animationRegistry;
    const hasGsapMotion = instructions.some((instruction) =>
      ['float', 'bounce', 'character-move'].includes(instruction.type)
    );
    let gsapAnimation: gsap.core.Tween | null = null;
    if (!reducedMotion && hasGsapMotion) {
      gsapAnimation = gsap.to(targetRef.current as unknown as Element, {
        y: instructions.some((instruction) => instruction.type === 'bounce') ? -12 : -6,
        duration: 0.8,
        repeat: instructions.some((instruction) => instruction.loop) ? -1 : 1,
        yoyo: true,
        ease: 'sine.inOut',
      });
    }
    const unregister = transitionManager?.register(() => animationRegistry.dispose());
    return () => {
      if (gsapAnimation) gsapAnimation.kill();
      gsap.killTweensOf(target);
      unregister?.();
      animationRegistry.dispose();
      if (registry.current === animationRegistry) registry.current = null;
    };
  }, [instructionKey, reducedMotion, runId, transitionManager]);

  useEffect(() => {
    if (playing) registry.current?.play();
    else registry.current?.pause();
  }, [instructionKey, playing, reducedMotion, runId]);

  useEffect(() => {
    registry.current?.seek(elapsedMilliseconds);
  }, [elapsedMilliseconds, instructionKey, runId]);
}

function MotionDiv({
  children,
  className,
  instructions,
  style,
  playing,
  elapsedMilliseconds,
  reducedMotion,
  runId,
}: {
  children: ReactNode;
  className: string;
  instructions: AnimationInstruction[];
  style?: CSSProperties;
  playing: boolean;
  elapsedMilliseconds: number;
  reducedMotion: boolean;
  runId: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useMotion(ref, instructions, runId, playing, elapsedMilliseconds, reducedMotion);
  return <div ref={ref} className={className} style={style}>{children}</div>;
}

function MotionPath({
  instructions,
  pathData,
  markerId,
  label,
  className,
  strokeWidth = 2,
  playing,
  elapsedMilliseconds,
  reducedMotion,
  runId,
}: {
  instructions: AnimationInstruction[];
  pathData: string;
  markerId?: string;
  label: string;
  className?: string;
  strokeWidth?: number;
  playing: boolean;
  elapsedMilliseconds: number;
  reducedMotion: boolean;
  runId: number;
}) {
  const ref = useRef<SVGPathElement>(null);
  useMotion(ref, instructions, runId, playing, elapsedMilliseconds, reducedMotion);
  return (
    <path
      ref={ref}
      d={pathData}
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      markerEnd={markerId ? `url(#${markerId})` : undefined}
      aria-label={label}
    />
  );
}

function SceneNode({
  element,
  position,
  playing,
  elapsedMilliseconds,
  reducedMotion,
  runId,
}: {
  element: SceneElement;
  position?: ScenePosition;
  playing: boolean;
  elapsedMilliseconds: number;
  reducedMotion: boolean;
  runId: number;
}) {
  const Icon = roleIcons[element.role || 'component'];
  const labelLines = wrapLabel(element.label);
  const labelHeight = labelLines.length * 13 + 13;
  return (
    <div
      className="visual-node-slot"
      style={position ? { left: `${position.x}%`, top: `${position.y}%` } : undefined}
    >
      <MotionDiv
        className={`visual-node visual-node--${element.role || 'component'}`}
        instructions={element.animations}
        playing={playing}
        elapsedMilliseconds={elapsedMilliseconds}
        reducedMotion={reducedMotion}
        runId={runId}
      >
        <span className="node-icon"><Icon size={18} strokeWidth={1.8} /></span>
        <span className="visual-node-copy">
          <svg
            className="visual-node-label"
            viewBox={`0 0 150 ${labelHeight}`}
            role="img"
            aria-label={`${element.label}, ${roleDescription(element.role || 'component')}`}
          >
            <text className="visual-node-label-title" x="0" y="12">
              {labelLines.map((line, index) => (
                <tspan key={`${line}-${index}`} x="0" dy={index === 0 ? 0 : 13}>{line}</tspan>
              ))}
            </text>
            <text className="visual-node-label-role" x="0" y={labelHeight - 1}>
              {roleDescription(element.role || 'component')}
            </text>
          </svg>
        </span>
      </MotionDiv>
    </div>
  );
}

function MotionPacket({
  pathData,
  instructions,
  elapsedMilliseconds,
  reducedMotion,
}: {
  pathData: string;
  instructions: AnimationInstruction[];
  elapsedMilliseconds: number;
  reducedMotion: boolean;
}) {
  const pathRef = useRef<SVGPathElement>(null);
  const [point, setPoint] = useState<{ x: number; y: number } | null>(null);
  const instruction = instructions[0];

  useEffect(() => {
    const path = pathRef.current;
    if (!path || !instruction || reducedMotion || elapsedMilliseconds < instruction.delay) {
      setPoint(null);
      return;
    }
    const length = path.getTotalLength();
    const progress = getTimelineProgress(instruction, elapsedMilliseconds);
    setPoint(path.getPointAtLength(length * progress));
  }, [elapsedMilliseconds, instruction, pathData, reducedMotion]);

  return (
    <g className="data-packet" aria-hidden="true">
      <path ref={pathRef} d={pathData} fill="none" stroke="none" />
      {point && <circle cx={point.x} cy={point.y} r="1.25" />}
    </g>
  );
}

export default function SceneRenderer({
  scene,
  playing,
  runId,
  elapsedMilliseconds,
  durationMilliseconds,
  spokenCharacterIndex,
  transitionManager,
}: {
  scene: Scene;
  playing: boolean;
  runId: number;
  elapsedMilliseconds: number;
  durationMilliseconds: number;
  spokenCharacterIndex: number | null;
  transitionManager: SceneTransitionManager;
}) {
  const [reducedMotion, setReducedMotion] = useState(false);
  const narrationSchedule = useMemo(() => {
    return getNarrationWordTimings(scene.narration, durationMilliseconds);
  }, [durationMilliseconds, scene.narration]);
  const nextHiddenWord = narrationSchedule.findIndex((word) => word.revealAt > elapsedMilliseconds);
  const timedWordCount = nextHiddenWord === -1 ? narrationSchedule.length : nextHiddenWord;
  const spokenWordCount = spokenCharacterIndex === null
    ? null
    : narrationSchedule.filter((word) => word.start <= spokenCharacterIndex).length;
  const visibleWordCount = reducedMotion || elapsedMilliseconds >= durationMilliseconds
    ? narrationSchedule.length
    : Math.max(spokenWordCount ?? 0, timedWordCount);
  const visibleNarration = narrationSchedule
    .slice(0, visibleWordCount)
    .map(({ word }) => word)
    .join(' ');
  const connections = scene.connections || [];
  const composition = selectVisualComposition(scene.visualType);
  const diagramElements = scene.elements.filter((element) => element.type !== 'arrow' && element.type !== 'path');
  const positions = defaultPositions(composition, diagramElements.length);
  const positionById = new Map<string, ScenePosition>(
    diagramElements.map((element, index): [string, ScenePosition] => [
      element.id,
      element.position || positions[index] || { x: 50, y: 50 },
    ]),
  );
  const hasStructuredLayout = connections.length > 0
    || diagramElements.some((element) => element.position)
    || scene.visualAsset !== null
    || scene.annotations.length > 0;
  const arrowheadId = `arrowhead-${scene.id}`;
  const sceneTransition = getSceneTransition(scene);
  const cameraInstruction = scene.camera;
  const cameraElapsed = Math.max(0, elapsedMilliseconds);
  const cameraDuration = cameraInstruction?.endTime != null
    ? Math.max(1, (cameraInstruction.endTime - cameraInstruction.startTime) * 1000)
    : durationMilliseconds;
  const cameraStart = (cameraInstruction?.startTime || 0) * 1000;
  const cameraProgress = cameraInstruction && cameraInstruction.effect !== 'none'
    ? Math.max(0, Math.min(1, (cameraElapsed - cameraStart) / cameraDuration))
    : 0;
  const cameraScale = cameraInstruction
    ? cameraInstruction.startScale + (cameraInstruction.endScale - cameraInstruction.startScale) * cameraProgress
    : 1;
  const cameraDirection = cameraInstruction?.direction || 'none';
  const cameraPan = cameraInstruction?.effect === 'pan'
    ? {
        left: [-18 * cameraProgress, 0],
        right: [18 * cameraProgress, 0],
        up: [0, -18 * cameraProgress],
        down: [0, 18 * cameraProgress],
        none: [0, 0],
      }[cameraDirection]
    : [0, 0];
  const cameraStyle: CSSProperties = cameraInstruction?.effect === 'none'
    ? {}
    : {
        transform: `scale(${cameraScale}) translate3d(${cameraPan[0]}px, ${cameraPan[1]}px, 0)`,
        transformOrigin: '50% 50%',
      };
  const imageStatusText = scene.imageGenerationStatus === 'ready'
    ? 'Illustration ready'
    : scene.imageGenerationStatus === 'pending'
      ? 'Generating illustration'
      : scene.imageGenerationStatus === 'stale'
        ? 'Illustration out of date'
      : scene.imageGenerationStatus === 'failed'
        ? scene.imageGenerationError || 'Illustration generation failed'
        : 'SVG-only demo mode';

  useEffect(() => {
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
    const updatePreference = () => setReducedMotion(preference.matches);
    updatePreference();
    preference.addEventListener('change', updatePreference);
    return () => preference.removeEventListener('change', updatePreference);
  }, []);

  return (
    <SceneAnimationContext.Provider value={transitionManager}>
    <MotionDiv
      className="canvas scene-canvas"
      instructions={[sceneTransition]}
      style={cameraStyle}
      playing={playing}
      elapsedMilliseconds={elapsedMilliseconds}
      reducedMotion={reducedMotion}
      runId={runId}
    >
      <div className="canvas-kicker">{scene.visualType.replace('-', ' ').toUpperCase()}</div>
      <h3>{scene.title}</h3>
      {hasStructuredLayout ? (
        <div className={`visual-stage visual-stage--${composition}`}>
          {scene.visualAsset && (
            <MotionDiv
              key={scene.visualAsset.assetId}
              className="visual-image-layer"
              instructions={scene.visualAsset.animations}
              playing={playing}
              elapsedMilliseconds={elapsedMilliseconds}
              reducedMotion={reducedMotion}
              runId={runId}
            >
              <img src={getAssetUrl(scene.visualAsset.url)} alt="" />
            </MotionDiv>
          )}
          {(scene.foregroundLayers || []).map((layer) => (
            <MotionDiv
              key={layer.id}
              className={`foreground-layer foreground-layer--${layer.type}`}
              instructions={layer.animations}
              style={layer.position ? {
                left: `${layer.position.x}%`,
                top: `${layer.position.y}%`,
                zIndex: layer.zIndex,
              } : { zIndex: layer.zIndex }}
              playing={playing}
              elapsedMilliseconds={elapsedMilliseconds}
              reducedMotion={reducedMotion}
              runId={runId}
            >
              {layer.asset ? (
                <img src={getAssetUrl(layer.asset)} alt="" />
              ) : (
                <span aria-hidden="true" />
              )}
            </MotionDiv>
          ))}
          <svg className="visual-connectors" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
            <defs>
              <marker id={arrowheadId} markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M0,0 L0,8 L8,4 z" fill="currentColor" />
              </marker>
            </defs>
            {composition === 'timeline' && (
              <path className="visual-timeline-axis" d="M 5 52 L 95 52" />
            )}
            {composition === 'sequence-diagram' && diagramElements.map((element) => {
              const position = positionById.get(element.id);
              return position ? (
                <line
                  key={`lifeline-${element.id}`}
                  className="visual-sequence-lifeline"
                  x1={position.x}
                  y1="17"
                  x2={position.x}
                  y2="94"
                />
              ) : null;
            })}
            {connections.map((connection, index) => {
              const source = positionById.get(connection.sourceId);
              const target = positionById.get(connection.targetId);
              const sequenceY = 31 + index * 58 / Math.max(1, connections.length - 1);
              const pathData = composition === 'sequence-diagram' && source && target
                ? `M ${source.x} ${sequenceY} L ${target.x} ${sequenceY}`
                : connection.pathData
                || (source && target ? `M ${source.x} ${source.y} L ${target.x} ${target.y}` : '');
              if (!pathData) return null;
              const drawInstructions = connection.animations.filter((instruction) => instruction.type !== 'flow');
              const flowInstructions = connection.animations.filter((instruction) => instruction.type === 'flow');
              return (
                <g key={connection.id}>
                  <MotionPath
                    instructions={drawInstructions}
                    pathData={pathData}
                    markerId={arrowheadId}
                    label={connection.label || 'Scene connection'}
                    playing={playing}
                    elapsedMilliseconds={elapsedMilliseconds}
                    reducedMotion={reducedMotion}
                    runId={runId}
                  />
                  {flowInstructions.length > 0 && (
                    <>
                      <MotionPath
                        className="connection-flow"
                        instructions={flowInstructions}
                        pathData={pathData}
                        label={`${connection.label || 'Scene connection'} flow`}
                        strokeWidth={3.5}
                        playing={playing}
                        elapsedMilliseconds={elapsedMilliseconds}
                        reducedMotion={reducedMotion}
                        runId={runId}
                      />
                      <MotionPacket
                        pathData={pathData}
                        instructions={flowInstructions}
                        elapsedMilliseconds={elapsedMilliseconds}
                        reducedMotion={reducedMotion}
                      />
                    </>
                  )}
                  {connection.label && source && target && (
                    <text
                      className="visual-connection-label"
                      x={(source.x + target.x) / 2}
                      y={composition === 'sequence-diagram' ? sequenceY - 2 : (source.y + target.y) / 2 - 2}
                      textAnchor="middle"
                    >
                      {connection.label}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
          {diagramElements.map((element, index) => (
            <SceneNode
              key={element.id}
              element={element}
              position={element.position || positions[index]}
              playing={playing}
              elapsedMilliseconds={elapsedMilliseconds}
              reducedMotion={reducedMotion}
              runId={runId}
            />
          ))}
          {scene.annotations.map((annotation) => (
            <MotionDiv
              key={annotation.id}
              className={`visual-annotation visual-annotation--${annotation.kind}`}
              style={{ left: `${annotation.position.x}%`, top: `${annotation.position.y}%` }}
              instructions={annotation.animations}
              playing={playing}
              elapsedMilliseconds={elapsedMilliseconds}
              reducedMotion={reducedMotion}
              runId={runId}
            >
              {annotation.text}
            </MotionDiv>
          ))}
        </div>
      ) : (
        <div className={`visual-flow visual-flow--${scene.visualType}`}>
          <svg className="svg-defs" aria-hidden="true">
            <defs>
              <marker id={arrowheadId} markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
                <path d="M0,0 L0,6 L7,3 z" fill="currentColor" />
              </marker>
            </defs>
          </svg>
          {scene.elements.map((element, index) => {
            if (element.type === 'arrow' || element.type === 'path') {
              return (
                <svg
                  className={`visual-arrow ${element.type === 'path' ? 'visual-path' : ''}`}
                  key={element.id}
                  viewBox="0 0 100 24"
                  role="img"
                  aria-label={element.label || 'Animated connector'}
                >
                    <g>
                      <MotionPath
                        instructions={element.animations.filter((instruction) => instruction.type !== 'flow')}
                        pathData={element.pathData || 'M 2 12 L 98 12'}
                        markerId={arrowheadId}
                        label={element.label || 'Animated connector'}
                        playing={playing}
                        elapsedMilliseconds={elapsedMilliseconds}
                        reducedMotion={reducedMotion}
                        runId={runId}
                      />
                      {element.animations.some((instruction) => instruction.type === 'flow') && (
                        <>
                          <MotionPath
                            className="connection-flow"
                            instructions={element.animations.filter((instruction) => instruction.type === 'flow')}
                            pathData={element.pathData || 'M 2 12 L 98 12'}
                            label={`${element.label || 'Animated connector'} flow`}
                            strokeWidth={3.5}
                            playing={playing}
                            elapsedMilliseconds={elapsedMilliseconds}
                            reducedMotion={reducedMotion}
                            runId={runId}
                          />
                          <MotionPacket
                            pathData={element.pathData || 'M 2 12 L 98 12'}
                            instructions={element.animations.filter((instruction) => instruction.type === 'flow')}
                            elapsedMilliseconds={elapsedMilliseconds}
                            reducedMotion={reducedMotion}
                          />
                        </>
                      )}
                    </g>
                </svg>
              );
            }

            return (
              <SceneNode
                key={element.id}
                element={element}
                playing={playing}
                elapsedMilliseconds={elapsedMilliseconds}
                reducedMotion={reducedMotion}
                runId={runId}
              />
            );
          })}
        </div>
      )}
      <div className={`visual-asset-status visual-asset-status--${scene.imageGenerationStatus}`} aria-live="polite">
        {imageStatusText}
      </div>
      <div className="visual-caption">{scene.visualPrompt}</div>
      <div className="scene-narration" aria-label="Scene narration">
        <span>NARRATION</span>
        <p className={playing && !reducedMotion && visibleWordCount < narrationSchedule.length ? 'narration-streaming' : ''}>
          {visibleNarration || (!playing && elapsedMilliseconds === 0 && !reducedMotion ? 'Press Play to preview the narration.' : '')}
        </p>
      </div>
      <div className="canvas-footer">EXPLAINMOTION AI <span>SCENE {scene.order}</span></div>
    </MotionDiv>
    </SceneAnimationContext.Provider>
  );
}
