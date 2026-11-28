import { Film, FileText, Loader2 } from 'lucide-react';
import { useState } from 'react';
import { getAssetUrl } from './api';
import { useSceneVideos } from './SceneVideosContext';
import type { Scene } from './types';

/**
 * Inside the scene editor: write the video script for THIS scene, then generate its video.
 * Writing the script uses GPT only. The video is a paid Gemini call that only starts after a click and a confirmation.
 */
export function SceneVideoPanel({ scene }: { scene: Scene }) {
  const sv = useSceneVideos();
  const [quality, setQuality] = useState<'draft' | 'final'>('draft');
  const script = sv.scripts[scene.id];
  const url = sv.videos[scene.id];
  const result = sv.results[scene.id];
  const writing = sv.scriptStatus[scene.id] === 'loading';
  const rendering = sv.videoStatus[scene.id] === 'loading';
  const draftRes = sv.config?.draftResolution ?? '360p';
  const finalRes = sv.config?.resolution ?? '720p';
  const lowMatch = result?.speechMatch != null && result.speechMatch < 0.7;

  function generateVideo() {
    const res = quality === 'draft' ? draftRes : finalRes;
    const ok = window.confirm(
      `Generate the video for “${scene.title}” (${res}${sv.config ? `, ${sv.config.model}` : ''})?\n\n` +
      (script ? 'It will use the script above.\n' : 'No script was written yet, so one is written automatically first.\n') +
      'This is a paid API call and runs only because you clicked the button.',
    );
    if (ok) void sv.runVideo(scene, quality);
  }

  return (
    <div className="scene-video">
      <div className="scene-video-head">
        <span className="pill pill-dark">{sv.config?.model ?? 'video model'}</span>
        <span className="pill pill-warm">video is paid</span>
        <span className="muted" style={{ fontSize: 12 }}>One short clip, with the narrator speaking this scene.</span>
      </div>

      <div>
        <div className="row-between" style={{ marginBottom: 6 }}>
          <label htmlFor={`sv-script-${scene.id}`} style={{ margin: 0 }}>Video script for this scene</label>
          <button className={`btn btn-sm ${script ? 'btn-ghost' : 'btn-soft'}`} onClick={() => void sv.writeScript(scene)} disabled={writing || rendering}>
            {writing ? <Loader2 className="spin" size={14} /> : <FileText size={14} />}
            {writing ? 'Writing…' : script ? 'Rewrite script' : 'Generate script'}
          </button>
        </div>
        <textarea
          id={`sv-script-${scene.id}`}
          className="mono-area"
          rows={script ? 9 : 3}
          disabled={!script}
          value={script ?? ''}
          placeholder="Click “Generate script” and GPT writes a detailed video prompt for this scene. You can edit it before making the video."
          onChange={(event) => sv.editScript(scene.id, event.target.value)}
          onBlur={() => void sv.saveScripts()}
        />
        {sv.scriptErrors[scene.id] && <p className="x-error" role="alert">{sv.scriptErrors[scene.id]}</p>}
      </div>

      <div className="row">
        <label className="inline-field" style={{ margin: 0 }}>
          <span className="muted" style={{ fontSize: 13 }}>Quality</span>
          <select className="f-select" style={{ height: 40, width: 'auto' }} value={quality} onChange={(event) => setQuality(event.target.value as 'draft' | 'final')}>
            <option value="draft">Draft · {draftRes} · cheaper</option>
            <option value="final">Final · {finalRes}</option>
          </select>
        </label>
        <button className="btn btn-solid" disabled={rendering || writing} onClick={generateVideo}>
          {rendering ? <Loader2 className="spin" size={15} /> : <Film size={15} />}
          {rendering ? 'Generating…' : url ? 'Regenerate video' : 'Generate video'}
        </button>
      </div>

      {rendering && <p className="note"><Loader2 className="spin" size={14} /><span>Generating the video for “{scene.title}”… this can take a few minutes. You can keep working.</span></p>}
      {sv.videoErrors[scene.id] && <p className="x-error" role="alert">{sv.videoErrors[scene.id]}</p>}

      {url && (
        <div className="f-group">
          <div className="video-frame"><video key={url} src={getAssetUrl(url)} controls playsInline /></div>
          {result && (
            <div className="check-line">
              {result.quality === 'draft' ? 'Draft quality. ' : ''}
              {result.speechMatch == null ? 'Speech check unavailable.' : <>Speech check: <b>{Math.round(result.speechMatch * 100)}%</b> match with the script.</>}
              {lowMatch && <b style={{ color: '#b42318' }}> The narrator did not say it clearly; regenerate this scene.</b>}
              {result.transcript && <details><summary>What the narrator said</summary>{result.transcript}</details>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
