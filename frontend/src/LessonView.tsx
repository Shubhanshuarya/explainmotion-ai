import type { ReactNode } from 'react';
import { Copy, Download, EllipsisVertical, Film, HelpCircle, Pencil, Play, Plus } from 'lucide-react';
import { Stepper } from './TopBar';
import type { Scene, Storyboard } from './types';

export type Tab = 'watch' | 'edit' | 'quiz' | 'video';

type Props = {
  board: Storyboard;
  tab: Tab;
  onTab: (tab: Tab) => void;
  active: Scene | null;
  onSelectScene: (id: string) => void;
  onNew: () => void;
  onExportGif: () => void;
  onCopyJson: () => void;
  watch: ReactNode;
  download: ReactNode;
  edit: ReactNode;
  quiz: ReactNode;
  video: ReactNode;
};

const TABS: { id: Tab; label: string; icon: ReactNode; intro: string; tag?: string }[] = [
  { id: 'edit', label: 'Edit scenes', icon: <Pencil size={17} />, intro: 'Change what the narrator says or what appears on screen. For any scene you can also write a video script and generate its video. Changes save automatically.' },
  { id: 'video', label: 'AI video', icon: <Film size={17} />, tag: 'paid', intro: 'Optional: make one animated video for the whole lesson with Gemini. It only runs when you click and confirm.' },
  { id: 'watch', label: 'Watch', icon: <Play size={17} />, intro: 'Play your scenes. Each scene explains one idea with a voice and captions.' },
  { id: 'quiz', label: 'Quiz', icon: <HelpCircle size={17} />, intro: 'Check what was learned with a few simple questions about these scenes.' },
];

/** The finished lesson: one task per tab. */
export function LessonView({ board, tab, onTab, active, onSelectScene, onNew, onExportGif, onCopyJson, watch, download, edit, quiz, video }: Props) {
  const current = TABS.find((item) => item.id === tab)!;
  return (
    <div>
      <Stepper current={2} />
      <div className="x-lesson-head">
        <div>
          <h1>{board.title}</h1>
          <div className="x-meta">
            <span className="pill">{board.scenes.length} scenes</span>
            <span className="pill">{board.totalDuration}s</span>
            <span className="pill">{board.targetAudience}</span>
          </div>
        </div>
        <div className="x-head-actions">
          <button className="btn btn-ghost" onClick={onNew}><Plus size={16} /> New lesson</button>
          <details className="x-more">
            <summary className="btn btn-ghost btn-icon" style={{ width: 42, height: 42 }} aria-label="More options"><EllipsisVertical size={17} /></summary>
            <div className="x-more-menu">
              <button onClick={onExportGif}><Download size={15} /> Download as GIF</button>
              <button onClick={onCopyJson}><Copy size={15} /> Copy lesson data (JSON)</button>
            </div>
          </details>
        </div>
      </div>

      <div className="x-tabs" role="tablist" aria-label="Lesson sections">
        {TABS.map((item) => (
          <button key={item.id} role="tab" className="x-tab" aria-selected={tab === item.id} onClick={() => onTab(item.id)}>
            {item.icon}{item.label}{item.tag && <span className="tag">{item.tag}</span>}
          </button>
        ))}
      </div>
      <p className="x-intro">{current.intro}</p>

      {/* The player and the editor only exist while their tab is open (so nothing keeps playing in the background);
          the quiz and the AI video panels stay mounted so their work is not lost when you switch tabs. */}
      {tab === 'watch' && (
        <div className="x-watch">
          {watch}
          <div className="x-strip" role="group" aria-label="Jump to a scene">
            <span className="label">Scenes</span>
            {board.scenes.map((scene, index) => (
              <button key={scene.id} className="x-pip" title={scene.title} aria-label={`Scene ${index + 1}: ${scene.title}`} aria-current={active?.id === scene.id} onClick={() => onSelectScene(scene.id)}>
                {index + 1}
              </button>
            ))}
          </div>
          {download}
        </div>
      )}
      {tab === 'edit' && edit}
      <div className="x-panel x-quiz-wrap" hidden={tab !== 'quiz'}>{quiz}</div>
      <div className="x-panel x-video-wrap" hidden={tab !== 'video'}>{video}</div>
    </div>
  );
}
