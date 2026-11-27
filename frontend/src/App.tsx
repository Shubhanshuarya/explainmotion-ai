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
} from './api';
import SceneRenderer from './SceneRenderer';
import { estimateNarrationDurationMilliseconds } from './narrationTiming';
import { getSceneAnimationDuration, SceneTransitionManager } from './animationEngine';
import { PlaybackController } from './playbackController';
import { synchronizeAudioPlayback } from './audioPlayback';
import type {
  AnimationInstruction,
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
  const [source, setSource] = useState(sample);
  const [board, setBoard] = useState<Storyboard | null>(null);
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

  return (
    <div className="app">
      <header>
        <div className="brand">
          <div className="logo"><Clapperboard size={21} /></div>
          <div><b>ExplainMotion</b><small>AI STORY STUDIO</small></div>
        </div>
        <div className="top-right">
          <span className="status-dot" /> Hackathon workspace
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
                <p>{board ? `${board.scenes.length} scenes · ${board.totalDuration}s planned` : 'Your generated scenes will appear here'}</p>
              </div>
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
                      <div className="duration-row">
                        <label>DURATION (SECONDS)</label>
                        <input type="number" min={2} max={60} value={active.duration} onChange={(event) => patchScene({ duration: Number(event.target.value) })} />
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
                          <Sparkles size={15} />{busy ? 'Generating...' : 'Generate / refresh illustration'}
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
                      <SceneRenderer
                        key={active.id}
                        scene={active}
                        playing={playing}
                        runId={animationRun}
                        elapsedMilliseconds={elapsed}
                        durationMilliseconds={activePlaybackDuration}
                        spokenCharacterIndex={speechCharacterIndex}
                        transitionManager={sceneTransitionManager.current}
                      />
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
