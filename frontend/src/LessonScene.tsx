import type { CSSProperties, ReactNode } from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import { sentenceIndexAt, splitSentences, stagger } from './lessonTiming';
import type { Lesson, LessonActor, LessonArrow, Scene } from './types';

const INK = '#eff9e9';
const ACCENT = '#c5f29e';
const CARD = '#173e34';
const MUTED = 'rgba(239,249,233,.74)';

const clamp = (value: number, min = 0, max = 1) => Math.max(min, Math.min(max, value));
const easeOut = (t: number) => 1 - Math.pow(1 - clamp(t), 3);
/** 0 -> 1 progress between two frames. */
const prog = (frame: number, start: number, length: number) => easeOut((frame - start) / Math.max(1, length));

export function actorPosition(actor: LessonActor, t: number) {
  const frames = [...actor.keyframes].sort((a, b) => a.t - b.t);
  if (t <= frames[0].t) return { x: frames[0].x, y: frames[0].y };
  for (let i = 1; i < frames.length; i += 1) {
    if (t <= frames[i].t) {
      const span = Math.max(0.0001, frames[i].t - frames[i - 1].t);
      const local = clamp((t - frames[i - 1].t) / span);
      const k = local * local * (3 - 2 * local); // smoothstep
      return {
        x: frames[i - 1].x + (frames[i].x - frames[i - 1].x) * k,
        y: frames[i - 1].y + (frames[i].y - frames[i - 1].y) * k,
      };
    }
  }
  const last = frames[frames.length - 1];
  return { x: last.x, y: last.y };
}

function Reveal({ frame, at, children, style }: { frame: number; at: number; children: ReactNode; style?: CSSProperties }) {
  const p = prog(frame, at, 14);
  return <div style={{ opacity: p, transform: `translateY(${(1 - p) * 18}px)`, ...style }}>{children}</div>;
}

function Hook({ lesson, frame }: { lesson: Lesson; frame: number }) {
  const pulse = 1 + Math.sin(frame / 7) * 0.04;
  return (
    <div style={{ display: 'grid', placeItems: 'center', height: '100%', textAlign: 'center', padding: '0 70px' }}>
      <div>
        <div style={{ fontSize: 76, transform: `scale(${pulse})`, marginBottom: 4 }}>🤔</div>
        <Reveal frame={frame} at={4}>
          <h2 style={{ fontSize: 46, lineHeight: 1.12, margin: 0, fontWeight: 700 }}>{lesson.headline}</h2>
        </Reveal>
        {lesson.subline && (
          <Reveal frame={frame} at={30} style={{ marginTop: 16 }}>
            <p style={{ fontSize: 23, margin: 0, color: MUTED }}>{lesson.subline}</p>
          </Reveal>
        )}
      </div>
    </div>
  );
}

function Steps({ lesson, frame, durationFrames }: { lesson: Lesson; frame: number; durationFrames: number }) {
  const items = lesson.items;
  const count = Math.max(1, items.length);
  const gap = stagger(durationFrames, count);
  const settle = 14 + gap * count + 8;
  // once everything is visible a highlight walks through the steps again, slowly, like a teacher pointing
  const active = frame > settle ? Math.floor((frame - settle) / 40) % count : -1;
  const dense = count > 4;
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 22 }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 33, margin: 0, textAlign: 'center' }}>{lesson.headline}</h2>
      </Reveal>
      <div style={{ display: 'flex', alignItems: 'stretch', justifyContent: 'center', gap: 8, padding: '0 22px' }}>
        {items.map((item, index) => {
          const at = 14 + gap * index;
          const p = prog(frame, at, 14);
          const isActive = index === active;
          return (
            <div key={item.id} style={{ display: 'flex', alignItems: 'center', gap: 8, flex: 1, minWidth: 0 }}>
              <div
                style={{
                  flex: 1,
                  minWidth: 0,
                  opacity: p,
                  transform: `translateY(${(1 - p) * 22}px) scale(${isActive ? 1.05 : 1})`,
                  background: CARD,
                  border: `2px solid ${isActive ? ACCENT : 'rgba(197,242,158,.35)'}`,
                  borderRadius: 16,
                  padding: dense ? '14px 9px' : '18px 12px',
                  textAlign: 'center',
                  boxShadow: isActive ? '0 0 22px rgba(197,242,158,.35)' : 'none',
                }}
              >
                <div style={{ fontSize: dense ? 30 : 36 }}>{item.icon || String(index + 1)}</div>
                <div style={{ fontSize: dense ? 17 : 20, fontWeight: 700, marginTop: 5, lineHeight: 1.15 }}>{item.label}</div>
                {item.detail && <div style={{ fontSize: dense ? 12 : 14, color: MUTED, marginTop: 5, lineHeight: 1.25 }}>{item.detail}</div>}
              </div>
              {index < items.length - 1 && (
                <div style={{ fontSize: 24, color: ACCENT, opacity: prog(frame, at + gap * 0.5, 12) }}>→</div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Arrow({ arrow, actor, t }: { arrow: LessonArrow; actor: LessonActor; t: number }) {
  if (t < arrow.start) return null;
  const visible = t <= arrow.end;
  const grow = clamp((t - arrow.start) / 0.08);
  const pos = actorPosition(actor, t);
  const length = 92 * grow;
  const mag = Math.hypot(arrow.dx, arrow.dy) || 1;
  const ux = arrow.dx / mag;
  const uy = arrow.dy / mag;
  const horizontal = Math.abs(ux) >= Math.abs(uy);
  return (
    <div
      style={{
        position: 'absolute',
        left: `${pos.x}%`,
        top: `${pos.y}%`,
        opacity: visible ? 1 : clamp(1 - (t - arrow.end) / 0.08),
        pointerEvents: 'none',
      }}
    >
      <svg width="260" height="260" viewBox="-130 -130 260 260" style={{ position: 'absolute', left: -130, top: -130, overflow: 'visible' }}>
        <defs>
          <marker id={`ah-${arrow.id}`} markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto">
            <path d="M0,0 L0,8 L8,4 z" fill="#ffd166" />
          </marker>
        </defs>
        <line
          x1={ux * 46}
          y1={uy * 46}
          x2={ux * (46 + length)}
          y2={uy * (46 + length)}
          stroke="#ffd166"
          strokeWidth="7"
          strokeLinecap="round"
          markerEnd={`url(#ah-${arrow.id})`}
        />
      </svg>
      {arrow.label && (
        <div
          style={{
            position: 'absolute',
            // sit beside the shaft, never on top of it or the arrowhead
            left: horizontal ? ux * (46 + length / 2) - 60 : ux * (46 + length / 2) + 36,
            top: horizontal ? uy * (46 + length / 2) - 38 : uy * (46 + length / 2) - 11,
            width: 120,
            textAlign: horizontal ? 'center' : 'left',
            fontSize: 18,
            fontWeight: 700,
            color: '#ffd166',
          }}
        >
          {arrow.label}
        </div>
      )}
    </div>
  );
}

function Stage({ lesson, frame, durationFrames }: { lesson: Lesson; frame: number; durationFrames: number }) {
  const t = clamp(frame / Math.max(1, durationFrames * 0.88));
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 8 }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 31, margin: 0, textAlign: 'center' }}>{lesson.headline}</h2>
      </Reveal>
      <div
        style={{
          position: 'relative',
          flex: 1,
          margin: '0 24px',
          borderRadius: 22,
          background: 'linear-gradient(#10312a, #0d2923)',
          border: '1px solid rgba(197,242,158,.25)',
          overflow: 'hidden',
        }}
      >
        <div style={{ position: 'absolute', left: 0, right: 0, top: '78%', height: 3, background: 'rgba(197,242,158,.35)' }} />
        {lesson.actors.map((actor) => {
          const pos = actorPosition(actor, t);
          const enter = prog(frame, 2, 14);
          return (
            <div
              key={actor.id}
              style={{
                position: 'absolute',
                left: `${pos.x}%`,
                top: `${pos.y}%`,
                transform: 'translate(-50%, -50%)',
                textAlign: 'center',
                opacity: enter,
              }}
            >
              <div style={{ fontSize: 60, lineHeight: 1 }}>{actor.emoji || '●'}</div>
              <div style={{ fontSize: 16, fontWeight: 700, marginTop: 2 }}>{actor.label}</div>
            </div>
          );
        })}
        {lesson.arrows.map((arrow) => {
          const actor = lesson.actors.find((item) => item.id === arrow.actorId);
          return actor ? <Arrow key={arrow.id} arrow={arrow} actor={actor} t={t} /> : null;
        })}
      </div>
    </div>
  );
}

function Equation({ lesson, frame, durationFrames }: { lesson: Lesson; frame: number; durationFrames: number }) {
  const p = prog(frame, 4, 20);
  const gap = stagger(durationFrames, lesson.items.length, 0.5, 70);
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'center', gap: 18 }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 28, margin: 0, color: MUTED, textAlign: 'center' }}>{lesson.headline}</h2>
      </Reveal>
      <div
        style={{
          // long formulas shrink to fit on one line instead of wrapping off the edge of the screen
          fontSize: Math.max(26, Math.min(68, Math.floor(860 / (Math.max(1, (lesson.formula ?? '').length) * 0.64)))),
          fontWeight: 800,
          color: ACCENT,
          letterSpacing: 1,
          opacity: p,
          transform: `scale(${0.85 + p * 0.15})`,
          fontFamily: 'ui-monospace, Menlo, monospace',
          whiteSpace: 'nowrap',
          textAlign: 'center',
          maxWidth: '100%',
        }}
      >
        {lesson.formula}
      </div>
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', justifyContent: 'center', padding: '0 26px' }}>
        {lesson.items.map((item, index) => (
          <Reveal key={item.id} frame={frame} at={30 + index * gap}>
            <div style={{ background: CARD, border: '1px solid rgba(197,242,158,.4)', borderRadius: 14, padding: '9px 14px', textAlign: 'center', minWidth: 150, maxWidth: 250 }}>
              <div style={{ fontSize: 24, fontWeight: 800, color: ACCENT }}>{item.icon} {item.label}</div>
              <div style={{ fontSize: 14, color: MUTED, marginTop: 2, lineHeight: 1.3 }}>{item.detail}</div>
            </div>
          </Reveal>
        ))}
      </div>
    </div>
  );
}

function Compare({ lesson, frame, durationFrames }: { lesson: Lesson; frame: number; durationFrames: number }) {
  const sides = (['left', 'right'] as const).map((side) => lesson.items.filter((item) => item.side === side));
  const gap = stagger(durationFrames, Math.max(1, ...sides.map((items) => items.length)), 0.6, 90);
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 14, justifyContent: 'center' }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 31, margin: 0, textAlign: 'center' }}>{lesson.headline}</h2>
      </Reveal>
      <div style={{ display: 'flex', gap: 20, padding: '0 36px' }}>
        {sides.map((items, sideIndex) => (
          <div key={sideIndex} style={{ flex: 1, display: 'grid', gap: 9, alignContent: 'start' }}>
            {items.map((item, index) => (
              <Reveal key={item.id} frame={frame} at={8 + sideIndex * 8 + index * gap}>
                <div
                  style={{
                    background: index === 0 ? ACCENT : CARD,
                    color: index === 0 ? '#12362c' : INK,
                    border: '1px solid rgba(197,242,158,.4)',
                    borderRadius: 14,
                    padding: '10px 15px',
                  }}
                >
                  <div style={{ fontSize: index === 0 ? 24 : 19, fontWeight: 700 }}>{item.icon} {item.label}</div>
                  {item.detail && <div style={{ fontSize: 14, opacity: 0.82, marginTop: 3, lineHeight: 1.3 }}>{item.detail}</div>}
                </div>
              </Reveal>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

function Recap({ lesson, frame, durationFrames }: { lesson: Lesson; frame: number; durationFrames: number }) {
  const gap = stagger(durationFrames, lesson.items.length, 0.6, 100);
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 16, justifyContent: 'center', padding: '0 70px' }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 37, margin: 0 }}>{lesson.headline}</h2>
      </Reveal>
      {lesson.items.map((item, index) => {
        const at = 14 + index * gap;
        const check = prog(frame, at, 10);
        return (
          <Reveal key={item.id} frame={frame} at={at}>
            <div style={{ display: 'flex', gap: 14, alignItems: 'center', fontSize: 24 }}>
              <span
                style={{
                  width: 36, height: 36, borderRadius: 18, background: ACCENT, color: '#12362c',
                  display: 'grid', placeItems: 'center', fontWeight: 800, transform: `scale(${0.6 + check * 0.4})`, flex: 'none',
                }}
              >
                ✓
              </span>
              <span>{item.icon} {item.label}</span>
            </div>
          </Reveal>
        );
      })}
    </div>
  );
}

export function LessonScene({ scene }: { scene: Scene }) {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const lesson = scene.lesson;
  if (!lesson) return null;
  const durationFrames = Math.max(1, Math.ceil(scene.duration * fps));
  const fade = clamp(frame / 8) * clamp((durationFrames - frame) / 6 + 0.2);

  // The captions follow the voice-over: only the sentence being spoken is shown.
  const audio = scene.narrationAudio;
  const speechSeconds = audio?.generationStatus === 'ready' && audio.audioDuration > 0 ? audio.audioDuration : scene.duration * 0.92;
  const sentences = splitSentences(scene.narration);
  const caption = sentences[sentenceIndexAt(sentences, Math.max(0, frame / fps - 0.15), speechSeconds)] ?? scene.narration;

  // The explanation line is there from the start; the example and the takeaway take turns in the callout.
  const callouts = [
    lesson.example ? { icon: '💡', label: 'Example', text: lesson.example } : null,
    lesson.takeaway ? { icon: '⭐', label: 'Remember', text: lesson.takeaway } : null,
  ].filter((item): item is { icon: string; label: string; text: string } => item !== null);
  const calloutStart = durationFrames * (callouts.length > 1 ? 0.34 : 0.5);
  const calloutIndex = callouts.length > 1 && frame >= durationFrames * 0.7 ? 1 : 0;
  const callout = frame >= calloutStart ? callouts[calloutIndex] : undefined;

  let body: ReactNode;
  switch (lesson.template) {
    case 'hook': body = <Hook lesson={lesson} frame={frame} />; break;
    case 'steps': body = <Steps lesson={lesson} frame={frame} durationFrames={durationFrames} />; break;
    case 'stage': body = <Stage lesson={lesson} frame={frame} durationFrames={durationFrames} />; break;
    case 'equation': body = <Equation lesson={lesson} frame={frame} durationFrames={durationFrames} />; break;
    case 'compare': body = <Compare lesson={lesson} frame={frame} durationFrames={durationFrames} />; break;
    default: body = <Recap lesson={lesson} frame={frame} durationFrames={durationFrames} />;
  }
  const explain = lesson.template === 'hook' ? '' : lesson.explain;

  return (
    <AbsoluteFill
      style={{
        background: 'linear-gradient(135deg, #12302a, #1b4538)',
        color: INK,
        fontFamily: 'DM Sans, Inter, system-ui, sans-serif',
        opacity: fade,
      }}
    >
      <div style={{ position: 'absolute', top: 18, left: 32, right: 32, display: 'flex', justifyContent: 'space-between', fontSize: 13, letterSpacing: 2, color: MUTED }}>
        <span>{scene.title.toUpperCase()}</span>
        <span>{String(scene.order).padStart(2, '0')}</span>
      </div>
      <div style={{ position: 'absolute', top: 46, left: 0, right: 0, bottom: explain ? 178 : 124 }}>{body}</div>
      {explain && (
        <Reveal
          frame={frame}
          at={Math.round(durationFrames * 0.1)}
          style={{ position: 'absolute', left: 56, right: 56, bottom: 124, textAlign: 'center', fontSize: 17, lineHeight: 1.35, color: MUTED }}
        >
          {explain}
        </Reveal>
      )}
      {callout && (
        <Reveal
          frame={frame}
          at={calloutIndex === 1 ? durationFrames * 0.7 : calloutStart}
          style={{ position: 'absolute', left: 0, right: 0, bottom: 74, display: 'flex', justifyContent: 'center', padding: '0 40px' }}
        >
          <div style={{ background: '#ffd166', color: '#2a2200', borderRadius: 14, padding: '7px 18px', fontSize: 16, fontWeight: 700, maxWidth: 860, textAlign: 'center', lineHeight: 1.3 }}>
            {callout.icon} {callout.label}: {callout.text}
          </div>
        </Reveal>
      )}
      <div
        style={{
          position: 'absolute', left: 40, right: 40, bottom: 16, minHeight: 44, padding: '9px 18px', borderRadius: 12,
          background: 'rgba(8,24,20,.82)', textAlign: 'center', fontSize: caption.length > 130 ? 16 : 18, lineHeight: 1.3,
          display: 'grid', placeItems: 'center',
        }}
      >
        {caption}
      </div>
    </AbsoluteFill>
  );
}
