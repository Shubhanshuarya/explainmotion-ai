import { useEffect, useState } from 'react';
import { Film, Layers, Loader2 } from 'lucide-react';
import { generateSceneVideo, getAssetUrl, getVideoConfig, mergeSceneVideos, type SceneVideoResult } from './api';
import type { Scene, Storyboard } from './types';

type Status = 'idle' | 'loading' | 'error';
type Quality = 'draft' | 'final';

/**
 * Scene-wise AI video (one clip per scene). Paid, so it is generated ONLY when the user clicks a button and confirms.
 */
export function GenerateVideoPanel({
  board,
  active,
  initialVideos = {},
  initialPresenter = null,
  initialMerged = null,
  onResultId,
}: {
  board: Storyboard;
  active: Scene;
  initialVideos?: Record<string, string>;
  initialPresenter?: string | null;
  initialMerged?: string | null;
  onResultId?: (resultId: string) => void;
}) {
  const [videos, setVideos] = useState<Record<string, string>>(initialVideos);
  const [results, setResults] = useState<Record<string, SceneVideoResult>>({});
  const [status, setStatus] = useState<Record<string, Status>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [presenter, setPresenter] = useState<string | null>(initialPresenter);
  const [merged, setMerged] = useState<{ url: string; seconds?: number; scenes?: number } | null>(initialMerged ? { url: initialMerged } : null);
  const [merging, setMerging] = useState(false);
  const [mergeError, setMergeError] = useState('');
  const [config, setConfig] = useState<{ model: string; resolution: string; draftResolution: string } | null>(null);

  useEffect(() => {
    getVideoConfig().then(setConfig).catch(() => setConfig(null));
  }, []);

  async function run(scene: Scene, quality: Quality) {
    setStatus((s) => ({ ...s, [scene.id]: 'loading' }));
    setErrors((e) => ({ ...e, [scene.id]: '' }));
    try {
      const result = await generateSceneVideo(board, scene.id, quality);
      // cache-bust so a regenerated clip replaces the previous one in the player
      setVideos((v) => ({ ...v, [scene.id]: `${result.videoUrl}?t=${Date.now()}` }));
      setResults((r) => ({ ...r, [scene.id]: result }));
      setMerged(null); // a regenerated scene makes the joined video out of date
      if (result.resultId && result.resultId !== board.resultId) onResultId?.(result.resultId);
      if (result.presenterImageUrl) setPresenter(`${result.presenterImageUrl}?t=${Date.now()}`);
      setStatus((s) => ({ ...s, [scene.id]: 'idle' }));
    } catch (cause) {
      setStatus((s) => ({ ...s, [scene.id]: 'error' }));
      setErrors((e) => ({ ...e, [scene.id]: cause instanceof Error ? cause.message : 'Video generation failed.' }));
    }
  }

  function confirmed(quality: Quality) {
    const res = quality === 'draft' ? config?.draftResolution ?? '360p' : config?.resolution ?? '720p';
    return window.confirm(
      `Generate 1 AI video clip (${res}${config ? `, ${config.model}` : ''}) for “${active.title}”?\n\n` +
      'This is a paid API call and runs only because you clicked the button.',
    );
  }

  const sceneCount = board.scenes.length;
  const withVideo = board.scenes.filter((scene) => videos[scene.id]).length;
  const allReady = sceneCount > 0 && withVideo === sceneCount;

  async function mergeAll() {
    if (!board.resultId || !allReady) return;
    setMerging(true);
    setMergeError('');
    try {
      const result = await mergeSceneVideos(board.resultId, board.scenes.map((scene) => scene.id));
      setMerged({ url: `${result.url}?t=${Date.now()}`, seconds: result.seconds, scenes: result.sceneCount });
    } catch (cause) {
      setMergeError(cause instanceof Error ? cause.message : 'The scene videos could not be joined.');
    } finally {
      setMerging(false);
    }
  }

  const current = status[active.id] || 'idle';
  const url = videos[active.id];
  const result = results[active.id];
  const lowMatch = result?.speechMatch != null && result.speechMatch < 0.7;

  return (
    <div className="block">
      <div className="block-title">
        <b>2 · Video for “{active.title}”</b>
        <span className="row">
          <span className="pill pill-dark">{config?.model ?? 'video model'}</span>
          <span className="pill pill-warm">paid</span>
        </span>
      </div>
      <p className="note" style={{ marginBottom: 14 }}>
        <span>One clip per scene, with the presenter's picture and speech together. Pick a scene in the editor above, then generate. It only runs when you click and confirm.</span>
      </p>

      {presenter && (
        <div className="presenter-ref" style={{ marginBottom: 14 }}>
          <img src={getAssetUrl(presenter)} alt="Presenter reference" />
          <small>Presenter reference image, sent with every scene so the character stays the same.</small>
        </div>
      )}

      {url ? (
        <div className="video-frame"><video key={url} src={getAssetUrl(url)} controls playsInline /></div>
      ) : (
        <div className="video-empty"><div><Film size={24} /><div>No video for this scene yet.</div></div></div>
      )}

      {result && (
        <div className="check-line">
          {result.quality === 'draft' ? 'Draft quality · ' : ''}
          {result.speechMatch == null
            ? 'Speech check unavailable.'
            : <>Speech check: <b>{Math.round(result.speechMatch * 100)}%</b> match with the script.</>}
          {lowMatch && <b style={{ color: '#a43b2e' }}> The presenter did not say the script clearly; regenerate this scene.</b>}
          {result.transcript && <details><summary>What the presenter said</summary>{result.transcript}</details>}
        </div>
      )}
      {current === 'loading' && (
        <p className="note" style={{ marginTop: 12 }}><Loader2 className="spin" size={14} /><span>Generating video for “{active.title}”… this can take a few minutes.</span></p>
      )}
      {errors[active.id] && <p className="note note-error" role="alert" style={{ marginTop: 12 }}>{errors[active.id]}</p>}

      <div className="row" style={{ marginTop: 14 }}>
        <button className="btn btn-ghost" disabled={current === 'loading'} onClick={() => confirmed('draft') && run(active, 'draft')}>
          <Film size={15} /> Draft · {config?.draftResolution ?? '360p'} · cheaper
        </button>
        <button className="btn btn-solid" disabled={current === 'loading'} onClick={() => confirmed('final') && run(active, 'final')}>
          <Film size={15} /> {url ? 'Regenerate' : 'Generate'} final · {config?.resolution ?? '720p'}
        </button>
      </div>

      <div className="block" style={{ marginTop: 16, background: 'var(--em-field)' }}>
        <div className="block-title">
          <b>3 · Join all scene videos into one</b>
          <span className="pill">{withVideo} of {sceneCount} scenes ready</span>
        </div>
        <div className="speech-meter" aria-hidden="true" style={{ marginBottom: 12 }}>
          <span style={{ width: `${sceneCount ? (withVideo / sceneCount) * 100 : 0}%` }} />
        </div>
        <div className="row">
          <button className="btn btn-solid" disabled={!allReady || merging || !board.resultId} onClick={mergeAll}>
            {merging ? <Loader2 className="spin" size={15} /> : <Layers size={15} />}
            {merging ? 'Joining…' : 'Join all scene videos'}
          </button>
          <span className="muted" style={{ fontSize: 11.5 }}>
            {allReady
              ? 'Free and instant. Nothing is sent to Gemini.'
              : `Generate a video for each scene first. ${sceneCount - withVideo} scene${sceneCount - withVideo === 1 ? '' : 's'} still to go.`}
          </span>
        </div>
        {mergeError && <p className="note note-error" role="alert" style={{ marginTop: 12 }}>{mergeError}</p>}
        {merged && (
          <div style={{ marginTop: 14 }} className="f-group">
            <div className="video-frame"><video key={merged.url} src={getAssetUrl(merged.url)} controls playsInline /></div>
            <div className="row-between">
              <span className="muted" style={{ fontSize: 11.5 }}>
                {merged.scenes ? `${merged.scenes} scenes · ` : ''}{merged.seconds ? `${merged.seconds}s · ` : ''}saved in the Library and in generated_videos
              </span>
              <a className="btn btn-ghost btn-sm" href={getAssetUrl(merged.url)} download="all-scenes.mp4">Download</a>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
