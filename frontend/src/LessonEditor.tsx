import type { Lesson } from './types';

type Props = { lesson: Lesson; onChange: (lesson: Lesson) => void };

/** Edits the real teaching content of a scene; the preview re-renders instantly. */
export function LessonEditor({ lesson, onChange }: Props) {
  const set = (patch: Partial<Lesson>) => onChange({ ...lesson, ...patch });
  const labelFor = lesson.template === 'equation' ? 'Terms (symbol · meaning)' : lesson.template === 'compare' ? 'Comparison points' : 'Steps / points';
  return (
    <>
      <label>ON-SCREEN HEADLINE</label>
      <input value={lesson.headline} onChange={(event) => set({ headline: event.target.value })} />
      {(lesson.template === 'hook' || lesson.subline) && (
        <>
          <label>SUPPORTING LINE</label>
          <input value={lesson.subline} onChange={(event) => set({ subline: event.target.value })} />
        </>
      )}
      {(lesson.template === 'equation' || lesson.formula) && (
        <>
          <label>FORMULA</label>
          <input value={lesson.formula || ''} onChange={(event) => set({ formula: event.target.value })} />
        </>
      )}
      {lesson.items.length > 0 && (
        <>
          <label>{labelFor.toUpperCase()}</label>
          <div className="scene-label-list">
            {lesson.items.map((item) => (
              <div key={item.id} className="lesson-row">
                <input
                  className="lesson-emoji"
                  aria-label="Icon"
                  value={item.icon}
                  onChange={(event) => set({ items: lesson.items.map((i) => (i.id === item.id ? { ...i, icon: event.target.value } : i)) })}
                />
                <input
                  aria-label="Label"
                  value={item.label}
                  onChange={(event) => set({ items: lesson.items.map((i) => (i.id === item.id ? { ...i, label: event.target.value } : i)) })}
                />
                <input
                  aria-label="Detail"
                  placeholder="Detail"
                  value={item.detail}
                  onChange={(event) => set({ items: lesson.items.map((i) => (i.id === item.id ? { ...i, detail: event.target.value } : i)) })}
                />
              </div>
            ))}
          </div>
        </>
      )}
      {lesson.actors.length > 0 && (
        <>
          <label>ANIMATED OBJECTS</label>
          <div className="scene-label-list">
            {lesson.actors.map((actor) => (
              <div key={actor.id} className="lesson-row">
                <input
                  className="lesson-emoji"
                  aria-label="Emoji"
                  value={actor.emoji}
                  onChange={(event) => set({ actors: lesson.actors.map((a) => (a.id === actor.id ? { ...a, emoji: event.target.value } : a)) })}
                />
                <input
                  aria-label="Object label"
                  value={actor.label}
                  onChange={(event) => set({ actors: lesson.actors.map((a) => (a.id === actor.id ? { ...a, label: event.target.value } : a)) })}
                />
              </div>
            ))}
            {lesson.arrows.map((arrow) => (
              <input
                key={arrow.id}
                aria-label="Arrow label"
                value={arrow.label}
                placeholder="Arrow label"
                onChange={(event) => set({ arrows: lesson.arrows.map((a) => (a.id === arrow.id ? { ...a, label: event.target.value } : a)) })}
              />
            ))}
          </div>
        </>
      )}
      <label>EXPLANATION UNDER THE HEADLINE</label>
      <input value={lesson.explain || ''} onChange={(event) => set({ explain: event.target.value })} />
      <label>REAL-LIFE EXAMPLE</label>
      <input value={lesson.example || ''} onChange={(event) => set({ example: event.target.value })} />
      <label>KEY TAKEAWAY</label>
      <input value={lesson.takeaway} onChange={(event) => set({ takeaway: event.target.value })} />
    </>
  );
}
