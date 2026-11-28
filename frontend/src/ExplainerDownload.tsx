import { useState } from 'react';
import { Download, Loader2 } from 'lucide-react';
import { exportStoryboard } from './api';
import type { Storyboard } from './types';

function fileName(title: string) {
  const slug = title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 60);
  return `${slug || 'explainer-video'}.mp4`;
}

/** Renders the explainer (all scenes, voice-over and captions) to a real MP4 file and saves it. Free: no Gemini call. */
export function ExplainerDownload({ board }: { board: Storyboard }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState('');

  async function download() {
    setBusy(true);
    setError('');
    setDone('');
    try {
      const blob = await exportStoryboard(board, 'mp4');
      const name = fileName(board.title);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = name;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
      setDone(`${name} · ${(blob.size / 1_000_000).toFixed(1)} MB`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'The video could not be created.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="f-group" style={{ marginTop: 14 }}>
      <div className="row-between">
        <div className="grow">
          <b style={{ font: "700 13px Manrope, sans-serif" }}>Download this video</b>
          <div className="muted" style={{ fontSize: 11.5, marginTop: 2 }}>
            An MP4 with every scene, the voice-over and the captions. Free, and it takes about a minute for each minute of video.
          </div>
        </div>
        <button className="btn btn-solid" disabled={busy} onClick={download}>
          {busy ? <Loader2 className="spin" size={15} /> : <Download size={15} />}
          {busy ? 'Creating your video…' : 'Download video (MP4)'}
        </button>
      </div>
      {busy && <p className="note"><Loader2 className="spin" size={14} /><span>Rendering {board.scenes.length} scenes with sound. Keep this page open; the download starts when it is ready.</span></p>}
      {done && <p className="note note-ok" role="status">Downloaded {done}</p>}
      {error && <p className="note note-error" role="alert">{error}</p>}
    </div>
  );
}
