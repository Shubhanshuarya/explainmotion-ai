import type { CSSProperties, ReactNode } from 'react';
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from 'remotion';
import type { Lesson, LessonActor, LessonArrow, Scene } from './types';

const INK = '#eff9e9';
const ACCENT = '#c5f29e';
const CARD = '#173e34';
const MUTED = 'rgba(239,249,233,.72)';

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
        <div style={{ fontSize: 84, transform: `scale(${pulse})`, marginBottom: 6 }}>🤔</div>
        <Reveal frame={frame} at={4}>
          <h2 style={{ fontSize: 50, lineHeight: 1.12, margin: 0, fontWeight: 700 }}>{lesson.headline}</h2>
        </Reveal>
        {lesson.subline && (
          <Reveal frame={frame} at={24} style={{ marginTop: 18 }}>
            <p style={{ fontSize: 24, margin: 0, color: MUTED }}>{lesson.subline}</p>
          </Reveal>
        )}
      </div>
    </div>
  );
}

function Steps({ lesson, frame, durationFrames }: { lesson: Lesson; frame: number; durationFrames: number }) {
  const items = lesson.items;
  const count = Math.max(1, items.length);
  const gap = Math.min(20, Math.floor((durationFrames * 0.55) / count));
  const revealed = items.length ? clamp((frame - 14) / (gap * count)) : 0;
  const settle = 14 + gap * count + 8;
  // a highlight cycles through the steps once everything is visible
  const cycle = Math.max(0, frame - settle);
  const active = frame > settle ? Math.floor(cycle / 18) % count : -1;
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: 28 }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 36, margin: 0, textAlign: 'center' }}>{lesson.headline}</h2>
      </Reveal>
      <div style={{ display: 'flex', alignItems: 'stretch', justifyContent: 'center', gap: 10, padding: '0 28px' }}>
        {items.map((item, index) => {
          const at = 14 + gap * index;
          const p = prog(frame, at, 14);
          const isActive = index === active;
          return (
            <div key={item.id} style={{ display: 'flex', alignItems: 'center', gap: 10, flex: 1, minWidth: 0 }}>
              <div
                style={{
                  flex: 1,
                  minWidth: 0,
                  opacity: p,
                  transform: `translateY(${(1 - p) * 22}px) scale(${isActive ? 1.05 : 1})`,
                  background: CARD,
                  border: `2px solid ${isActive ? ACCENT : 'rgba(197,242,158,.35)'}`,
                  borderRadius: 18,
                  padding: '18px 14px',
                  textAlign: 'center',
                  boxShadow: isActive ? '0 0 22px rgba(197,242,158,.35)' : 'none',
                }}
              >
                <div style={{ fontSize: 38 }}>{item.icon || String(index + 1)}</div>
                <div style={{ fontSize: 21, fontWeight: 700, marginTop: 6, lineHeight: 1.15 }}>{item.label}</div>
                {item.detail && <div style={{ fontSize: 14, color: MUTED, marginTop: 6, lineHeight: 1.25 }}>{item.detail}</div>}
              </div>
              {index < items.length - 1 && (
                <div style={{ fontSize: 28, color: ACCENT, opacity: clamp(revealed * count - index) }}>→</div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Arrow({ arrow, actor, t, frame }: { arrow: LessonArrow; actor: LessonActor; t: number; frame: number }) {
  if (t < arrow.start) return null;
  const visible = t <= arrow.end;
  const grow = clamp((t - arrow.start) / 0.08);
  const pos = actorPosition(actor, t);
  const length = 110 * grow;
  const mag = Math.hypot(arrow.dx, arrow.dy) || 1;
  const ux = arrow.dx / mag;
  const uy = arrow.dy / mag;
  const x1 = pos.x;
  const y1 = pos.y;
  return (
    <div
      style={{
        position: 'absolute',
        left: `${x1}%`,
        top: `${y1}%`,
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
            // Sit beside the shaft, never on top of it or the arrowhead.
            left: Math.abs(ux) >= Math.abs(uy) ? ux * (46 + length / 2) - 60 : ux * (46 + length / 2) + 16,
            top: Math.abs(ux) >= Math.abs(uy) ? uy * (46 + length / 2) - 38 : uy * (46 + length / 2) - 11,
            width: 120,
            textAlign: Math.abs(ux) >= Math.abs(uy) ? 'center' : 'left',
            fontSize: 18,
            fontWeight: 700,
            color: '#ffd166',
            opacity: frame >= 0 ? 1 : 0,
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
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 10 }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 34, margin: 0, textAlign: 'center' }}>{lesson.headline}</h2>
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
              <div style={{ fontSize: 64, lineHeight: 1 }}>{actor.emoji || '●'}</div>
              <div style={{ fontSize: 17, fontWeight: 700, marginTop: 2 }}>{actor.label}</div>
            </div>
          );
        })}
        {lesson.arrows.map((arrow) => {
          const actor = lesson.actors.find((item) => item.id === arrow.actorId);
          return actor ? <Arrow key={arrow.id} arrow={arrow} actor={actor} t={t} frame={frame} /> : null;
        })}
      </div>
    </div>
  );
}

function Equation({ lesson, frame }: { lesson: Lesson; frame: number }) {
  const p = prog(frame, 4, 20);
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', justifyContent: 'center', alignItems: 'center', gap: 22 }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 30, margin: 0, color: MUTED, textAlign: 'center' }}>{lesson.headline}</h2>
      </Reveal>
      <div
        style={{
          fontSize: 76,
          fontWeight: 800,
          color: ACCENT,
          letterSpacing: 2,
          opacity: p,
          transform: `scale(${0.85 + p * 0.15})`,
          fontFamily: 'ui-monospace, Menlo, monospace',
        }}
      >
        {lesson.formula}
      </div>
      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', justifyContent: 'center', padding: '0 30px' }}>
        {lesson.items.map((item, index) => (
          <Reveal key={item.id} frame={frame} at={30 + index * 14}>
            <div style={{ background: CARD, border: '1px solid rgba(197,242,158,.4)', borderRadius: 14, padding: '10px 16px', textAlign: 'center', minWidth: 150 }}>
              <div style={{ fontSize: 26, fontWeight: 800, color: ACCENT }}>{item.icon} {item.label}</div>
              <div style={{ fontSize: 15, color: MUTED, marginTop: 2 }}>{item.detail}</div>
            </div>
          </Reveal>
        ))}
      </div>
    </div>
  );
}

function Compare({ lesson, frame }: { lesson: Lesson; frame: number }) {
  const sides = (['left', 'right'] as const).map((side) => lesson.items.filter((item) => item.side === side));
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 16, justifyContent: 'center' }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 34, margin: 0, textAlign: 'center' }}>{lesson.headline}</h2>
      </Reveal>
      <div style={{ display: 'flex', gap: 22, padding: '0 40px' }}>
        {sides.map((items, sideIndex) => (
          <div key={sideIndex} style={{ flex: 1, display: 'grid', gap: 10, alignContent: 'start' }}>
            {items.map((item, index) => (
              <Reveal key={item.id} frame={frame} at={8 + sideIndex * 6 + index * 16}>
                <div
                  style={{
                    background: index === 0 ? ACCENT : CARD,
                    color: index === 0 ? '#12362c' : INK,
                    border: '1px solid rgba(197,242,158,.4)',
                    borderRadius: 14,
                    padding: '12px 16px',
                  }}
                >
                  <div style={{ fontSize: index === 0 ? 26 : 20, fontWeight: 700 }}>{item.icon} {item.label}</div>
                  {item.detail && <div style={{ fontSize: 15, opacity: 0.8, marginTop: 3 }}>{item.detail}</div>}
                </div>
              </Reveal>
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

function Recap({ lesson, frame }: { lesson: Lesson; frame: number }) {
  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 18, justifyContent: 'center', padding: '0 80px' }}>
      <Reveal frame={frame} at={0}>
        <h2 style={{ fontSize: 40, margin: 0 }}>{lesson.headline}</h2>
      </Reveal>
      {lesson.items.map((item, index) => {
        const at = 14 + index * 18;
        const check = prog(frame, at, 10);
        return (
          <Reveal key={item.id} frame={frame} at={at}>
            <div style={{ display: 'flex', gap: 16, alignItems: 'center', fontSize: 26 }}>
              <span
                style={{
                  width: 38, height: 38, borderRadius: 19, background: ACCENT, color: '#12362c',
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
  const takeawayAt = durationFrames * 0.62;

  let body: ReactNode;
  switch (lesson.template) {
    case 'hook': body = <Hook lesson={lesson} frame={frame} />; break;
    case 'steps': body = <Steps lesson={lesson} frame={frame} durationFrames={durationFrames} />; break;
    case 'stage': body = <Stage lesson={lesson} frame={frame} durationFrames={durationFrames} />; break;
    case 'equation': body = <Equation lesson={lesson} frame={frame} />; break;
    case 'compare': body = <Compare lesson={lesson} frame={frame} />; break;
    default: body = <Recap lesson={lesson} frame={frame} />;
  }

  return (
    <AbsoluteFill
      style={{
        background: 'linear-gradient(135deg, #12302a, #1b4538)',
        color: INK,
        fontFamily: 'DM Sans, Inter, system-ui, sans-serif',
        opacity: fade,
      }}
    >
      <div style={{ position: 'absolute', top: 20, left: 32, right: 32, display: 'flex', justifyContent: 'space-between', fontSize: 13, letterSpacing: 2, color: MUTED }}>
        <span>{scene.title.toUpperCase()}</span>
        <span>{String(scene.order).padStart(2, '0')}</span>
      </div>
      <div style={{ position: 'absolute', top: 52, left: 0, right: 0, bottom: 118 }}>{body}</div>
      {lesson.takeaway && frame >= takeawayAt && (
        <Reveal
          frame={frame}
          at={takeawayAt}
          style={{ position: 'absolute', left: 0, right: 0, bottom: 82, display: 'flex', justifyContent: 'center' }}
        >
          <div style={{ background: '#ffd166', color: '#2a2200', borderRadius: 999, padding: '7px 20px', fontSize: 18, fontWeight: 700 }}>
            💡 {lesson.takeaway}
          </div>
        </Reveal>
      )}
      <div
        style={{
          position: 'absolute', left: 40, right: 40, bottom: 22, padding: '10px 18px', borderRadius: 12,
          background: 'rgba(8,24,20,.78)', textAlign: 'center', fontSize: 18, lineHeight: 1.3,
        }}
      >
        {scene.narration}
      </div>
    </AbsoluteFill>
  );
}
