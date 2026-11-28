import { useEffect, useState } from 'react';
import { Clapperboard, FileText, Film, Info, Link2, Loader2, Palette, Save } from 'lucide-react';
import { generateFullScript, generateFullVideo, getAssetUrl, getVideoConfig, mergeFullVideo, redrawPresenterImage, saveFullScript } from './api';
import { PartsPlayer } from './PartsPlayer';
import { MAX_SECONDS, MIN_SECONDS, splitFor } from './videoPlan';
import type { FullScript, FullVideoManifest, Storyboard } from './types';

const DRAFT_DOLLARS_PER_SECOND = 0.023; // listed 360p price; only an estimate
const SPEECH_WORDS_PER_SECOND = 2.3;

/**
 * ONE animated teaching video for the whole topic: one spoken script and one visual production prompt.
 * Step 1 (GPT): write the script. Step 2 (paid Gemini): render it, only after an explicit, confirmed click.
 */
export function FullVideoPanel({
  board,
  initialScript = null,
  initialVideo = null,
  seconds,
  onSecondsChange,
  onResultId,
}: {
  board: Storyboard;
  initialScript?: FullScript | null;
  initialVideo?: FullVideoManifest | null;
  /** The video length in seconds. It is shared with the "Video length" box of the source material. */
  seconds: number;
  onSecondsChange: (seconds: number) => void;
  onResultId?: (resultId: string) => void;
}) {
  const [script, setScript] = useState<FullScript | null>(initialScript);
  const [video, setVideo] = useState<FullVideoManifest | null>(initialVideo);
  const [writing, setWriting] = useState(false);
  const [rendering, setRendering] = useState(false);
  const [error, setError] = useState('');
  const [dirty, setDirty] = useState(false);
  const [joining, setJoining] = useState(false);
  const [drawing, setDrawing] = useState(false);
  const [newImage, setNewImage] = useState<string | null>(null);
  const [model, setModel] = useState('');

  useEffect(() => {
    getVideoConfig().then((config) => setModel(config.model)).catch(() => setModel(''));
  }, []);

  async function writeScript() {
    if (script && !window.confirm('Replace the current script (including your edits) with a new one?')) return;
    setWriting(true);
    setError('');
    try {
      const result = await generateFullScript(board, seconds);
      setScript(result.script);
      setVideo(null);
      setDirty(false);
      if (result.resultId !== board.resultId) onResultId?.(result.resultId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not write the script.');
    } finally {
      setWriting(false);
    }
  }

  async function saveEdits() {
    if (!script || !board.resultId) return;
    setError('');
    try {
      setScript(await saveFullScript(board.resultId, script));
      setDirty(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save the script.');
    }
  }

  async function renderVideo() {
    if (!script) return;
    if (dirty) {
      setError('Save your script edits first.');
      return;
    }
    const split = splitFor(script.totalSeconds);
    const estimate = (script.totalSeconds * DRAFT_DOLLARS_PER_SECOND).toFixed(2);
    const ok = window.confirm(
      `Generate the draft video (360p, ${script.totalSeconds} seconds)${model ? ` with ${model}` : ''}?\n\n` +
      (split.length > 1
        ? `Gemini makes at most 15 seconds per call, so this is ${split.length} videos (${split.slice(0, 6).join(' s, ')} s${split.length > 6 ? ', …' : ''}) that are joined into one video afterwards: ${split.length} paid calls.\nIf one part fails, the finished parts are kept and a second click pays only for the missing ones.\n`
        : 'This is a single paid call.\n') +
      `Estimated cost: roughly $${estimate}.\nIt runs only because you clicked the button.`,
    );
    if (!ok) return;
    setRendering(true);
    setError('');
    try {
      const manifest = await generateFullVideo(board, 'draft');
      setVideo(manifest);
      if (manifest.resultId !== board.resultId) onResultId?.(manifest.resultId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Video generation failed.');
    } finally {
      setRendering(false);
    }
  }

  async function joinParts() {
    if (!board.resultId) return;
    setJoining(true);
    setError('');
    try {
      const manifest = await mergeFullVideo(board.resultId);
      setVideo(manifest);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not join the videos.');
    } finally {
      setJoining(false);
    }
  }

  async function redrawCharacter() {
    if (!board.resultId || !script) return;
    setDrawing(true);
    setError('');
    try {
      const { presenterImage } = await redrawPresenterImage(board.resultId, script.presenter, script.setting);
      setNewImage(presenterImage);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not draw the character.');
    } finally {
      setDrawing(false);
    }
  }

  function edit(patch: Partial<FullScript>) {
    setScript((current) => current && { ...current, ...patch });
    setDirty(true);
  }

  const words = script ? script.spokenScript.trim().split(/\s+/).filter(Boolean).length : 0;
  const speechSeconds = Math.ceil(words / SPEECH_WORDS_PER_SECOND);
  const tooLong = script ? speechSeconds + 1 > script.totalSeconds : false;
  const fill = script ? Math.min(100, Math.round(((speechSeconds + 1) / script.totalSeconds) * 100)) : 0;
  const lengthOk = Number.isInteger(seconds) && seconds >= MIN_SECONDS && seconds <= MAX_SECONDS;
  const split = splitFor(script?.totalSeconds ?? seconds);

  return (
    <div className="f-group">
      <div className="block">
        <div className="block-title">
          <b>1 · Write the script</b>
          <span className="pill">GPT · no video yet</span>
        </div>
        <div className="row">
          <div>
            <label className="f-label" htmlFor="fv-length">Video length · seconds</label>
            <div className="seconds-input">
              <input
                id="fv-length"
                className="f-input"
                type="number"
                inputMode="numeric"
                min={MIN_SECONDS}
                max={MAX_SECONDS}
                step={1}
                style={{ width: 130 }}
                value={Number.isFinite(seconds) && seconds > 0 ? seconds : ''}
                onChange={(event) => onSecondsChange(Math.floor(Number(event.target.value)) || 0)}
              />
              <span>seconds</span>
            </div>
          </div>
          <div style={{ alignSelf: 'flex-end' }}>
            <button className={`btn ${script ? 'btn-soft' : 'btn-solid'}`} style={{ height: 44 }} disabled={writing || !lengthOk} onClick={writeScript}>
              {writing ? <Loader2 className="spin" size={15} /> : <FileText size={15} />}
              {script ? 'Rewrite the script' : 'Generate the video script'}
            </button>
          </div>
        </div>
        <p className={`note${lengthOk ? '' : ' note-error'}`} style={{ marginTop: 12 }}>
          <Info size={14} />
          <span>
            {!lengthOk
              ? <>Enter a length between {MIN_SECONDS} and {MAX_SECONDS} seconds. This box is the same as the video length in the source material.</>
              : <>
                Type the length in <b>seconds only</b> (60 = 1 minute, 120 = 2 minutes). Gemini makes at most 15 seconds per call, so{' '}
                {split.length === 1
                  ? <>this is <b>one video</b> from one call.</>
                  : <>this is made as <b>{split.length} parts</b> ({split.slice(0, 4).join(' s + ')} s{split.length > 4 ? ' + …' : ''}) that are <b>joined into one video</b> automatically.</>}{' '}
                You still write and edit just one script and one prompt.
              </>}
          </span>
        </p>
        {script && script.totalSeconds !== seconds && lengthOk && (
          <p className="note note-warn" style={{ marginTop: 12 }}>
            <Info size={14} /><span>This script was written for {script.totalSeconds} seconds. Click “Rewrite the script” to write it for {seconds} seconds.</span>
          </p>
        )}
        {error && <p className="note note-error" role="alert" style={{ marginTop: 12 }}>{error}</p>}

        {script && (
          <div className="f-group" style={{ marginTop: 16 }}>
            <div>
              <div className="row-between" style={{ marginBottom: 6 }}>
                <label className="f-label" htmlFor="fv-script" style={{ margin: 0 }}>Spoken script</label>
                <span className="mono muted" style={{ fontSize: 10 }}>{words} words · about {speechSeconds}s of speech in {script.totalSeconds}s</span>
              </div>
              <textarea id="fv-script" className="f-area" rows={6} value={script.spokenScript} onChange={(event) => edit({ spokenScript: event.target.value })} />
              <div className={`speech-meter${tooLong ? ' over' : ''}`} style={{ marginTop: 8 }} aria-hidden="true"><span style={{ width: `${fill}%` }} /></div>
              {tooLong && <p className="note note-error" style={{ marginTop: 8 }}>This script is too long to speak in {script.totalSeconds} seconds. Shorten it.</p>}
            </div>

            <div>
              <label className="f-label" htmlFor="fv-prompt">Visual production prompt · whole video</label>
              <textarea id="fv-prompt" className="f-area mono" rows={14} value={script.visualPrompt} onChange={(event) => edit({ visualPrompt: event.target.value })} />
            </div>

            <details className="fold">
              <summary>Character, setting and production bible</summary>
              <div className="fold-body">
                <div>
                  <label className="f-label">Character</label>
                  <textarea className="f-area" rows={4} value={script.presenter} onChange={(event) => edit({ presenter: event.target.value })} />
                  <div className="presenter-ref" style={{ marginTop: 8 }}>
                    {(newImage || video?.presenterImage) && <img src={getAssetUrl(newImage || video?.presenterImage || '')} alt="Character reference" />}
                    <div className="f-group" style={{ gap: 6 }}>
                      <button className="btn btn-soft btn-sm" disabled={drawing || !script.presenter.trim()} onClick={redrawCharacter}>
                        {drawing ? <Loader2 className="spin" size={13} /> : <Palette size={13} />} New character image
                      </button>
                      <small>Draws a fresh picture from the text above (a small GPT image cost, no Gemini). The next video uses it. Editing the character text also redraws it automatically.</small>
                    </div>
                  </div>
                </div>
                <div><label className="f-label">Setting</label><textarea className="f-area" rows={3} value={script.setting} onChange={(event) => edit({ setting: event.target.value })} /></div>
                <div><label className="f-label">Continuity <small>added to every Gemini call</small></label><textarea className="f-area" rows={4} value={script.continuity} onChange={(event) => edit({ continuity: event.target.value })} /></div>
                <div><label className="f-label">Production bible</label><textarea className="f-area mono" rows={10} value={script.bible} onChange={(event) => edit({ bible: event.target.value })} /></div>
              </div>
            </details>

            <div className="row-between">
              <span className="muted" style={{ fontSize: 11.5 }}>{dirty ? 'You have unsaved edits.' : 'All edits saved to the Library.'}</span>
              <button className="btn btn-ghost" disabled={!dirty} onClick={saveEdits}><Save size={14} /> Save edits</button>
            </div>
          </div>
        )}
      </div>

      {script && (
        <div className="block">
          <div className="block-title">
            <b>2 · Generate the video</b>
            <span className="row">
              <span className="pill pill-dark">{model || 'video model'}</span>
              <span className="pill pill-warm">paid · draft 360p</span>
            </span>
          </div>
          <div className="row">
            <button className="btn btn-solid btn-lg" disabled={rendering || dirty || tooLong} onClick={renderVideo}>
              {rendering ? <Loader2 className="spin" size={16} /> : <Film size={16} />}
              Generate draft video
            </button>
            <span className="muted" style={{ fontSize: 11.5 }}>
              {split.length > 1 ? `${split.length} paid calls · ` : '1 paid call · '}about ${(script.totalSeconds * DRAFT_DOLLARS_PER_SECOND).toFixed(2)} · asks you to confirm first
            </span>
          </div>
          {dirty && <p className="note note-warn" style={{ marginTop: 12 }}>Save your script edits before generating.</p>}
          {rendering && (
            <p className="note" style={{ marginTop: 12 }}>
              <Loader2 className="spin" size={14} />
              <span>Generating {split.length > 1 ? `${split.length} parts` : 'the video'}… this can take several minutes. You can keep editing.</span>
            </p>
          )}

          <div style={{ marginTop: 16 }}>
            {video ? (
              <div className="f-group">
                {video.presenterImage && (
                  <div className="presenter-ref">
                    <img src={getAssetUrl(video.presenterImage)} alt="Character reference" />
                    <small>Character reference image, sent with every Gemini call so the character stays the same.</small>
                  </div>
                )}
                <PartsPlayer parts={video.parts} />
                {video.parts.length > 1 && (
                  <div className="row">
                    <button className="btn btn-soft" disabled={joining} onClick={joinParts}>
                      {joining ? <Loader2 className="spin" size={15} /> : <Link2 size={15} />} Join into one video
                    </button>
                    <span className="muted" style={{ fontSize: 11.5 }}>Free and instant. Nothing is sent to Gemini, and your parts are kept.</span>
                  </div>
                )}
                {video.warning && <p className="note note-warn" role="alert">{video.warning}</p>}
                <p className="note note-ok">
                  <Clapperboard size={14} />
                  <span>Draft quality · {video.totalSeconds}s · {video.parts.length === 1 ? 'one video file' : 'plays one after another'} · saved in the Library and in generated_videos.</span>
                </p>
              </div>
            ) : (
              <div className="video-empty">
                <div><Film size={24} /><div>Your video will appear here.</div></div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
