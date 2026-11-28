import { useState } from 'react';
import { Layers, Video } from 'lucide-react';
import { FullVideoPanel } from './FullVideoPanel';
import { GenerateVideoPanel } from './GenerateVideoPanel';
import { ScriptPanel } from './ScriptPanel';
import type { FullScript, FullVideoManifest, MasterScript, Scene, Storyboard } from './types';

type Mode = 'single' | 'scene';

type Props = {
  board: Storyboard;
  active: Scene | null;
  loadedVideos: Record<string, string>;
  loadedPresenter: string | null;
  loadedMaster: MasterScript | null;
  loadedScript: FullScript | null;
  loadedVideo: FullVideoManifest | null;
  onResultId: (resultId: string) => void;
};

/** The AI video step: a single animated video for the whole topic, or one clip per scene. Both stay mounted. */
export function VideoStudio({ board, active, loadedVideos, loadedPresenter, loadedMaster, loadedScript, loadedVideo, onResultId }: Props) {
  const [mode, setMode] = useState<Mode>('single');
  return (
    <div className="f-group">
      <div className="seg" role="tablist" aria-label="Video mode">
        <button role="tab" aria-selected={mode === 'single'} onClick={() => setMode('single')}><Video size={14} /> Single video</button>
        <button role="tab" aria-selected={mode === 'scene'} onClick={() => setMode('scene')}><Layers size={14} /> Scene by scene</button>
      </div>

      <div hidden={mode !== 'single'}>
        <FullVideoPanel board={board} initialScript={loadedScript} initialVideo={loadedVideo} onResultId={onResultId} />
      </div>

      <div hidden={mode !== 'scene'}>
        <ScriptPanel board={board} initialScript={loadedMaster} />
        {active && (
          <div style={{ marginTop: 12 }}>
            <GenerateVideoPanel
              board={board}
              active={active}
              initialVideos={loadedVideos}
              initialPresenter={loadedPresenter}
              onResultId={onResultId}
            />
          </div>
        )}
      </div>
    </div>
  );
}
