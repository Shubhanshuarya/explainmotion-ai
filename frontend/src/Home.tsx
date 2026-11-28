import { useEffect, useState } from 'react';
import { ArrowRight, Check, ClipboardList, Film, Loader2, PenLine, Search, Sparkles } from 'lucide-react';
import { listResults } from './api';
import { Stepper } from './TopBar';
import type { ResultMeta } from './types';

const AUDIENCES: { label: string; value: string }[] = [
  { label: 'Young kids', value: 'Young children aged 5 to 8' },
  { label: 'School students', value: 'School students' },
  { label: 'Complete beginners', value: 'Complete beginners with no background' },
  { label: 'Professionals', value: 'Working professionals' },
];
const LENGTHS = [30, 60, 90, 120, 180];
const EXAMPLES = [
  'Explain how a rocket launches into space, step by step',
  'Explain the water cycle with everyday examples',
  'Explain how the internet delivers a web page to your screen',
];

type Props = {
  source: string;
  onSource: (value: string) => void;
  audience: string;
  onAudience: (value: string) => void;
  duration: number;
  onDuration: (value: number) => void;
  durationOk: boolean;
  busy: boolean;
  error: string;
  onPlan: () => void;
  onOpen: (id: string) => void;
  onSeeAll: () => void;
};

/** Step 1: say what to teach. Everything else is optional and has a sensible default. */
export function Home({ source, onSource, audience, onAudience, duration, onDuration, durationOk, busy, error, onPlan, onOpen, onSeeAll }: Props) {
  const [recent, setRecent] = useState<ResultMeta[]>([]);
  const preset = AUDIENCES.find((item) => item.value === audience);
  const ready = source.trim().length >= 20 && audience.trim().length > 0 && durationOk;

  useEffect(() => {
    listResults().then((items) => setRecent(items.filter((item) => item.status === 'ready').slice(0, 3))).catch(() => setRecent([]));
  }, []);

  return (
    <div className="x-home">
      <Stepper current={0} />
      <div className="x-page-head" style={{ margin: 0 }}>
        <h1>What do you want to teach today?</h1>
        <p>Describe a topic in a sentence or two. We plan short scenes, write the voice-over, and add a quiz.</p>
      </div>

      <form className="x-card" onSubmit={(event) => { event.preventDefault(); if (ready && !busy) onPlan(); }}>
        <div className="x-q">
          <label htmlFor="topic">Your topic</label>
          <textarea
            id="topic"
            className="x-topic"
            value={source}
            onChange={(event) => onSource(event.target.value)}
            placeholder="For example: Explain how a rocket launches into space, step by step"
          />
          <div className="x-chips" aria-label="Example topics">
            {EXAMPLES.map((example) => (
              <button type="button" key={example} className="x-chip" onClick={() => onSource(example)}>
                <Sparkles size={14} /> {example.replace(/^Explain /, '')}
              </button>
            ))}
          </div>
          {source.trim().length > 0 && source.trim().length < 20 && <p className="x-help bad">Add a little more detail, at least 20 characters.</p>}
        </div>

        <div className="x-q">
          <span className="x-q-label">Who is it for?</span>
          <div className="x-chips" role="group" aria-label="Audience">
            {AUDIENCES.map((item) => (
              <button type="button" key={item.value} className="x-chip" aria-pressed={audience === item.value} onClick={() => onAudience(item.value)}>
                {audience === item.value && <Check size={14} />} {item.label}
              </button>
            ))}
          </div>
          <input
            className="x-input"
            aria-label="Or describe your own audience"
            placeholder="Or describe your own audience, for example: nurses learning a new tool"
            value={preset ? '' : audience}
            onChange={(event) => onAudience(event.target.value)}
          />
          <p className="x-help">This decides the words, the examples and how deep we go.</p>
        </div>

        <div className="x-q">
          <label htmlFor="video-length">How long should the video be? <small>in seconds</small></label>
          <div className="x-seconds">
            <input
              id="video-length"
              className="x-input"
              type="number"
              inputMode="numeric"
              min={10}
              max={600}
              step={1}
              value={Number.isFinite(duration) && duration > 0 ? duration : ''}
              onChange={(event) => onDuration(Math.floor(Number(event.target.value)) || 0)}
              aria-describedby="video-length-help"
            />
            <span className="unit">seconds</span>
            <div className="x-chips" role="group" aria-label="Quick lengths">
              {LENGTHS.map((seconds) => (
                <button type="button" key={seconds} className="x-chip" style={{ padding: '8px 13px' }} aria-pressed={duration === seconds} onClick={() => onDuration(seconds)}>
                  {seconds}
                </button>
              ))}
            </div>
          </div>
          <p id="video-length-help" className={`x-help${durationOk ? '' : ' bad'}`}>
            {durationOk ? <>Seconds only: <b>60</b> is 1 minute, <b>120</b> is 2 minutes.</> : 'Enter a length between 10 and 600 seconds.'}
          </p>
        </div>

        {error && <div className="x-error" role="alert">{error}</div>}

        <div className="x-actions">
          <p>Next you can review and change the plan before anything is written.</p>
          <button type="submit" className="btn btn-solid btn-lg" disabled={!ready || busy}>
            {busy ? <Loader2 className="spin" size={18} /> : <ArrowRight size={18} />}
            {busy ? 'Planning your scenes…' : 'Plan my scenes'}
          </button>
        </div>
      </form>

      <div className="x-how" aria-label="How it works">
        <div><span className="ic"><ClipboardList size={18} /></span><b>1. Plan</b><span>We split your topic into short scenes. You can edit them.</span></div>
        <div><span className="ic"><PenLine size={18} /></span><b>2. Create</b><span>Each scene gets a clear explanation, visuals and a voice.</span></div>
        <div><span className="ic"><Film size={18} /></span><b>3. Watch</b><span>Play the scenes and download them as a video.</span></div>
        <div><span className="ic"><Search size={18} /></span><b>4. Quiz</b><span>Check what was learned with simple questions.</span></div>
      </div>

      {recent.length > 0 && (
        <section className="x-recent" aria-label="Recent lessons">
          <h2>Continue where you left off <button className="btn btn-ghost btn-sm" onClick={onSeeAll}>See all</button></h2>
          <div className="x-recent-grid">
            {recent.map((item) => (
              <button key={item.id} className="x-recent-card" onClick={() => onOpen(item.id)}>
                <b>{item.title}</b>
                <small>{item.sceneCount} scenes · {item.totalDuration ?? '?'}s · {item.audience}</small>
              </button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
