import { useEffect, useState } from 'react';
import { Clapperboard, Film, FolderOpen, Trash2 } from 'lucide-react';
import { deleteResult, getAssetUrl, getResult, listResults } from './api';
import { PartsPlayer } from './PartsPlayer';
import type { LoadedResult, ResultMeta } from './types';

function SavedVideos({ id }: { id: string }) {
  const [result, setResult] = useState<LoadedResult | null>(null);
  const [error, setError] = useState('');
  useEffect(() => {
    getResult(id).then(setResult).catch((cause) => setError(cause instanceof Error ? cause.message : 'Could not load videos.'));
  }, [id]);
  if (error) return <p className="note note-error">{error}</p>;
  if (!result) return <p className="note">Loading videos…</p>;
  const titles = new Map((result.storyboard?.scenes ?? []).map((scene, index) => [scene.id, `Scene ${index + 1}: ${scene.title}`]));
  const entries = Object.entries(result.videos).sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }));
  const full = result.fullVideo?.parts ?? [];
  const sceneMerged = result.sceneMerged;
  if (entries.length === 0 && full.length === 0 && !sceneMerged) return <p className="note">No videos saved for this lesson yet.</p>;
  return (
    <div className="library-videos">
      {full.length > 0 && (
        <figure>
          <figcaption>Single video · {result.fullVideo?.quality ?? 'draft'} quality</figcaption>
          <PartsPlayer parts={full} />
        </figure>
      )}
      {sceneMerged && (
        <figure>
          <figcaption>All scene videos joined into one</figcaption>
          <video src={getAssetUrl(sceneMerged)} controls preload="metadata" playsInline />
          <a href={getAssetUrl(sceneMerged)} download="all-scenes.mp4">Download</a>
        </figure>
      )}
      {entries.map(([sceneId, url]) => (
        <figure key={sceneId}>
          <figcaption>{titles.get(sceneId) ?? sceneId}</figcaption>
          <video src={getAssetUrl(url)} controls preload="metadata" playsInline />
          <a href={getAssetUrl(url)} download={`${sceneId}.mp4`}>Download</a>
        </figure>
      ))}
    </div>
  );
}

export function Library({ onOpen }: { onOpen: (id: string) => void }) {
  const [items, setItems] = useState<ResultMeta[] | null>(null);
  const [error, setError] = useState('');
  const [openVideos, setOpenVideos] = useState<string | null>(null);

  function refresh() {
    listResults().then(setItems).catch((cause) => setError(cause instanceof Error ? cause.message : 'Could not load the library.'));
  }
  useEffect(refresh, []);

  async function remove(item: ResultMeta) {
    if (!window.confirm(`Delete “${item.title}” and all its files (scenes, audio, videos, exports)?`)) return;
    try {
      await deleteResult(item.id);
      refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Delete failed.');
    }
  }

  return (
    <section className="library">
      <div className="library-head">
        <div>
          <h2>Library</h2>
          <p>Every lesson you have planned, saved as files in backend/results/.</p>
        </div>
        {items && items.length > 0 && <span className="pill">{items.length} saved</span>}
      </div>
      {error && <p className="note note-error" style={{ marginBottom: 14 }}>{error}</p>}
      {items && items.length === 0 && (
        <div className="library-empty">
          <Clapperboard size={30} />
          <h3>Nothing saved yet</h3>
          <p>Plan and create an explainer video and it will show up here.</p>
        </div>
      )}
      <div className="library-grid">
        {(items || []).map((item) => (
          <article className="library-card" key={item.id}>
            <div>
              <h3 className="title">{item.title}</h3>
              <div className="when">{new Date(item.updatedAt).toLocaleString()}</div>
            </div>
            <div className="stat-row">
              <span className="pill">{item.status === 'ready' ? `${item.sceneCount} scenes · ${item.totalDuration ?? '?'}s` : 'Outline only'}</span>
              <span className="pill">{item.audience}</span>
              {item.hasVideo && <span className="pill pill-dark"><Film size={11} /> {item.videoCount ?? 1} AI video{(item.videoCount ?? 1) === 1 ? '' : 's'}</span>}
            </div>
            <div className="actions">
              <button className="btn btn-solid btn-sm" onClick={() => onOpen(item.id)}><FolderOpen size={13} /> Open</button>
              {item.hasVideo && (
                <button className="btn btn-ghost btn-sm" onClick={() => setOpenVideos(openVideos === item.id ? null : item.id)}>
                  {openVideos === item.id ? 'Hide videos' : 'Watch videos'}
                </button>
              )}
              <span className="grow" />
              <button className="btn btn-ghost btn-icon btn-danger" onClick={() => remove(item)} aria-label="Delete" title="Delete"><Trash2 size={14} /></button>
            </div>
            {openVideos === item.id && <SavedVideos id={item.id} />}
          </article>
        ))}
      </div>
    </section>
  );
}
