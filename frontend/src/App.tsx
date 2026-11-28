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
  generateOutline,
  getResult,
  saveStoryboard,
  getAssetUrl,
  getNarrationVoices,
  regenerate,
  regenerateNarration as requestNarrationRegeneration,
  regenerateVisual,
  exportStoryboard,
} from './api';
import { ScenePreview } from './ScenePreview';
import { ExplainerDownload } from './ExplainerDownload';
import { Home } from './Home';
import { LessonView, type Tab } from './LessonView';
import { Stepper, TopBar, type View } from './TopBar';
import { FlowStep } from './FlowStep';
import { OutlineEditor } from './OutlineEditor';
import { QuizPanel } from './QuizPanel';
import { FullVideoPanel } from './FullVideoPanel';
import { SceneVideoPanel } from './SceneVideoPanel';
import { SceneVideosJoin } from './SceneVideosJoin';
import { SceneVideosProvider } from './SceneVideosContext';
import { Library } from './Library';
import type { FullScript, FullVideoManifest, MasterScript, Quiz } from './types';
import { LessonEditor } from './LessonEditor';
import {
  getSceneStartFrame,
  getStoryboardDurationInFrames,
  REMOTION_FPS,
  REMOTION_HEIGHT,
  REMOTION_WIDTH,
  RemotionStoryboard,
} from './RemotionStoryboard';
import { estimateNarrationDurationMilliseconds } from './narrationTiming';
import { getSceneAnimationDuration, SceneTransitionManager } from './animationEngine';
import { PlaybackController } from './playbackController';
import { synchronizeAudioPlayback } from './audioPlayback';
import type {
  Outline,
  LessonTemplate,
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
  const sceneDuration = Math.max(scene.duration * 1000, getSceneAnimationDuration(scene));
  const generatedAudioDuration = scene.narrationAudio?.generationStatus === 'ready'
    && scene.narrationAudio.audioAssetUrl
    ? scene.narrationAudio.audioDuration * 1000
    : 0;
  const browserSpeechDuration = speechEnabled && generatedAudioDuration === 0
    ? estimateNarrationDurationMilliseconds(scene.narration) / speechRate
    : 0;
  return Math.max(sceneDuration, generatedAudioDuration, browserSpeechDuration);
}

export default function App() {
  const [source, setSource] = useState("");
  const [board, setBoard] = useState<Storyboard | null>(null);
  const [outline, setOutline] = useState<Outline | null>(null);
  const [view, setView] = useState<View>('studio');
  const [tab, setTab] = useState<Tab>('edit');
  const [viewKey, setViewKey] = useState(0);
  const [loadedVideos, setLoadedVideos] = useState<Record<string, string>>({});
  const [loadedPresenter, setLoadedPresenter] = useState<string | null>(null);
  const [loadedMaster, setLoadedMaster] = useState<MasterScript | null>(null);
  const [loadedQuiz, setLoadedQuiz] = useState<Quiz | null>(null);
  const [loadedSceneMerged, setLoadedSceneMerged] = useState<string | null>(null);
  const [loadedScript, setLoadedScript] = useState<FullScript | null>(null);
  const [loadedVideo, setLoadedVideo] = useState<FullVideoManifest | null>(null);
  const [selected, setSelected] = useState('');
  const [audience, setAudience] = useState('School students');
  const [duration, setDuration] = useState(90);
  const durationOk = Number.isInteger(duration) && duration >= 10 && duration <= 600;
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
  const selectedVoice = speechVoices.find((voice) => voice.voiceURI === selectedVoiceURI) || null;
  const hasGeneratedNarration = active?.narrationAudio?.generationStatus === 'ready'
    && Boolean(active.narrationAudio.audioAssetUrl);
  const activePlaybackDuration = active
    ? getScenePlaybackDuration(active, speechSupported, speechRate)
    : 0;
  const storyboardFrameCount = board ? getStoryboardDurationInFrames(board) : 1;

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

  function startNew() {
    setBoard(null);
    setOutline(null);
    setSource('');
    setError('');
    setTab('edit');
    setViewKey((value) => value + 1);
    setLoadedVideos({});
    setLoadedPresenter(null);
    setLoadedMaster(null);
    setLoadedQuiz(null);
    setLoadedSceneMerged(null);
    setLoadedScript(null);
    setLoadedVideo(null);
    setView('studio');
  }

  async function openResult(id: string) {
    setError('');
    try {
      const result = await getResult(id);
      setSource(result.request.sourceText);
      setAudience(result.request.audience);
      setDuration(result.request.duration);
      setViewKey((value) => value + 1);
      setLoadedVideos(result.videos);
      setLoadedPresenter(result.presenterImage ?? null);
      setLoadedMaster(result.script ?? null);
      setLoadedQuiz(result.quiz ?? null);
      setLoadedSceneMerged(result.sceneMerged ?? null);
      setLoadedScript(result.fullScript ?? null);
      setLoadedVideo(result.fullVideo ?? null);
      setOutline(result.storyboard ? null : result.outline);
      setBoard(result.storyboard);
      if (result.storyboard?.scenes[0]) setSelected(result.storyboard.scenes[0].id);
      setTab('edit');
      setView('studio');
    } catch (cause) {
      setError((cause as Error).message);
    }
  }

  // Keep the saved files in sync with edits (debounced).
  useEffect(() => {
    const id = board?.resultId;
    if (!board || !id) return;
    const timer = window.setTimeout(() => {
      saveStoryboard(id, board).catch(() => undefined);
    }, 800);
    return () => window.clearTimeout(timer);
  }, [board]);

  function adoptResultId(resultId: string) {
    setBoard((current) => (current && !current.resultId ? { ...current, resultId } : current));
  }

  async function plan() {
    setBusy(true);
    setError('');
    try {
      setOutline(await generateOutline(source, audience, duration));
      setBoard(null);
      setViewKey((value) => value + 1);
      setLoadedVideos({});
      setLoadedPresenter(null);
      setLoadedMaster(null);
      setLoadedQuiz(null);
      setLoadedSceneMerged(null);
      setLoadedScript(null);
      setLoadedVideo(null);
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function createFromOutline() {
    if (!outline) return;
    setBusy(true);
    setError('');
    try {
      const generated = await generate(source, audience, duration, outline);
      setBoard(generated);
      setViewKey((value) => value + 1);
      setOutline(null);
      const firstScene = generated.scenes[0];
      if (firstScene) setSelected(firstScene.id);
      setTab('edit');
    } catch (cause) {
      setError((cause as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function patchOutlineScene(index: number, patch: Partial<Outline['scenes'][number]>) {
    setOutline((current) => current && ({
      ...current,
      scenes: current.scenes.map((item, i) => (i === index ? { ...item, ...patch } : item)),
    }));
  }

  function moveOutlineScene(index: number, direction: -1 | 1) {
    setOutline((current) => {
      if (!current) return current;
      const target = index + direction;
      if (target < 0 || target >= current.scenes.length) return current;
      const scenes = [...current.scenes];
      [scenes[index], scenes[target]] = [scenes[target], scenes[index]];
      return { ...current, scenes: scenes.map((item, i) => ({ ...item, id: `scene-${i + 1}` })) };
    });
  }

  function removeOutlineScene(index: number) {
    setOutline((current) => current && current.scenes.length > 2 ? ({
      ...current,
      scenes: current.scenes.filter((_, i) => i !== index).map((item, i) => ({ ...item, id: `scene-${i + 1}` })),
    }) : current);
  }

  function addOutlineScene() {
    setOutline((current) => current && current.scenes.length < 30 ? ({
      ...current,
      scenes: [...current.scenes, {
        id: `scene-${current.scenes.length + 1}`,
        title: 'New scene',
        goal: 'Explain one more idea',
        template: 'steps' as LessonTemplate,
      }],
    }) : current);
  }

  function patchScene(patch: Partial<Scene>) {
    if (!board || !active) return;
    const visualChanged = 'title' in patch
      || 'visualPrompt' in patch
      || 'elements' in patch;
    const scenes = board.scenes.map((scene) => {
      if (scene.id !== active.id) return scene;
      const updated = { ...scene, ...patch };
      if ('narration' in patch && scene.narrationAudio) {
        updated.narrationAudio = {
          ...scene.narrationAudio,
          narrationText: updated.narration,
          audioAssetUrl: null,
          audioDuration: 0,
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
            generationStatus: 'pending',
            generationError: null,
          },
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
    setSelected(sceneId);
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

  const storyboardDuration = board?.scenes.reduce(
    (sum, scene) => sum + getScenePlaybackDuration(scene, speechSupported, speechRate),
    0,
  ) || 0;
  const completedDuration = board && activeIndex >= 0
    ? board.scenes.slice(0, activeIndex).reduce(
      (sum, scene) => sum + getScenePlaybackDuration(scene, speechSupported, speechRate),
      0,
    )
    : 0;
  const totalProgress = storyboardDuration
    ? Math.min(100, ((completedDuration + elapsed) / storyboardDuration) * 100)
    : 0;


  const editTab = board && (
    <>
    <div className="x-edit">
      <div className="x-edit-list" role="list" aria-label="Scenes">
        {board.scenes.map((scene, index) => (
          <button key={scene.id} role="listitem" className="x-scene-item" aria-current={active?.id === scene.id} onClick={() => selectScene(scene.id)}>
            <span className="n">{index + 1}</span>
            <span className="t"><b>{scene.title}</b><small>{scene.duration}s</small></span>
            <span className="mv">
              <span title="Move up" onClick={(event) => { event.stopPropagation(); moveScene(index, -1); }}><ChevronUp size={14} /></span>
              <span title="Move down" onClick={(event) => { event.stopPropagation(); moveScene(index, 1); }}><ChevronDown size={14} /></span>
            </span>
          </button>
        ))}
        <button className="btn btn-ghost" onClick={addScene}><Plus size={15} /> Add a scene</button>
      </div>

      {active && (
        <div className="x-edit-card x-fields">
          <div className="x-edit-top">
            <h2>Scene {board.scenes.findIndex((scene) => scene.id === active.id) + 1}</h2>
            <button className="btn btn-ghost btn-sm btn-danger" onClick={removeScene}><Trash2 size={14} /> Delete scene</button>
          </div>

          <div className="x-section">
            <h3>What the narrator says</h3>
            <div>
              <label>Scene title</label>
              <input value={active.title} onChange={(event) => patchScene({ title: event.target.value })} />
              <label>Narration</label>
              <textarea className="narration" rows={6} value={active.narration} onChange={(event) => patchScene({ narration: event.target.value })} />
            </div>
          </div>

          {active.lesson && (
            <div className="x-section">
              <h3>What appears on screen <small>the words, steps and examples shown in the video</small></h3>
              <div><LessonEditor lesson={active.lesson} onChange={(lesson) => patchScene({ lesson })} /></div>
            </div>
          )}

          {!active.lesson && (
            <div className="x-section">
              <h3>What appears on screen</h3>
              <div>
                <label>Visual description</label>
                <textarea className="visual-input" value={active.visualPrompt} onChange={(event) => patchScene({ visualPrompt: event.target.value })} />
                      {!active.lesson && (
                        <>
                      <label>EDITABLE ELEMENT LABELS</label>
                      <div className="scene-label-list">
                        {active.elements.map((element, index) => (
                          <input
                            key={element.id}
                            aria-label={`Element ${index + 1} label`}
                            value={element.label}
                            onChange={(event) => patchScene({
                              elements: active.elements.map((item) => item.id === element.id
                                ? { ...item, label: event.target.value }
                                : item),
                            })}
                          />
                        ))}
                      </div>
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
                        </>
                      )}
              </div>
            </div>
          )}

          <div className="x-section">
            <h3>AI video for this scene <small>write the script, then make the video</small></h3>
            <SceneVideoPanel scene={active} />
          </div>

          <details className="x-fold">
            <summary><span>More options<small>length, short script</small></span></summary>
            <div className="x-fold-body">
                      <div className="duration-row">
                        <label>Scene length (seconds)</label>
                        <input type="number" min={2} max={60} value={active.duration} onChange={(event) => patchScene({ duration: Number(event.target.value) })} />
                      </div>
              {active.lesson && (
                <>
                  <label>Short script for the AI video <small>about 30 words, one 15-second clip</small></label>
                  <textarea
                    className="visual-input"
                    value={active.videoScript ?? ''}
                    placeholder="Leave empty to use the first sentences of the narration."
                    onChange={(event) => patchScene({ videoScript: event.target.value || null })}
                  />
                  <label>What this scene is about</label>
                  <textarea className="visual-input" value={active.visualPrompt} onChange={(event) => patchScene({ visualPrompt: event.target.value })} />
                </>
              )}
                      {!active.lesson && (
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
                      )}
            </div>
          </details>

          <details className="x-fold">
            <summary><span>Rewrite this scene with AI<small>if you want a different version</small></span></summary>
            <div className="x-fold-body">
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
                          <Sparkles size={15} />{busy ? 'Generating...' : 'Generate / refresh illustration'}
                        </button>
                      </div>
            </div>
          </details>
        </div>
      )}
    </div>
    <SceneVideosJoin hasResult={Boolean(board.resultId)} />
    </>
  );

  const studioBody = view === 'library'
    ? <Library onOpen={openResult} />
    : board
      ? (
        <SceneVideosProvider
          key={`scene-videos-${viewKey}`}
          board={board}
          initialVideos={loadedVideos}
          initialPresenter={loadedPresenter}
          initialMerged={loadedSceneMerged}
          initialMaster={loadedMaster}
          onResultId={adoptResultId}
        >
        <LessonView
          board={board}
          tab={tab}
          onTab={setTab}
          active={active}
          onSelectScene={selectScene}
          onNew={startNew}
          onExportGif={() => downloadExport('gif')}
          onCopyJson={() => navigator.clipboard.writeText(JSON.stringify(board, null, 2))}
          watch={<ScenePreview board={board} activeId={active?.id || ''} onActiveChange={selectScene} />}
          download={<ExplainerDownload board={board} />}
          edit={editTab}
          quiz={<QuizPanel key={`quiz-${viewKey}`} board={board} initialQuiz={loadedQuiz} onResultId={adoptResultId} />}
          video={(
            <FullVideoPanel
              key={`full-${viewKey}`}
              board={board}
              initialScript={loadedScript}
              initialVideo={loadedVideo}
              seconds={duration}
              onSecondsChange={setDuration}
              onResultId={adoptResultId}
            />
          )}
        />
        </SceneVideosProvider>
      )
      : outline
        ? (
          <div className="x-plan">
            <Stepper current={1} />
            <div className="x-page-head" style={{ margin: '0 0 18px' }}>
              <h1>Review your scene plan</h1>
              <p>We split your topic into short scenes. Rename, reorder or remove them, then create the scenes. Nothing is written until you click create.</p>
            </div>
            <OutlineEditor
              outline={outline}
              duration={duration}
              busy={busy}
              onChange={setOutline}
              onPatchScene={patchOutlineScene}
              onMove={moveOutlineScene}
              onRemove={removeOutlineScene}
              onAdd={addOutlineScene}
              onCreate={createFromOutline}
              onBack={() => setOutline(null)}
            />
            {error && <div className="x-error" role="alert">{error}</div>}
          </div>
        )
        : (
          <Home
            source={source}
            onSource={setSource}
            audience={audience}
            onAudience={setAudience}
            duration={duration}
            onDuration={setDuration}
            durationOk={durationOk}
            busy={busy}
            error={error}
            onPlan={plan}
            onOpen={openResult}
            onSeeAll={() => setView('library')}
          />
        );

  return (
    <div className="x-app">
      <TopBar view={view} onView={setView} onNew={startNew} />
      <main className="x-main">{studioBody}</main>
      <footer className="x-foot">ExplainMotion · turn any topic into a short video lesson</footer>
    </div>
  );
}
