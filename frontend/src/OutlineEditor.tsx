import { ChevronDown, ChevronUp, Clapperboard, Loader2, Plus, Trash2 } from 'lucide-react';
import type { LessonTemplate, Outline, OutlineScene } from './types';

export const TEMPLATE_META: Record<LessonTemplate, { icon: string; label: string; hint: string }> = {
  hook: { icon: '❓', label: 'Hook question', hint: 'Opens with a curious question' },
  steps: { icon: '🔗', label: 'Step-by-step flow', hint: 'A short ordered process' },
  stage: { icon: '🎬', label: 'Animated demo', hint: 'Objects move, arrows show forces' },
  equation: { icon: '➗', label: 'Formula', hint: 'A rule with its parts explained' },
  compare: { icon: '⚖️', label: 'Comparison', hint: 'Two sides, side by side' },
  recap: { icon: '✅', label: 'Recap', hint: 'The key takeaways' },
};

type Props = {
  outline: Outline;
  duration: number;
  busy: boolean;
  onChange: (outline: Outline) => void;
  onPatchScene: (index: number, patch: Partial<OutlineScene>) => void;
  onMove: (index: number, direction: -1 | 1) => void;
  onRemove: (index: number) => void;
  onAdd: () => void;
  onCreate: () => void;
  onBack?: () => void;
};

/** Step 2: review and edit the scene plan before any scene is written. */
export function OutlineEditor({ outline, duration, busy, onChange, onPatchScene, onMove, onRemove, onAdd, onCreate, onBack }: Props) {
  return (
    <div className="outline">
      <div className="outline-hero">
        <div className="eyebrow-dark">Title</div>
        <input
          className="outline-title"
          aria-label="Title"
          value={outline.title}
          onChange={(event) => onChange({ ...outline, title: event.target.value })}
        />
        <div className="stat-row">
          <span className="pill">{outline.scenes.length} scenes</span>
          <span className="pill">about {duration}s</span>
          <span className="pill">{outline.flowType.replace('-', ' ')}</span>
        </div>
      </div>

      <details className="x-fold">
        <summary><span>Advanced: how it is taught<small>teaching level, presenter, setting</small></span></summary>
        <div className="x-fold-body">
        <div className="setup-grid">
          <div className="setup-card">
            <label className="f-label" htmlFor="o-level">Teaching level</label>
            <p className="setup-help">Vocabulary, pace, analogies and depth for this audience.</p>
            <textarea id="o-level" className="f-area" rows={5} value={outline.teachingLevel || ''} onChange={(event) => onChange({ ...outline, teachingLevel: event.target.value })} />
          </div>
          <div className="setup-card">
            <label className="f-label" htmlFor="o-presenter">Presenter character</label>
            <p className="setup-help">Appears in every scene. Describe looks, clothes and voice.</p>
            <textarea id="o-presenter" className="f-area" rows={5} value={outline.presenter || ''} onChange={(event) => onChange({ ...outline, presenter: event.target.value })} />
          </div>
          <div className="setup-card">
            <label className="f-label" htmlFor="o-setting">Setting</label>
            <p className="setup-help">The one place where every scene is set.</p>
            <textarea id="o-setting" className="f-area" rows={5} value={outline.setting || ''} onChange={(event) => onChange({ ...outline, setting: event.target.value })} />
          </div>
        </div>
              </div>
      </details>

      <section>
        <div className="block-title">
          <b>Scenes</b>
          <small>Each scene teaches exactly one idea. Reorder, rename or change its type.</small>
        </div>
        <div className="scene-flow">
          {outline.scenes.map((scene, index) => (
            <div className="scene-row" key={scene.id}>
              <div className="rail">
                <span className="num">{String(index + 1).padStart(2, '0')}</span>
                <span className="line" />
              </div>
              <div className="card-body">
                <div className="top">
                  <input
                    className="title-input"
                    aria-label={`Scene ${index + 1} title`}
                    value={scene.title}
                    onChange={(event) => onPatchScene(index, { title: event.target.value })}
                  />
                  <span className="template-chip" title={TEMPLATE_META[scene.template].hint}>
                    <span aria-hidden="true">{TEMPLATE_META[scene.template].icon}</span>
                    <select
                      className="f-select"
                      aria-label={`Scene ${index + 1} type`}
                      value={scene.template}
                      onChange={(event) => onPatchScene(index, { template: event.target.value as LessonTemplate })}
                    >
                      {(Object.keys(TEMPLATE_META) as LessonTemplate[]).map((key) => (
                        <option key={key} value={key}>{TEMPLATE_META[key].label}</option>
                      ))}
                    </select>
                  </span>
                  <span className="scene-tools">
                    <button className="btn btn-ghost btn-icon" aria-label="Move up" disabled={index === 0} onClick={() => onMove(index, -1)}><ChevronUp size={15} /></button>
                    <button className="btn btn-ghost btn-icon" aria-label="Move down" disabled={index === outline.scenes.length - 1} onClick={() => onMove(index, 1)}><ChevronDown size={15} /></button>
                    <button className="btn btn-ghost btn-icon btn-danger" aria-label="Remove scene" disabled={outline.scenes.length <= 2} onClick={() => onRemove(index)}><Trash2 size={14} /></button>
                  </span>
                </div>
                <input
                  className="goal-input"
                  aria-label={`Scene ${index + 1} goal`}
                  placeholder="What should the viewer understand after this scene?"
                  value={scene.goal}
                  onChange={(event) => onPatchScene(index, { goal: event.target.value })}
                />
              </div>
            </div>
          ))}
        </div>
      </section>

      <div className="outline-bar">
        <p>Happy with the plan? Writing every scene and its voice-over takes about a minute.</p>
        <div className="row">
          {onBack && <button className="btn btn-ghost" onClick={onBack} disabled={busy}>Back</button>}
          <button className="btn btn-ghost" onClick={onAdd} disabled={outline.scenes.length >= 30}><Plus size={15} /> Add scene</button>
          <button className="btn btn-solid btn-lg" disabled={busy} onClick={onCreate}>
            {busy ? <Loader2 className="spin" size={16} /> : <Clapperboard size={16} />}
            {busy ? 'Writing your scenes…' : 'Create my scenes'}
          </button>
        </div>
      </div>
    </div>
  );
}
