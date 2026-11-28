import { useEffect, useState } from 'react';
import { Copy, Download, FileText, Loader2, Save } from 'lucide-react';
import { generateMasterScript, saveMasterScript } from './api';
import type { MasterScript, Storyboard } from './types';

/**
 * Scene-wise production script: a master prompt for the whole video plus a detailed prompt for every scene (GPT only).
 * No video model is called here. The saved prompts are what "Generate video" for a scene later uses.
 */
export function ScriptPanel({ board, initialScript = null }: { board: Storyboard; initialScript?: MasterScript | null }) {
  const [script, setScript] = useState<MasterScript | null>(initialScript);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [dirty, setDirty] = useState(false);
  const id = board.resultId;

  useEffect(() => setScript(initialScript), [initialScript, id]);

  async function create() {
    if (!id) return;
    if (script && !window.confirm('Replace the current script (including your edits) with a new one?')) return;
    setBusy(true);
    setError('');
    try {
      setScript(await generateMasterScript(id, board));
      setDirty(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not write the script.');
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    if (!id || !script) return;
    try {
      await saveMasterScript(id, script);
      setDirty(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save the script.');
    }
  }

  function edit(patch: Partial<MasterScript>) {
    setScript((current) => current && { ...current, ...patch });
    setDirty(true);
  }

  function asText(current: MasterScript) {
    return [
      `${board.title}: MASTER PRODUCTION PROMPT`, '', current.overview, '', 'PRODUCTION BIBLE', current.bible, '',
      'CONTINUITY (added to every scene)', current.continuity,
      ...current.scenes.flatMap((scene, index) => [
        '', `SCENE ${index + 1}: ${scene.title} (${scene.clipSeconds}s)`, 'Spoken script:', scene.spokenScript, '', 'Visual production prompt:', scene.visualPrompt,
      ]),
    ].join('\n');
  }

  function download() {
    if (!script) return;
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([asText(script)], { type: 'text/plain' }));
    link.download = 'video-production-script.txt';
    link.click();
    URL.revokeObjectURL(link.href);
  }

  return (
    <div className="block">
      <div className="block-title">
        <b>1 · Production script for every scene</b>
        <span className="pill">GPT · no video yet</span>
      </div>
      <p className="note" style={{ marginBottom: 12 }}>
        <span>One master prompt for the whole video plus a detailed prompt for each scene. Review and edit it before you pay for any video.</span>
      </p>
      <div className="row">
        <button className={`btn ${script ? 'btn-soft' : 'btn-solid'}`} disabled={busy || !id} onClick={create}>
          {busy ? <Loader2 className="spin" size={15} /> : <FileText size={15} />}
          {script ? 'Regenerate script' : 'Generate scene-wise script'}
        </button>
        {script && <button className="btn btn-ghost" onClick={download}><Download size={14} /> Download</button>}
        {script && <button className="btn btn-ghost" onClick={() => navigator.clipboard.writeText(asText(script))}><Copy size={14} /> Copy all</button>}
        {script && <button className="btn btn-ghost" disabled={!dirty} onClick={save}><Save size={14} /> {dirty ? 'Save edits' : 'Saved'}</button>}
      </div>
      {!id && <p className="note note-warn" style={{ marginTop: 12 }}>Create the lesson first; the script is saved with it.</p>}
      {error && <p className="note note-error" role="alert" style={{ marginTop: 12 }}>{error}</p>}

      {script && (
        <div className="f-group" style={{ marginTop: 16 }}>
          <div><label className="f-label">Overview</label><textarea className="f-area" rows={2} value={script.overview} onChange={(event) => edit({ overview: event.target.value })} /></div>
          <details className="fold">
            <summary>Master production bible and continuity</summary>
            <div className="fold-body">
              <div><label className="f-label">Production bible · whole video</label><textarea className="f-area mono" rows={14} value={script.bible} onChange={(event) => edit({ bible: event.target.value })} /></div>
              <div><label className="f-label">Continuity <small>added to every scene's video prompt</small></label><textarea className="f-area" rows={4} value={script.continuity} onChange={(event) => edit({ continuity: event.target.value })} /></div>
            </div>
          </details>
          {script.scenes.map((scene, index) => (
            <details key={scene.sceneId} className="fold scene-fold" open={index === 0}>
              <summary><span>Scene {index + 1} · {scene.title}</span><span className="pill">{scene.clipSeconds}s</span></summary>
              <div className="fold-body">
                <div>
                  <label className="f-label">Spoken script <small>edit it in the scene editor above</small></label>
                  <p className="script-spoken">{board.scenes.find((item) => item.id === scene.sceneId)?.narration ?? scene.spokenScript}</p>
                </div>
                <div>
                  <label className="f-label">Visual production prompt</label>
                  <textarea
                    className="f-area mono"
                    rows={12}
                    value={scene.visualPrompt}
                    onChange={(event) => edit({ scenes: script.scenes.map((item) => (item.sceneId === scene.sceneId ? { ...item, visualPrompt: event.target.value } : item)) })}
                  />
                </div>
              </div>
            </details>
          ))}
          <p className="note"><span>When you generate a video for a scene, these prompts are used. The scene's current spoken script is always added.</span></p>
        </div>
      )}
    </div>
  );
}
