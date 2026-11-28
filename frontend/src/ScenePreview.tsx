import { useEffect, useMemo, useRef, useState } from 'react';
import { Player, type PlayerRef } from '@remotion/player';
import { ChevronLeft, ChevronRight, Volume2, VolumeX } from 'lucide-react';
import { getAssetUrl } from './api';
import {
  getSceneStartFrame,
  getStoryboardDurationInFrames,
  REMOTION_FPS,
  REMOTION_HEIGHT,
  REMOTION_WIDTH,
  RemotionStoryboard,
} from './RemotionStoryboard';
import type { Storyboard } from './types';

type Props = {
  board: Storyboard;
  activeId: string;
  onActiveChange: (sceneId: string) => void;
};

const RATES = [
  { label: 'Slow', value: 0.85 },
  { label: 'Natural', value: 1 },
  { label: 'Fast', value: 1.15 },
];

/** Frames to skip at the start of a scene so a paused preview shows its content, not the fade-in. */
function previewOffset(board: Storyboard, index: number) {
  const scene = board.scenes[index];
  const frames = Math.max(1, Math.ceil(Math.max(scene?.duration ?? 0, scene?.narrationAudio?.audioDuration ?? 0) * REMOTION_FPS));
  return Math.max(0, Math.min(Math.round(REMOTION_FPS * 2.2), frames - 2));
}

export function ScenePreview({ board, activeId, onActiveChange }: Props) {
  const player = useRef<PlayerRef>(null);
  const [voices, setVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [voiceURI, setVoiceURI] = useState('');
  const [rate, setRate] = useState(1);
  const [muted, setMuted] = useState(false);
  const supported = typeof window !== 'undefined' && 'speechSynthesis' in window;

  const starts = useMemo(
    () => board.scenes.map((scene) => getSceneStartFrame(board, scene.id)),
    [board],
  );
  const total = getStoryboardDurationInFrames(board);

  // Latest values for event handlers without re-subscribing on every render.
  const live = useRef({ board, voices, voiceURI, rate, muted, starts, activeId, onActiveChange });
  live.current = { board, voices, voiceURI, rate, muted, starts, activeId, onActiveChange };
  const playing = useRef(false);
  const spokenScene = useRef<string | null>(null);

  useEffect(() => {
    if (!supported) return;
    const load = () => {
      const english = window.speechSynthesis.getVoices().filter((voice) => voice.lang.toLowerCase().startsWith('en'));
      setVoices(english);
      setVoiceURI((current) => current || (english.find((voice) => voice.default) || english[0])?.voiceURI || '');
    };
    load();
    window.speechSynthesis.addEventListener('voiceschanged', load);
    return () => window.speechSynthesis.removeEventListener('voiceschanged', load);
  }, [supported]);

  function speak(sceneId: string) {
    if (!supported) return;
    const { board: b, voices: v, voiceURI: uri, rate: r, muted: m } = live.current;
    window.speechSynthesis.cancel();
    spokenScene.current = sceneId;
    const scene = b.scenes.find((item) => item.id === sceneId);
    // Scenes with a generated GPT voice-over play it through the player; browser speech is only a fallback.
    if (!scene || m || scene.narrationAudio?.generationStatus === 'ready') return;
    const utterance = new SpeechSynthesisUtterance(scene.narration);
    utterance.rate = r;
    const voice = v.find((item) => item.voiceURI === uri);
    if (voice) utterance.voice = voice;
    window.speechSynthesis.speak(utterance);
  }

  function sceneAt(frame: number) {
    const { starts: s, board: b } = live.current;
    let index = 0;
    for (let i = 0; i < s.length; i += 1) if (frame >= s[i]) index = i;
    return b.scenes[index];
  }

  useEffect(() => {
    const current = player.current;
    if (!current) return;
    const onPlay = () => {
      playing.current = true;
      speak(sceneAt(current.getCurrentFrame()).id);
    };
    const onPause = () => {
      playing.current = false;
      if (supported) window.speechSynthesis.cancel();
    };
    const onSeeked = () => {
      if (playing.current) speak(sceneAt(current.getCurrentFrame()).id);
    };
    const onFrame = (event: { detail: { frame: number } }) => {
      const scene = sceneAt(event.detail.frame);
      if (scene.id !== live.current.activeId) live.current.onActiveChange(scene.id);
      if (playing.current && scene.id !== spokenScene.current) speak(scene.id);
    };
    current.addEventListener('play', onPlay);
    current.addEventListener('pause', onPause);
    current.addEventListener('ended', onPause);
    current.addEventListener('seeked', onSeeked);
    current.addEventListener('frameupdate', onFrame);
    return () => {
      current.removeEventListener('play', onPlay);
      current.removeEventListener('pause', onPause);
      current.removeEventListener('ended', onPause);
      current.removeEventListener('seeked', onSeeked);
      current.removeEventListener('frameupdate', onFrame);
      if (supported) window.speechSynthesis.cancel();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [board.id]);

  // Clicking a scene in the list jumps the player to it.
  useEffect(() => {
    const current = player.current;
    const index = board.scenes.findIndex((scene) => scene.id === activeId);
    if (!current || index < 0) return;
    const scene = sceneAt(current.getCurrentFrame());
    // land a moment into the scene (not on its blank fade-in frame) so the preview always shows something
    if (scene.id !== activeId) current.seekTo(starts[index] + previewOffset(board, index));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeId]);

  const index = Math.max(0, board.scenes.findIndex((scene) => scene.id === activeId));
  const current = board.scenes[index];
  function jump(delta: number) {
    const next = board.scenes[index + delta];
    if (!next) return;
    onActiveChange(next.id);
    if (playing.current) speak(next.id);
  }

  return (
    <div className="lesson-preview">
      <div className="scene-nav">
        <button className="btn btn-ghost btn-sm" disabled={index <= 0} onClick={() => jump(-1)}>
          <ChevronLeft size={15} /> <span>Previous scene</span>
        </button>
        <span className="scene-nav-label">
          <b>Scene {index + 1} of {board.scenes.length}</b>
          <small>{current?.title}</small>
        </span>
        <button className="btn btn-ghost btn-sm" disabled={index >= board.scenes.length - 1} onClick={() => jump(1)}>
          <span>Next scene</span> <ChevronRight size={15} />
        </button>
      </div>
      <div className="remotion-frame">
      <Player
        ref={player}
        key={board.id}
        component={RemotionStoryboard}
        inputProps={{ storyboard: board, assetBaseUrl: getAssetUrl('/'), includeAudio: true }}
        durationInFrames={Math.max(1, total)}
        compositionWidth={REMOTION_WIDTH}
        compositionHeight={REMOTION_HEIGHT}
        fps={REMOTION_FPS}
        initialFrame={previewOffset(board, 0)}
        controls
        clickToPlay
        style={{ width: '100%', aspectRatio: '16 / 9' }}
      />
      </div>
      <div className="lesson-voice">
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          aria-pressed={!muted}
          onClick={() => {
            setMuted((value) => !value);
            if (!muted && supported) window.speechSynthesis.cancel();
          }}
        >
          {muted ? <VolumeX size={16} /> : <Volume2 size={16} />}
          <span>{muted ? 'Voice off' : 'Voice on'}</span>
        </button>
        {board.scenes.every((scene) => scene.narrationAudio?.generationStatus === 'ready') ? (
          <span className="hint">A recorded voice reads each scene. Use the player's volume to change it.</span>
        ) : supported ? (
          <>
            <select aria-label="Narration voice" value={voiceURI} onChange={(event) => setVoiceURI(event.target.value)}>
              {voices.length === 0 && <option value="">Default browser voice</option>}
              {voices.map((voice) => (
                <option key={voice.voiceURI} value={voice.voiceURI}>{voice.name} ({voice.lang})</option>
              ))}
            </select>
            <select aria-label="Narration speed" value={rate} onChange={(event) => setRate(Number(event.target.value))}>
              {RATES.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </select>
          </>
        ) : (
          <span className="hint">This browser has no built-in speech voices.</span>
        )}
      </div>
    </div>
  );
}
