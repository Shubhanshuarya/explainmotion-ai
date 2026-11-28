import { Clapperboard, FolderOpen, Plus } from 'lucide-react';

export type View = 'studio' | 'library';

export function TopBar({ view, onView, onNew }: { view: View; onView: (view: View) => void; onNew: () => void }) {
  return (
    <header className="x-top">
      <div className="x-top-in">
        <button className="x-brand" onClick={() => onView('studio')} aria-label="ExplainMotion AI home">
          <span className="x-logo"><Clapperboard size={19} /></span>
          <b>ExplainMotion <span className="x-ai">AI</span></b>
        </button>
        <nav className="x-nav" aria-label="Main">
          <button aria-current={view === 'studio' ? 'page' : undefined} onClick={() => onView('studio')}><Plus size={16} /><span>Create</span></button>
          <button aria-current={view === 'library' ? 'page' : undefined} onClick={() => onView('library')}><FolderOpen size={16} /><span>My videos</span></button>
        </nav>
      </div>
    </header>
  );
}

/** "Topic > Plan > Scenes": where the user is, at a glance. */
export function Stepper({ current }: { current: 0 | 1 | 2 }) {
  const steps = ['Topic', 'Plan', 'Scenes'];
  return (
    <ol className="x-steps" aria-label="Progress">
      {steps.map((label, index) => {
        const state = index < current ? 'done' : index === current ? 'current' : 'todo';
        return (
          <li key={label} className={`x-step ${state}`} aria-current={state === 'current' ? 'step' : undefined}>
            <span className="dot">{state === 'done' ? '✓' : index + 1}</span>
            <span className="lbl">{label}</span>
          </li>
        );
      })}
    </ol>
  );
}
