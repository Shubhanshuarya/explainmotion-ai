import { useRef, useState } from 'react';
import { getAssetUrl } from './api';
import type { FullVideoPartResult } from './types';

/** Plays the video's parts back to back, so two 15 s videos feel like one. */
export function PartsPlayer({ parts }: { parts: FullVideoPartResult[] }) {
  const [index, setIndex] = useState(0);
  const video = useRef<HTMLVideoElement>(null);
  const keepPlaying = useRef(false);
  if (parts.length === 0) return null;
  const current = parts[Math.min(index, parts.length - 1)];
  const total = parts.reduce((sum, part) => sum + part.clipSeconds, 0);

  function go(next: number, autoplay: boolean) {
    keepPlaying.current = autoplay;
    setIndex(next);
  }

  return (
    <div>
      <div className="video-frame">
        <video
          ref={video}
          key={current.url}
          src={getAssetUrl(current.url)}
          controls
          playsInline
          autoPlay={keepPlaying.current}
          onPlay={() => { keepPlaying.current = true; }}
          onEnded={() => { if (index < parts.length - 1) go(index + 1, true); else keepPlaying.current = false; }}
        />
      </div>
      <div className="parts-bar">
        {parts.length > 1 ? (
          <>
            <span className="parts-jump" role="tablist" aria-label="Video parts">
              {parts.map((part, i) => (
                <button key={part.url} className={i === index ? 'active' : ''} role="tab" aria-selected={i === index} onClick={() => go(i, false)}>
                  {part.part}
                </button>
              ))}
            </span>
            <span className="muted" style={{ fontSize: 11.5 }}>Part {current.part} of {parts.length} · {total}s in total · plays on automatically</span>
          </>
        ) : (
          <span className="muted" style={{ fontSize: 11.5 }}>{total}s</span>
        )}
        <a href={getAssetUrl(current.url)} download={`part-${current.part}.mp4`}>Download{parts.length > 1 ? ` part ${current.part}` : ''}</a>
      </div>
      {parts.map((part) => part.speechMatch != null && (
        <div className="check-line" key={part.url}>
          {parts.length > 1 ? `Part ${part.part} · ` : ''}Speech check: <b>{Math.round(part.speechMatch * 100)}%</b> match with the script.
          {part.speechMatch < 0.7 && <b style={{ color: '#a43b2e' }}> The character did not say this clearly; regenerate.</b>}
          {part.transcript && <details><summary>What the character said</summary>{part.transcript}</details>}
        </div>
      ))}
    </div>
  );
}
