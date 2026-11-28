import { Layers, Loader2 } from 'lucide-react';
import { getAssetUrl } from './api';
import { useSceneVideos } from './SceneVideosContext';

/** Under the editor: unlocks when every scene has a video, joins them in order (free) and shows the result. */
export function SceneVideosJoin({ hasResult }: { hasResult: boolean }) {
  const sv = useSceneVideos();
  const left = sv.total - sv.readyCount;
  return (
    <section className="x-card scene-join" aria-label="Join all scene videos">
      <div className="row-between">
        <div>
          <h2 style={{ fontSize: 20 }}>Join all scene videos into one</h2>
          <p className="x-help" style={{ marginTop: 4 }}>
            Make a video for each scene above. When every scene has one, join them into a single video, in scene order.
          </p>
        </div>
        <span className="pill">{sv.readyCount} of {sv.total} scenes ready</span>
      </div>
      <div className="speech-meter" aria-hidden="true" style={{ margin: '14px 0' }}>
        <span style={{ width: `${sv.total ? (sv.readyCount / sv.total) * 100 : 0}%` }} />
      </div>
      <div className="row">
        <button className="btn btn-solid" disabled={!sv.allReady || sv.merging || !hasResult} onClick={() => void sv.mergeAll()}>
          {sv.merging ? <Loader2 className="spin" size={15} /> : <Layers size={15} />}
          {sv.merging ? 'Joining…' : 'Join all scene videos'}
        </button>
        <span className="muted" style={{ fontSize: 13 }}>
          {sv.allReady ? 'Free and instant. Nothing is sent to Gemini.' : `${left} scene${left === 1 ? '' : 's'} still need a video.`}
        </span>
      </div>
      {sv.mergeError && <p className="x-error" role="alert">{sv.mergeError}</p>}
      {sv.merged && (
        <div className="f-group" style={{ marginTop: 16 }}>
          <div className="video-frame"><video key={sv.merged.url} src={getAssetUrl(sv.merged.url)} controls playsInline /></div>
          <div className="row-between">
            <span className="muted" style={{ fontSize: 13 }}>
              {sv.merged.scenes ? `${sv.merged.scenes} scenes · ` : ''}{sv.merged.seconds ? `${sv.merged.seconds}s · ` : ''}saved in the Library and in generated_videos
            </span>
            <a className="btn btn-ghost btn-sm" href={getAssetUrl(sv.merged.url)} download="all-scenes.mp4">Download</a>
          </div>
        </div>
      )}
    </section>
  );
}
