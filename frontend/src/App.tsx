import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Clapperboard,
  WandSparkles,
  Play,
  Pause,
  RotateCcw,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  Plus,
  Trash2,
  ChevronUp,
  ChevronDown,
  Download,
  Sparkles,
  Volume2,
  VolumeX,
} from 'lucide-react';
import {
  generate,
  getAssetUrl,
  getNarrationVoices,
  regenerate,
  regenerateNarration as requestNarrationRegeneration,
  regenerateVisual,
  exportStoryboard,
} from './api';
import { Player, type PlayerRef } from '@remotion/player';
import {
  REMOTION_FPS,
  REMOTION_HEIGHT,
  REMOTION_WIDTH,
  RemotionStoryboard,
} from './RemotionStoryboard';
import {
  buildFrameTimeline,
  getSceneDurationFrames,
  getSceneRequiredDurationFrames,
} from './frameTimeline';
import { estimateNarrationDurationMilliseconds } from './narrationTiming';
import { SceneTransitionManager } from './animationEngine';
import { PlaybackController } from './playbackController';
import { synchronizeAudioPlayback } from './audioPlayback';
import type {
  AnimationInstruction,
  CameraInstruction,
  CharacterExpression,
  GestureEffect,
  NarrationVoice,
  Scene,
  SceneAnnotation,
  Storyboard,
} from './types';

const sample = `Our application is a cloud-based platform that allows customers to access services through a web interface. The React frontend sends requests through an API Gateway. The authentication service validates user identity and permissions. Separate backend microservices process customer requests. Application data is stored in a managed cloud database. The services run on scalable cloud infrastructure. Monitoring and logging services track application health and performance. The architecture improves scalability, reliability and security.`;

const newSceneMotion: AnimationInstruction = {
  type: 'fade-in',
  duration: 500,
  delay: 0,
  direction: 'up',
  distance: 20,
  loop: false,
};

function formatTime(milliseconds: number) {
  const seconds = Math.floor(milliseconds / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
}

function getScenePlaybackDuration(scene: Scene, speechEnabled: boolean, speechRate: number) {
  const generatedAudioReady = scene.narrationAudio?.generationStatus === 'ready'
    && Boolean(scene.narrationAudio.audioAssetUrl);
  const browserSpeechDuration = speechEnabled && !generatedAudioReady
    ? estimateNarrationDurationMilliseconds(scene.narration) / speechRate / 1000
    : 0;
  return getSceneDurationFrames(scene, REMOTION_FPS, browserSpeechDuration)
    / REMOTION_FPS * 1000;
}

export default function App() {
  const [source, setSource] = useState(sample);
  const [board, setBoard] = useState<Storyboard | null>(() => {
    try { return JSON.parse(window.localStorage.getItem('explainmotion-last-project') || 'null') as Storyboard | null; }
    catch { return null; }
  });
  const [selectedElementId, setSelectedElementId] = useState('');
  const [versions, setVersions] = useState<{ savedAt: string; board: Storyboard }[]>([]);
  const [saveState, setSaveState] = useState('Saved locally');
  const [selected, setSelected] = useState('');
  const [audience, setAudience] = useState('Non-technical business stakeholders');
  const [duration, setDuration] = useState(90);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [instruction, setInstruction] = useState('Make this scene easier for a business stakeholder to understand.');
  const [mode, setMode] = useState('visual_and_narration');
  const [playing, setPlaying] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [animationRun, setAnimationRun] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [voiceEnabled, setVoiceEnabled] = useState(true);
  const [speechRate, setSpeechRate] = useState(0.95);
  const [speechVoices, setSpeechVoices] = useState<SpeechSynthesisVoice[]>([]);
  const [narrationVoices, setNarrationVoices] = useState<NarrationVoice[]>([]);
  const [selectedNarrationVoiceId, setSelectedNarrationVoiceId] = useState('marin');
  const [selectedVoiceURI, setSelectedVoiceURI] = useState('');
  const [audioVolume, setAudioVolume] = useState(0.85);
  const [narrationBusy, setNarrationBusy] = useState(false);
  const [voiceOptionsError, setVoiceOptionsError] = useState('');
  const [speechCharacterIndex, setSpeechCharacterIndex] = useState<number | null>(null);
  const [speechError, setSpeechError] = useState('');
  const elapsedRef = useRef(0);
  const playbackController = useRef(new PlaybackController());
  const remotionPlayer = useRef<PlayerRef>(null);
  const sceneTransitionManager = useRef(new SceneTransitionManager());
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const speechRef = useRef<SpeechSynthesisUtterance | null>(null);
  const speechStartedRef = useRef(false);
  const speechSupported = typeof window !== 'undefined'
    && 'speechSynthesis' in window
    && typeof SpeechSynthesisUtterance !== 'undefined';

  useEffect(() => {
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
    const updatePreference = () => setReducedMotion(preference.matches);
    updatePreference();
    preference.addEventListener('change', updatePreference);
    return () => preference.removeEventListener('change', updatePreference);
  }, []);

  const active = useMemo(
    () => board?.scenes.find((scene) => scene.id === selected) || board?.scenes[0] || null,
    [board, selected],
  );
  const activeIndex = active && board ? board.scenes.findIndex((scene) => scene.id === active.id) : -1;
  const selectedElement = active?.elements.find((element) => element.id === selectedElementId) || active?.elements[0] || null;

  useEffect(() => {
    if (!board) return;
    setSaveState('Saving…');
    const timer = window.setTimeout(() => {
      window.localStorage.setItem(`explainmotion-project-${board.id}`, JSON.stringify(board));
      window.localStorage.setItem('explainmotion-last-project', JSON.stringify(board));
      try { setVersions(JSON.parse(window.localStorage.getItem(`explainmotion-versions-${board.id}`) || '[]')); } catch { setVersions([]); }
      setSaveState('Saved locally');
    }, 300);
    return () => window.clearTimeout(timer);
  }, [board]);

  function saveVersion() {
    if (!board) return;
    const next = [{ savedAt: new Date().toLocaleString(), board }, ...versions].slice(0, 10);
    setVersions(next);
    window.localStorage.setItem(`explainmotion-versions-${board.id}`, JSON.stringify(next));
    setSaveState('Version saved');
  }
  const additionalDurationByScene = useMemo(() => {
    if (!board || !speechSupported) return {};
    return Object.fromEntries(board.scenes.flatMap((scene) => {
      const generatedAudioReady = scene.narrationAudio?.generationStatus === 'ready'
        && Boolean(scene.narrationAudio.audioAssetUrl);
      return generatedAudioReady
        ? []
        : [[scene.id, estimateNarrationDurationMilliseconds(scene.narration) / speechRate / 1000]];
    }));
  }, [board, speechRate, speechSupported]);
  const frameTimeline = useMemo(
    () => board && buildFrameTimeline(board, { additionalDurationByScene }),
    [additionalDurationByScene, board],
  );
  const selectedVoice = speechVoices.find((voice) => voice.voiceURI === selectedVoiceURI) || null;
  const hasGeneratedNarration = active?.narrationAudio?.generationStatus === 'ready'
    && Boolean(active.narrationAudio.audioAssetUrl);
  const activeFrameRange = frameTimeline?.scenes.find((scene) => scene.sceneId === active?.id);
  const activePlaybackDuration = activeFrameRange
    ? activeFrameRange.durationFrames / REMOTION_FPS * 1000
    : 0;
  const storyboardFrameCount = frameTimeline?.durationFrames || 1;
  const sceneDurationFrames = useMemo(
    () => Object.fromEntries(
      (frameTimeline?.scenes || []).map((scene) => [scene.sceneId, scene.durationFrames]),
    ),
    [frameTimeline],
  );

  useEffect(() => {
    if (!active || !activeFrameRange) return;
    const localFrame = Math.min(
      activeFrameRange.durationFrames - 1,
      Math.floor((elapsed / 1000) * REMOTION_FPS),
    );
    remotionPlayer.current?.seekTo(activeFrameRange.startFrame + localFrame);
  }, [active, activeFrameRange, elapsed]);

  useEffect(() => () => sceneTransitionManager.current.dispose(), []);

  useEffect(() => {
    let activeEffect = true;
    getNarrationVoices()
      .then((options) => {
        if (!activeEffect) return;
        setNarrationVoices(options.voices);
        setSelectedNarrationVoiceId(options.defaultVoice);
      })
      .catch((cause: unknown) => {
        if (activeEffect) {
          setVoiceOptionsError(
            cause instanceof Error ? cause.message : 'Narration voices could not be loaded.',
          );
        }
      });
    return () => { activeEffect = false; };
  }, []);

  useEffect(() => {
    if (!speechSupported) return;
    const synthesis = window.speechSynthesis;
    const updateVoices = () => setSpeechVoices(synthesis.getVoices());
    updateVoices();
    synthesis.addEventListener('voiceschanged', updateVoices);
    return () => synthesis.removeEventListener('voiceschanged', updateVoices);
  }, [speechSupported]);

  useEffect(() => {
    if (!playing || !active || !board) return;

    const sceneDuration = activePlaybackDuration;
    playbackController.current.setDuration(sceneDuration);
    playbackController.current.play();
    let previousTime = performance.now();
    let frame = 0;

    const tick = (now: number) => {
      const playback = playbackController.current.advance(now - previousTime);
      previousTime = now;
      elapsedRef.current = playback.elapsedMilliseconds;
      setElapsed(playback.elapsedMilliseconds);
      if (!playback.playing && playback.elapsedMilliseconds >= sceneDuration) {
        const nextScene = board.scenes[activeIndex + 1];
        if (nextScene) {
          transitionScene(nextScene.id, true, nextScene);
        } else {
          setPlaying(false);
        }
        return;
      }

      frame = window.requestAnimationFrame(tick);
    };

    frame = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frame);
  }, [active, activeIndex, activePlaybackDuration, animationRun, board, playing]);

  useEffect(() => {
    if (!active || hasGeneratedNarration || !voiceEnabled || !speechSupported) {
      setSpeechCharacterIndex(null);
      return;
    }

    const synthesis = window.speechSynthesis;
    const utterance = new SpeechSynthesisUtterance(active.narration);
    utterance.lang = 'en-US';
    utterance.rate = speechRate;
    if (selectedVoice) utterance.voice = selectedVoice;
    utterance.onboundary = (event) => {
      if (event.charIndex >= 0) setSpeechCharacterIndex(event.charIndex);
    };
    utterance.onend = () => setSpeechCharacterIndex(active.narration.length);
    utterance.onerror = (event) => {
      if (event.error !== 'canceled' && event.error !== 'interrupted') {
        setSpeechError(`Browser speech could not play: ${event.error}.`);
      }
    };

    synthesis.cancel();
    speechRef.current = utterance;
    speechStartedRef.current = false;
    setSpeechCharacterIndex(null);
    setSpeechError('');

    return () => {
      utterance.onboundary = null;
      utterance.onend = null;
      utterance.onerror = null;
      synthesis.cancel();
      if (speechRef.current === utterance) speechRef.current = null;
      speechStartedRef.current = false;
    };
  }, [
    active?.id,
    active?.narration,
    active?.narrationAudio?.audioAssetUrl,
    active?.narrationAudio?.generationStatus,
    animationRun,
    hasGeneratedNarration,
    selectedVoice,
    speechRate,
    speechSupported,
    voiceEnabled,
  ]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.pause();
    audio.currentTime = 0;
  }, [active?.id, active?.narrationAudio?.audioAssetUrl, animationRun]);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.volume = audioVolume;
    audio.muted = !voiceEnabled;
  }, [active?.id, active?.narrationAudio?.audioAssetUrl, audioVolume, voiceEnabled]);

  useEffect(() => {
    if (hasGeneratedNarration && audioRef.current) {
      const audio = audioRef.current;
      audio.volume = audioVolume;
      audio.muted = !voiceEnabled;
      synchronizeAudioPlayback(audio, elapsedRef.current, playing).catch((cause: unknown) => {
        const detail = cause instanceof Error ? ` ${cause.message}` : '';
        setSpeechError(`Narration audio could not start.${detail} Use the audio preview controls to retry.`);
      });
      return;
    }
    if (!speechSupported) return;
    const synthesis = window.speechSynthesis;
    if (!voiceEnabled) {
      synthesis.cancel();
      speechStartedRef.current = false;
      return;
    }

    const utterance = speechRef.current;
    if (!utterance) return;

    if (playing) {
      if (speechStartedRef.current) {
        if (synthesis.paused) synthesis.resume();
      } else {
        synthesis.speak(utterance);
        speechStartedRef.current = true;
      }
    } else if (speechStartedRef.current && !synthesis.paused) {
      synthesis.pause();
    }
  }, [
    active?.id,
    active?.narrationAudio?.audioAssetUrl,
    animationRun,
    audioVolume,
    hasGeneratedNarration,
    playing,
    speechSupported,
    voiceEnabled,
  ]);

  useEffect(() => {
    if (speechRef.current) {
      speechRef.current.volume = voiceEnabled ? audioVolume : 0;
    }
  }, [audioVolume, voiceEnabled]);

  function resetPlayback(shouldPlay = false, duration = activePlaybackDuration) {
    sceneTransitionManager.current.reset();
    playbackController.current.setDuration(duration);
    playbackController.current.restart(shouldPlay);
    elapsedRef.current = 0;
    setElapsed(0);
    setAnimationRun((run) => run + 1);
    setPlaying(shouldPlay);
  }

  function transitionScene(sceneId: string, shouldPlay = false, scene?: Scene) {
    const targetScene = scene || board?.scenes.find((item) => item.id === sceneId);
    if (!targetScene) return;
    sceneTransitionManager.current.transition(sceneId);
    setSelected(sceneId);
    resetPlayback(
      shouldPlay,
      getScenePlaybackDuration(targetScene, speechSupported, speechRate),
    );
  }

  async function downloadExport(format: 'mp4' | 'gif') {
    if (!board) return;
    setBusy(true);
    setError('');
    try {
      const blob = await exportStoryboard(board, format);
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `explainmotion.${format}`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Video export failed.');
    } finally {
      setBusy(false);
    }
  }

  async function create() {
    setBusy(true);
    setError('');
    try {
      const generated = await generate(source, audience, duration);
      setBoard(generated);
      const firstScene = generated.scenes[0];
      if (firstScene) transitionScene(firstScene.id, false, firstScene);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function patchScene(patch: Partial<Scene>) {
    if (!board || !active) return;
    const visualChanged = 'title' in patch
      || 'visualPrompt' in patch
      || 'elements' in patch;
    const scenes = board.scenes.map((scene) => {
      if (scene.id !== active.id) return scene;
      const updated = { ...scene, ...patch };
      if ('duration' in patch && patch.duration != null && Number.isFinite(patch.duration)) {
        const minimumSeconds = Math.min(
          60,
          Math.max(
            2,
            Math.ceil(getSceneRequiredDurationFrames(scene, REMOTION_FPS) / REMOTION_FPS),
          ),
        );
        updated.duration = Math.max(
          minimumSeconds,
          Math.min(60, patch.duration),
        );
      }
      if ('narration' in patch && patch.narration !== scene.narration) {
        updated.subtitles = [];
        updated.audioStart = null;
        updated.audioEnd = null;
        updated.motionPlan = null;
      }
      if ('narration' in patch && patch.narration !== scene.narration && scene.narrationAudio) {
        updated.narrationAudio = {
          ...scene.narrationAudio,
          narrationText: updated.narration,
          assetId: null,
          audioAssetUrl: null,
          audioDuration: 0,
          wordTimestamps: [],
          generationStatus: 'stale',
          generationError: null,
        };
      }
      if (visualChanged && scene.visualAsset && scene.imageGenerationStatus === 'ready') {
        updated.imageGenerationStatus = 'stale';
      }
      return updated;
    });
    setBoard({ ...board, scenes, totalDuration: scenes.reduce((sum, scene) => sum + scene.duration, 0) });
  }

  async function regenerateScene() {
    if (!board || !active) return;
    setBusy(true);
    setError('');
    try {
      const updated = await regenerate(source, board, active.id, mode, instruction);
      const scenes = board.scenes.map((scene) => scene.id === active.id ? updated : scene);
      setBoard({ ...board, scenes, totalDuration: scenes.reduce((sum, scene) => sum + scene.duration, 0) });
      resetPlayback();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function moveScene(index: number, delta: number) {
    if (!board) return;
    const scenes = [...board.scenes];
    const target = index + delta;
    if (target < 0 || target >= scenes.length) return;
    [scenes[index], scenes[target]] = [scenes[target], scenes[index]];
    setBoard({ ...board, scenes: scenes.map((scene, order) => ({ ...scene, order: order + 1 })) });
  }

  function duplicateScene() {
    if (!board || !active) return;
    const copy: Scene = JSON.parse(JSON.stringify(active));
    copy.id = `scene-${Date.now()}`;
    copy.title = `${active.title} copy`;
    const elementIds = new Map(copy.elements.map((element, index) => [element.id, `${element.id}-copy-${index}`]));
    copy.elements = copy.elements.map((element) => ({ ...element, id: elementIds.get(element.id) || element.id }));
    copy.connections = copy.connections.map((connection, index) => ({
      ...connection,
      id: `${connection.id}-copy-${index}`,
      sourceId: elementIds.get(connection.sourceId) || connection.sourceId,
      targetId: elementIds.get(connection.targetId) || connection.targetId,
    }));
    if (copy.narrationAudio) copy.narrationAudio = { ...copy.narrationAudio, sceneId: copy.id };
    const scenes = [...board.scenes.slice(0, activeIndex + 1), copy, ...board.scenes.slice(activeIndex + 1)]
      .map((scene, index) => ({ ...scene, order: index + 1 }));
    setBoard({ ...board, scenes, totalDuration: scenes.reduce((sum, scene) => sum + scene.duration, 0) });
    transitionScene(copy.id, false, copy);
  }

  function addScene() {
    if (!board) return;
    const scene: Scene = {
      id: `scene-${Date.now()}`,
      order: board.scenes.length + 1,
      title: 'New scene',
      narration: 'Add your explanation here.',
      visualPrompt: 'A clear visual explanation',
      visualType: 'summary',
      duration: 8,
      animation: 'fade-in',
      transition: newSceneMotion,
      annotations: [],
      visualAsset: null,
      imageGenerationStatus: 'disabled',
      imageGenerationError: null,
      narrationAudio: null,
      elements: [{
        id: 'key-idea',
        type: 'component',
        label: 'Key idea',
        role: 'component',
        position: { x: 50, y: 50 },
        animations: [newSceneMotion],
      }],
      connections: [],
    };
    const scenes = [...board.scenes, scene];
    setBoard({ ...board, scenes, totalDuration: scenes.reduce((sum, item) => sum + item.duration, 0) });
    transitionScene(scene.id, false, scene);
  }

  async function regenerateSceneIllustration() {
    if (!active) return;
    setBusy(true);
    setError('');
    setBoard((current) => current && ({
      ...current,
      scenes: current.scenes.map((scene) => scene.id === active.id
        ? { ...scene, imageGenerationStatus: 'pending', imageGenerationError: null }
        : scene),
    }));
    try {
      const updated = await regenerateVisual(active);
      setBoard((current) => current && ({
        ...current,
        scenes: current.scenes.map((scene) => scene.id === active.id ? updated : scene),
      }));
      resetPlayback();
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function regenerateSceneNarration() {
    if (!active || narrationBusy) return;
    const scene = active;
    setNarrationBusy(true);
    setSpeechError('');
    setBoard((current) => current && ({
      ...current,
      scenes: current.scenes.map((item) => item.id === scene.id
        ? {
          ...item,
          narrationAudio: {
            sceneId: item.id,
            narrationText: item.narration,
            voiceId: selectedNarrationVoiceId,
            assetId: null,
            audioAssetUrl: null,
            audioDuration: 0,
            wordTimestamps: [],
            generationStatus: 'pending',
            generationError: null,
          },
          subtitles: [],
        }
        : item),
    }));
    try {
      const updated = await requestNarrationRegeneration(scene, selectedNarrationVoiceId);
      setBoard((current) => current && ({
        ...current,
        scenes: current.scenes.map((item) => item.id === scene.id ? updated : item),
      }));
      resetPlayback(
        false,
        getScenePlaybackDuration(updated, speechSupported, speechRate),
      );
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : 'Narration regeneration failed.';
      setSpeechError(message);
      setBoard((current) => current && ({
        ...current,
        scenes: current.scenes.map((item) => item.id === scene.id && item.narrationAudio
          ? {
            ...item,
            narrationAudio: {
              ...item.narrationAudio,
              generationStatus: 'failed',
              generationError: message,
            },
          }
          : item),
      }));
    } finally {
      setNarrationBusy(false);
    }
  }

  function addAnnotation() {
    if (!active) return;
    const annotation: SceneAnnotation = {
      id: `annotation-${Date.now()}`,
      text: 'Add a clarifying note',
      position: { x: 50, y: 18 },
      kind: 'note',
      animations: [newSceneMotion],
    };
    patchScene({ annotations: [...active.annotations, annotation] });
  }

  function removeScene() {
    if (!board || !active || board.scenes.length <= 1) return;
    const scenes = board.scenes
      .filter((scene) => scene.id !== active.id)
      .map((scene, index) => ({ ...scene, order: index + 1 }));
    setBoard({ ...board, scenes, totalDuration: scenes.reduce((sum, scene) => sum + scene.duration, 0) });
    transitionScene(scenes[0].id, false, scenes[0]);
  }

  function selectScene(sceneId: string) {
    transitionScene(sceneId);
  }

  function navigateScene(delta: number) {
    if (!board || activeIndex < 0) return;
    const nextScene = board.scenes[activeIndex + delta];
    if (!nextScene) return;
    transitionScene(nextScene.id, playing, nextScene);
  }

  function togglePlayback() {
    if (!active) return;
    if (playing) {
      playbackController.current.pause();
      setPlaying(false);
      return;
    }
    if (elapsedRef.current >= activePlaybackDuration) resetPlayback(true);
    else {
      playbackController.current.setDuration(activePlaybackDuration);
      playbackController.current.play();
      setPlaying(true);
    }
  }

  function toggleVoiceNarration() {
    setVoiceEnabled((enabled) => !enabled);
  }

  function synchronizeSceneClockFromAudio() {
    if (!playing || !audioRef.current) return;
    const audioPosition = audioRef.current.currentTime * 1000;
    if (Math.abs(audioPosition - elapsedRef.current) < 250) return;
    const snapshot = playbackController.current.seek(audioPosition);
    elapsedRef.current = snapshot.elapsedMilliseconds;
    setElapsed(snapshot.elapsedMilliseconds);
    if (!snapshot.playing && snapshot.elapsedMilliseconds >= activePlaybackDuration) {
      setPlaying(false);
    }
  }

  function playFullStoryboard() {
    if (!board || board.scenes.length === 0) return;
    transitionScene(board.scenes[0].id, true, board.scenes[0]);
  }

  const storyboardDuration = frameTimeline
    ? frameTimeline.durationFrames / REMOTION_FPS * 1000
    : 0;
  const timelineDurationFrames = frameTimeline?.durationFrames || 1;
  const sceneTimelineBlocks = (board?.scenes || []).map((scene) => ({
    scene,
    range: frameTimeline?.scenes.find((item) => item.sceneId === scene.id),
  }));
  const activeAudioRange = frameTimeline?.narration.find(
    (segment) => segment.sceneId === active?.id && segment.kind === 'audio',
  ) || (
    active && !hasGeneratedNarration && speechSupported ? activeFrameRange : null
  );
  const activeSubtitleSegments = (frameTimeline?.narration || []).filter(
    (segment) => segment.sceneId === active?.id && segment.kind === 'sentence',
  );
  const completedDuration = frameTimeline && activeIndex >= 0
    ? frameTimeline.scenes.slice(0, activeIndex).reduce(
      (sum, scene) => sum + scene.durationFrames / REMOTION_FPS * 1000,
      0,
    )
    : 0;
  const totalProgress = storyboardDuration
    ? Math.min(100, ((completedDuration + elapsed) / storyboardDuration) * 100)
    : 0;

  return (
    <div className="app">
      <header>
        <div className="brand">
          <div className="logo"><Clapperboard size={21} /></div>
          <div><b>ExplainMotion</b><small>AI STORY STUDIO</small></div>
        </div>
        <div className="top-right">
          <span className="status-dot" /> Hackathon workspace
          {board && (
            <>
              <button className="export" disabled={busy} onClick={() => downloadExport('mp4')}>
                <Download size={15} /> Export MP4
              </button>
              <button className="export" disabled={busy} onClick={() => downloadExport('gif')}>
                <Download size={15} /> Export GIF
              </button>
            </>
          )}
          <button className="export" onClick={() => board && navigator.clipboard.writeText(JSON.stringify(board, null, 2))}>
            <Download size={15} /> Copy storyboard JSON
          </button>
        </div>
      </header>

      <main>
        <section className="hero">
          <div>
            <div className="eyebrow"><Sparkles size={14} /> FROM COMPLEXITY TO CLARITY</div>
            <h1>Turn ideas into<br /><em>visual stories.</em></h1>
            <p>Transform technical content into editable storyboards and animated explainers.</p>
          </div>
          <div className="hero-art">
            <div className="orbit o1" /><div className="orbit o2" />
            <div className="hero-icon"><WandSparkles size={38} /></div>
            <span className="float f1">TEXT</span><span className="float f2">MOTION</span><span className="float f3">IDEAS</span>
          </div>
        </section>

        <section className="workspace">
          <aside className="input-panel">
            <div className="panel-head">
              <span className="step">01</span>
              <div><h2>Source material</h2><p>What should we explain?</p></div>
            </div>
            <label>CONTENT</label>
            <textarea value={source} onChange={(event) => setSource(event.target.value)} placeholder="Paste your technical explanation here..." />
            <div className="field">
              <label>TARGET AUDIENCE</label>
              <input value={audience} onChange={(event) => setAudience(event.target.value)} />
            </div>
            <div className="field">
              <label>VIDEO LENGTH</label>
              <select value={duration} onChange={(event) => setDuration(Number(event.target.value))}>
                <option value={45}>45 seconds</option><option value={60}>60 seconds</option>
                <option value={90}>90 seconds</option><option value={120}>2 minutes</option>
              </select>
            </div>
            <button className="primary full" disabled={busy || source.trim().length < 20} onClick={create}>
              <WandSparkles size={17} />{busy ? 'Generating storyboard + visuals...' : 'Generate storyboard'}
            </button>
            <p className="hint">AI will extract the key concepts and organize them into scenes.</p>
            {error && <div className="error">{error}</div>}
          </aside>

          <section className="editor">
            <div className="panel-head editor-head">
              <span className="step">02</span>
              <div>
                <h2>Storyboard editor</h2>
                <p>{board ? `${board.scenes.length} scenes · ${board.totalDuration}s planned · ${saveState}` : 'Your generated scenes will appear here'}</p>
              </div>
              {board && <button className="icon-button" onClick={saveVersion} title="Save project version">Save version</button>}
              {board && versions.length > 0 && <select className="version-select" aria-label="Restore project version" value="" onChange={(event) => { const version = versions[Number(event.target.value)]; if (version) { setBoard(version.board); setSaveState(`Restored ${version.savedAt}`); } }}><option value="">Versions ({versions.length})</option>{versions.map((version, index) => <option key={`${version.savedAt}-${index}`} value={index}>{version.savedAt}</option>)}</select>}
              {board && <button className="icon-button" onClick={addScene} title="Add scene"><Plus size={18} /></button>}
            </div>

            {!board ? (
              <div className="empty">
                <div className="empty-icon"><Clapperboard size={30} /></div>
                <h3>Your story starts here</h3>
                <p>Enter content on the left and generate your first storyboard.</p>
                <div className="empty-steps"><span>01 Understand</span><span>02 Structure</span><span>03 Animate</span></div>
              </div>
            ) : (
              <>
                <div className="scene-layout">
                  <div className="scene-list">
                    {board.scenes.map((scene, index) => (
                      <button
                        key={scene.id}
                        className={`scene-item ${active?.id === scene.id ? 'selected' : ''}`}
                        onClick={() => selectScene(scene.id)}
                      >
                        <span className="scene-num">{String(index + 1).padStart(2, '0')}</span>
                        <span className="scene-name"><b>{scene.title}</b><small>{scene.duration}s · {scene.visualType}</small></span>
                        <span className="reorder">
                          <span onClick={(event) => { event.stopPropagation(); moveScene(index, -1); }}><ChevronUp size={13} /></span>
                          <span onClick={(event) => { event.stopPropagation(); moveScene(index, 1); }}><ChevronDown size={13} /></span>
                        </span>
                      </button>
                    ))}
                  </div>

                  {active && (
                    <div className="scene-detail">
                      <div className="detail-top">
                        <span>SCENE {String(active.order).padStart(2, '0')}</span>
                        <button className="delete" onClick={duplicateScene} title="Duplicate scene"><Plus size={15} /></button>
                        <button className="delete" onClick={removeScene} title="Delete scene"><Trash2 size={15} /></button>
                      </div>
                      <label>SCENE TITLE</label>
                      <input value={active.title} onChange={(event) => patchScene({ title: event.target.value })} />
                      <label>NARRATION</label>
                      <textarea className="narration" value={active.narration} onChange={(event) => patchScene({ narration: event.target.value })} />
                      <label>VISUAL DESCRIPTION</label>
                      <textarea className="visual-input" value={active.visualPrompt} onChange={(event) => patchScene({ visualPrompt: event.target.value })} />
                      <label>EDITABLE ELEMENT LABELS</label>
                      <div className="scene-label-list">
                        {active.elements.map((element, index) => (
                          <div className={`element-editor-row ${selectedElement?.id === element.id ? 'active' : ''}`} key={element.id}>
                          <button className="element-select" onClick={() => setSelectedElementId(element.id)}>{element.type}</button>
                          <input
                            aria-label={`Element ${index + 1} label`}
                            value={element.label}
                            onChange={(event) => patchScene({
                              elements: active.elements.map((item) => item.id === element.id
                                ? { ...item, label: event.target.value }
                                : item),
                            })}
                          />
                          </div>
                        ))}
                      </div>
                      {selectedElement && <>
                        <label>ASSET URL · {selectedElement.label}</label>
                        <input aria-label="Replace element asset URL" placeholder="Asset URL (optional)" value={selectedElement.assetUrl || ''} onChange={(event) => patchScene({ elements: active.elements.map((item) => item.id === selectedElement.id ? { ...item, assetUrl: event.target.value || null } : item) })} />
                        <label>MOTION ACTION · DELAY (MS) · DURATION (MS)</label>
                        <div className="keyframe-row">
                          <select aria-label="Element motion action" value={selectedElement.animations[0]?.type || 'fade-in'} onChange={(event) => patchScene({ elements: active.elements.map((item) => item.id === selectedElement.id ? { ...item, animations: [{ ...(item.animations[0] || newSceneMotion), type: event.target.value as AnimationInstruction['type'] }, ...item.animations.slice(1)] } : item) })}>
                            {['fade-in','slide-in','scale-in','pulse','rotate','reveal','flow'].map((action) => <option key={action} value={action}>{action}</option>)}
                          </select>
                          <input aria-label="Element motion start delay" type="number" min={0} max={60000} value={selectedElement.animations[0]?.delay ?? 0} onChange={(event) => patchScene({ elements: active.elements.map((item) => item.id === selectedElement.id ? { ...item, animations: [{ ...(item.animations[0] || newSceneMotion), delay: Number(event.target.value) }, ...item.animations.slice(1)] } : item) })} />
                          <input aria-label="Element motion duration" type="number" min={1} max={60000} value={selectedElement.animations[0]?.duration ?? 500} onChange={(event) => patchScene({ elements: active.elements.map((item) => item.id === selectedElement.id ? { ...item, animations: [{ ...(item.animations[0] || newSceneMotion), duration: Number(event.target.value) }, ...item.animations.slice(1)] } : item) })} />
                        </div>
                      </>}
                      {active.connections.length > 0 && (
                        <>
                          <label>EDITABLE CONNECTOR LABELS</label>
                          <div className="scene-label-list">
                            {active.connections.map((connection, index) => (
                              <input
                                key={connection.id}
                                aria-label={`Connector ${index + 1} label`}
                                value={connection.label}
                                onChange={(event) => patchScene({
                                  connections: active.connections.map((item) => item.id === connection.id
                                    ? { ...item, label: event.target.value }
                                    : item),
                                })}
                              />
                            ))}
                          </div>
                        </>
                      )}
                      <label>EDITABLE ANNOTATIONS</label>
                      <div className="scene-label-list">
                        {active.annotations.map((annotation) => (
                          <input
                            key={annotation.id}
                            aria-label={`Annotation ${annotation.id}`}
                            value={annotation.text}
                            onChange={(event) => patchScene({
                              annotations: active.annotations.map((item) => item.id === annotation.id
                                ? { ...item, text: event.target.value }
                                : item),
                            })}
                          />
                        ))}
                        <button className="annotation-add" onClick={addAnnotation}>+ Add annotation</button>
                      </div>
                      <div className="duration-row">
                        <label>DURATION (SECONDS)</label>
                        <input
                          type="number"
                          min={Math.min(60, Math.max(
                            2,
                            Math.ceil(getSceneRequiredDurationFrames(active, REMOTION_FPS) / REMOTION_FPS),
                          ))}
                          max={60}
                          value={active.duration}
                          onChange={(event) => {
                            const nextDuration = Number(event.target.value);
                            if (Number.isFinite(nextDuration)) patchScene({ duration: nextDuration });
                          }}
                        />
                      </div>
                      <div className="motion-editor">
                        <label>CAMERA MOVEMENT</label>
                        <select
                          value={active.camera?.effect || 'none'}
                          onChange={(event) => patchScene({
                            camera: {
                              effect: event.target.value as CameraInstruction['effect'],
                              startTime: active.camera?.startTime || 0,
                              endTime: active.camera?.endTime ?? active.duration,
                              startScale: active.camera?.startScale || 1,
                              endScale: active.camera?.endScale || 1.12,
                              direction: active.camera?.direction || 'none',
                              targetObjectId: active.camera?.targetObjectId || null,
                            },
                          })}
                        >
                          <option value="none">None</option>
                          <option value="zoom-in">Zoom in</option>
                          <option value="zoom-out">Zoom out</option>
                          <option value="pan">Pan</option>
                          <option value="follow-object">Follow object</option>
                        </select>
                        <label>CAMERA END SCALE</label>
                        <input
                          type="number"
                          min={0.5}
                          max={3}
                          step={0.05}
                          value={active.camera?.endScale || 1}
                          onChange={(event) => patchScene({
                            camera: { ...(active.camera || {
                              effect: 'none',
                              startTime: 0,
                              endTime: active.duration,
                              startScale: 1,
                              endScale: 1,
                              direction: 'none',
                              targetObjectId: null,
                            }), endScale: Number(event.target.value) },
                          })}
                        />
                        <label>CHARACTER</label>
                        <div className="keyframe-row">
                          <select
                            value={active.characterAnimation?.gesture || 'none'}
                            onChange={(event) => patchScene({
                              characterAnimation: {
                                ...(active.characterAnimation || {
                                  gesture: 'none',
                                  expression: 'neutral',
                                  lipSync: false,
                                  startTime: 0,
                                  endTime: active.duration,
                                  visemes: [],
                                }),
                                gesture: event.target.value as GestureEffect,
                              },
                            })}
                          >
                            {['none','wave','point','nod','shrug','count','emphasize'].map((gesture) => (
                              <option key={gesture} value={gesture}>{gesture}</option>
                            ))}
                          </select>
                          <select
                            value={active.characterAnimation?.expression || 'neutral'}
                            onChange={(event) => patchScene({
                              characterAnimation: {
                                ...(active.characterAnimation || {
                                  gesture: 'none',
                                  lipSync: false,
                                  startTime: 0,
                                  endTime: active.duration,
                                  visemes: [],
                                }),
                                expression: event.target.value as CharacterExpression,
                              },
                            })}
                          >
                            {['neutral','happy','focused','surprised','concerned'].map((expression) => (
                              <option key={expression} value={expression}>{expression}</option>
                            ))}
                          </select>
                        </div>
                        <label>ELEMENT KEYFRAME</label>
                        {active.elements.map((element) => (
                          <div className="keyframe-row" key={element.id}>
                            <span>{element.label}</span>
                            <select
                              value={element.animations[0]?.type || 'fade-in'}
                              onChange={(event) => patchScene({
                                elements: active.elements.map((item) => item.id === element.id
                                  ? {
                                    ...item,
                                    animations: [{
                                      ...(item.animations[0] || newSceneMotion),
                                      type: event.target.value as AnimationInstruction['type'],
                                    }, ...item.animations.slice(1)],
                                  }
                                  : item),
                              })}
                            >
                              {['fade-in','slide-in','scale-in','pulse','bounce','float','reveal','rotate','follow-path','highlight','emphasis','flow'].map((effect) => (
                                <option key={effect} value={effect}>{effect}</option>
                              ))}
                            </select>
                            <input
                              type="number"
                              min={0}
                              max={30000}
                              value={element.animations[0]?.duration || 500}
                              onChange={(event) => patchScene({
                                elements: active.elements.map((item) => item.id === element.id
                                  ? {
                                    ...item,
                                    animations: [{
                                      ...(item.animations[0] || newSceneMotion),
                                      duration: Number(event.target.value),
                                    }, ...item.animations.slice(1)],
                                  }
                                  : item),
                              })}
                              aria-label={`${element.label} keyframe duration`}
                            />
                          </div>
                        ))}
                        <label>SUBTITLES</label>
                        {(active.subtitles || []).map((subtitle, index) => (
                          <div className="subtitle-row" key={`${subtitle.startTime}-${index}`}>
                            <input
                              value={subtitle.text}
                              onChange={(event) => patchScene({
                                subtitles: (active.subtitles || []).map((item, itemIndex) =>
                                  itemIndex === index ? { ...item, text: event.target.value } : item
                                ),
                              })}
                            />
                            <input
                              type="number"
                              min={0}
                              value={subtitle.startTime}
                              onChange={(event) => patchScene({
                                subtitles: (active.subtitles || []).map((item, itemIndex) =>
                                  itemIndex === index ? { ...item, startTime: Number(event.target.value) } : item
                                ),
                              })}
                              aria-label={`Subtitle ${index + 1} start`}
                            />
                            <input
                              type="number"
                              min={0}
                              value={subtitle.endTime}
                              onChange={(event) => patchScene({
                                subtitles: (active.subtitles || []).map((item, itemIndex) =>
                                  itemIndex === index ? { ...item, endTime: Number(event.target.value) } : item
                                ),
                              })}
                              aria-label={`Subtitle ${index + 1} end`}
                            />
                          </div>
                        ))}
                        {(active.foregroundLayers || []).map((layer) => (
                          <div className="layer-row" key={layer.id}>
                            <span>{layer.id}</span>
                            <input
                              type="number"
                              min={0}
                              max={20}
                              value={layer.zIndex}
                              onChange={(event) => patchScene({
                                foregroundLayers: (active.foregroundLayers || []).map((item) =>
                                  item.id === layer.id
                                    ? { ...item, zIndex: Number(event.target.value) }
                                    : item
                                ),
                              })}
                              aria-label={`${layer.id} layer z-index`}
                            />
                          </div>
                        ))}
                      </div>
                      <div className="regen">
                        <div className="regen-title"><RefreshCw size={14} /> REGENERATE THIS SCENE</div>
                        <select value={mode} onChange={(event) => setMode(event.target.value)}>
                          <option value="visual_and_narration">Visual + narration</option>
                          <option value="visual_only">Visual only</option>
                          <option value="narration_only">Narration only</option>
                          <option value="creative_interpretation">Creative interpretation</option>
                        </select>
                        <textarea value={instruction} onChange={(event) => setInstruction(event.target.value)} />
                        <button className="secondary full" disabled={busy} onClick={regenerateScene}>
                          <RefreshCw size={15} />{busy ? 'Regenerating...' : 'Regenerate selected scene'}
                        </button>
                        <div className="illustration-status">
                          Illustration: {active.imageGenerationStatus}
                          {active.imageGenerationError ? ` — ${active.imageGenerationError}` : ''}
                        </div>
                        <button className="secondary full" disabled={busy} onClick={regenerateSceneIllustration}>
                          <Sparkles size={15} />{busy ? 'Generating...' : active.videoAssetUrl ? 'Refresh scene visual' : 'Generate scene visual'}
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                <div className="preview">
                  <div className="preview-head">
                    <div><span className="step">03</span><b>Motion preview</b></div>
                    <div className="preview-actions">
                      <button className="play-full" onClick={playFullStoryboard}>
                        <Play size={13} /> Play full storyboard
                      </button>
                      <span className="preview-label">LIVE SCENE PREVIEW</span>
                    </div>
                  </div>
                  {active && (
                    <>
                      <div className="remotion-preview">
                        <b>Deterministic Remotion preview</b>
                        <Player
                          ref={remotionPlayer}
                          key={board.id}
                          component={RemotionStoryboard}
                          inputProps={{
                            storyboard: board,
                            assetBaseUrl: getAssetUrl('/'),
                            reducedMotion,
                            sceneDurationFrames,
                          }}
                          durationInFrames={storyboardFrameCount}
                          compositionWidth={REMOTION_WIDTH}
                          compositionHeight={REMOTION_HEIGHT}
                          fps={REMOTION_FPS}
                          style={{ width: '100%', aspectRatio: '16 / 9', borderRadius: 10 }}
                        />
                      </div>
                      <div className="playback">
                        <div className="playback-controls">
                          <button aria-label="Previous scene" title="Previous scene" disabled={activeIndex <= 0} onClick={() => navigateScene(-1)}>
                            <ChevronLeft size={17} />
                          </button>
                          <button className="play-toggle" aria-label={playing ? 'Pause' : elapsed > 0 ? 'Resume' : 'Play'} onClick={togglePlayback}>
                            {playing ? <Pause size={16} /> : <Play size={16} />}
                            <span>{playing ? 'Pause' : elapsed > 0 && elapsed < activePlaybackDuration ? 'Resume' : 'Play'}</span>
                          </button>
                          <button aria-label="Restart scene" title="Restart scene" onClick={() => resetPlayback(true)}>
                            <RotateCcw size={16} />
                          </button>
                          <button aria-label="Next scene" title="Next scene" disabled={activeIndex >= board.scenes.length - 1} onClick={() => navigateScene(1)}>
                            <ChevronRight size={17} />
                          </button>
                          <button
                            className="voice-toggle"
                            aria-label={voiceEnabled ? 'Turn spoken narration off' : 'Turn spoken narration on'}
                            aria-pressed={voiceEnabled}
                            title={hasGeneratedNarration ? 'Mute narration' : 'Mute browser speech narration'}
                            onClick={toggleVoiceNarration}
                          >
                            {voiceEnabled ? <Volume2 size={16} /> : <VolumeX size={16} />}
                            <span>{voiceEnabled ? 'Voice on' : 'Voice off'}</span>
                          </button>
                          <label className="volume-control">
                            <span className="sr-only">Narration volume</span>
                            <input
                              type="range"
                              aria-label="Narration volume"
                              min="0"
                              max="1"
                              step="0.05"
                              value={audioVolume}
                              onChange={(event) => setAudioVolume(Number(event.target.value))}
                            />
                          </label>
                          <select
                            className="speech-select"
                            aria-label="OpenAI narration voice"
                            value={selectedNarrationVoiceId}
                            disabled={narrationVoices.length === 0 || narrationBusy}
                            onChange={(event) => setSelectedNarrationVoiceId(event.target.value)}
                          >
                            {narrationVoices.map((voice) => (
                              <option key={voice.id} value={voice.id}>{voice.name}</option>
                            ))}
                          </select>
                          <select
                            className="speech-select"
                            aria-label="Browser narration voice"
                            value={selectedVoiceURI}
                            disabled={!speechSupported || playing || speechVoices.length === 0}
                            onChange={(event) => {
                              setSelectedVoiceURI(event.target.value);
                            }}
                          >
                            <option value="">Automatic English voice</option>
                            {speechVoices.map((voice) => (
                              <option key={voice.voiceURI} value={voice.voiceURI}>
                                {voice.name} ({voice.lang})
                              </option>
                            ))}
                          </select>
                          <select
                            className="speech-select speech-rate"
                            aria-label="Narration speed"
                            value={speechRate}
                            disabled={!speechSupported || playing}
                            onChange={(event) => {
                              setSpeechRate(Number(event.target.value));
                            }}
                          >
                            <option value={0.85}>Slow</option>
                            <option value={0.95}>Natural</option>
                            <option value={1.05}>Fast</option>
                          </select>
                        </div>
                        <div className="playback-progress">
                          <div className="progress-meta">
                            <span>SCENE {String(activeIndex + 1).padStart(2, '0')} / {String(board.scenes.length).padStart(2, '0')}</span>
                            <span>{formatTime(completedDuration + elapsed)} / {formatTime(storyboardDuration)}</span>
                          </div>
                          <div
                            className="progress-track"
                            role="progressbar"
                            aria-label="Storyboard progress"
                            aria-valuemin={0}
                            aria-valuemax={100}
                            aria-valuenow={Math.round(totalProgress)}
                          >
                            <span style={{ width: `${totalProgress}%` }} />
                          </div>
                        </div>
                      </div>
                      <div className="narration-audio-panel">
                        <div className="narration-audio-status">
                          Narration audio: {active.narrationAudio?.generationStatus || 'not generated'}
                          {active.narrationAudio?.generationStatus === 'ready'
                            ? ` (${active.narrationAudio.voiceId})`
                            : ''}
                          {active.narrationAudio?.generationError
                            ? ` — ${active.narrationAudio.generationError}`
                            : ''}
                        </div>
                        {selectedNarrationVoiceId === 'browser' ? (
                          <span className="narration-audio-status">
                            Demo mode uses browser speech; no audio file is generated.
                          </span>
                        ) : (
                          <button
                            className="secondary"
                            disabled={narrationBusy || busy || playing || narrationVoices.length === 0}
                            onClick={regenerateSceneNarration}
                          >
                            <Sparkles size={15} />
                            {narrationBusy
                              ? 'Generating narration...'
                              : active.narrationAudio?.generationStatus === 'ready'
                                ? 'Regenerate narration'
                                : 'Generate narration'}
                          </button>
                        )}
                        {voiceOptionsError && (
                          <p className="voice-message" role="status">{voiceOptionsError}</p>
                        )}
                        {active.narrationAudio?.generationStatus === 'ready'
                          && active.narrationAudio.audioAssetUrl && (
                            <audio
                              key={`${active.id}:${active.narrationAudio.audioAssetUrl}`}
                              ref={audioRef}
                              src={getAssetUrl(active.narrationAudio.audioAssetUrl)}
                              controls
                              preload="metadata"
                              aria-label={`Preview narration for ${active.title}`}
                              onTimeUpdate={synchronizeSceneClockFromAudio}
                              onSeeked={synchronizeSceneClockFromAudio}
                            />
                          )}
                      </div>
                      {speechError && <p className="voice-message" role="status">{speechError}</p>}
                      {!speechSupported && (
                        <p className="voice-message">Browser speech is unavailable; captions remain enabled.</p>
                      )}
                      <div className="timeline-editor" aria-label="Story timeline editor">
                        <div className="timeline-head">
                          <b>Timeline</b>
                          <span>{formatTime(storyboardDuration)}</span>
                        </div>
                        <div className="timeline-track timeline-track--scenes">
                          <span className="timeline-track-label">Scenes</span>
                          <div className="timeline-lane">
                            {sceneTimelineBlocks.map(({ scene, range }) => {
                              const width = (range?.durationFrames || 0) / timelineDurationFrames * 100;
                              return (
                                <button
                                  key={scene.id}
                                  className={`timeline-block ${scene.id === active.id ? 'selected' : ''}`}
                                  style={{ width: `${Math.max(1, width)}%` }}
                                  onClick={() => selectScene(scene.id)}
                                  title={scene.title}
                                >
                                  {scene.order}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                        <div className="timeline-track">
                          <span className="timeline-track-label">Audio</span>
                          <div className="timeline-lane">
                            {activeAudioRange && (
                              <span
                                className="timeline-audio"
                                style={{
                                  position: 'absolute',
                                  left: `${activeAudioRange.startFrame / timelineDurationFrames * 100}%`,
                                  width: `${Math.max(1, activeAudioRange.durationFrames / timelineDurationFrames * 100)}%`,
                                }}
                              >
                                {active.narrationAudio?.generationStatus === 'ready' ? 'Generated narration' : 'Narration'}
                              </span>
                            )}
                          </div>
                        </div>
                        <div className="timeline-track">
                          <span className="timeline-track-label">Subtitles</span>
                          <div className="timeline-lane">
                            {activeSubtitleSegments.map((subtitle) => (
                              <span
                                key={subtitle.targetId}
                                className="timeline-caption"
                                style={{
                                  left: `${subtitle.startFrame / timelineDurationFrames * 100}%`,
                                  width: `${Math.max(1, subtitle.durationFrames / timelineDurationFrames * 100)}%`,
                                }}
                                title={subtitle.text}
                              />
                            ))}
                          </div>
                        </div>
                        {active.elements.map((element) => (
                          <div className="timeline-track" key={element.id}>
                            <span className="timeline-track-label">{element.label}</span>
                            <div className="timeline-lane">
                              {(frameTimeline?.visualEvents || [])
                                .filter((event) => (
                                  event.sceneId === active.id && event.targetId === `element:${element.id}`
                                ))
                                .map((animation) => (
                                  <span
                                    key={`${animation.targetId}-${animation.startFrame}-${animation.effect}`}
                                    className="timeline-keyframe"
                                    style={{
                                      left: `${animation.startFrame / timelineDurationFrames * 100}%`,
                                      width: `${Math.max(1, animation.durationFrames / timelineDurationFrames * 100)}%`,
                                    }}
                                    title={`${animation.effect} · frames ${animation.startFrame}–${animation.endFrame}`}
                                  />
                                ))}
                            </div>
                          </div>
                        ))}
                      </div>
                    </>
                  )}
                </div>
              </>
            )}
          </section>
        </section>

        <footer>
          <span>EXPLAINMOTION AI</span><span>Make every idea easier to understand.</span><span>HACKATHON EDITION · 0.1</span>
        </footer>
      </main>
    </div>
  );
}
