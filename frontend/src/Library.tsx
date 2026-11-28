import { useEffect, useState } from 'react';
import { Clapperboard, Film, FolderOpen, Search, Trash2 } from 'lucide-react';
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
  if (entries.length === 0 && full.length === 0 && !sceneMerged) return <p className="note">No AI videos have been generated here yet.</p>;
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
  const [query, setQuery] = useState('');
  const [onlyVideos, setOnlyVideos] = useState(false);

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

  const shown = (items || []).filter((item) =>
    (!onlyVideos || item.hasVideo) && `${item.title} ${item.audience}`.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <section className="library">
      <div className="x-page-head">
        <h1>My videos</h1>
        <p>Everything you have made is saved here. Open a video to keep editing, watch it, or take its quiz.</p>
      </div>
      {items && items.length > 0 && (
        <div className="library-tools">
          <label className="library-search">
            <Search size={16} />
            <input type="search" placeholder="Search your videos" value={query} onChange={(event) => setQuery(event.target.value)} aria-label="Search videos" />
          </label>
          <button className="x-chip" aria-pressed={onlyVideos} onClick={() => setOnlyVideos((value) => !value)}><Film size={14} /> With AI videos</button>
          <span className="muted" style={{ fontSize: 13 }}>{shown.length} of {items.length}</span>
        </div>
      )}
      {error && <p className="note note-error" style={{ marginBottom: 14 }}>{error}</p>}
      {items && items.length === 0 && (
        <div className="library-empty">
          <Clapperboard size={30} />
          <h3>Nothing saved yet</h3>
          <p>Plan and create an explainer video and it will show up here.</p>
        </div>
      )}
      {items && items.length > 0 && shown.length === 0 && <p className="x-help" style={{ marginTop: 18 }}>No videos match. Try a different search.</p>}
      <div className="library-grid">
        {shown.map((item) => (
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
