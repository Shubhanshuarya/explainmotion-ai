import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  generateSceneScript,
  generateSceneVideo,
  getVideoConfig,
  mergeSceneVideos,
  saveMasterScript,
  type SceneVideoResult,
} from './api';
import type { MasterScript, Scene, Storyboard } from './types';

type Status = 'idle' | 'loading' | 'error';
type Quality = 'draft' | 'final';
type Merged = { url: string; seconds?: number; scenes?: number };

export type SceneVideosApi = {
  config: { model: string; resolution: string; draftResolution: string } | null;
  videos: Record<string, string>;
  results: Record<string, SceneVideoResult>;
  videoStatus: Record<string, Status>;
  videoErrors: Record<string, string>;
  scripts: Record<string, string>;
  scriptStatus: Record<string, Status>;
  scriptErrors: Record<string, string>;
  presenter: string | null;
  merged: Merged | null;
  merging: boolean;
  mergeError: string;
  readyCount: number;
  total: number;
  allReady: boolean;
  writeScript: (scene: Scene) => Promise<void>;
  editScript: (sceneId: string, text: string) => void;
  saveScripts: () => Promise<void>;
  runVideo: (scene: Scene, quality: Quality) => Promise<void>;
  mergeAll: () => Promise<void>;
};

const Ctx = createContext<SceneVideosApi | null>(null);

export function useSceneVideos(): SceneVideosApi {
  const value = useContext(Ctx);
  if (!value) throw new Error('useSceneVideos must be used inside SceneVideosProvider');
  return value;
}

/**
 * Everything about the per-scene AI videos in one place, so the scene editor (script + video buttons) and the
 * "join all scene videos" panel share the same state. Paid video generation only ever starts from a click.
 */
export function SceneVideosProvider({
  board,
  initialVideos,
  initialPresenter,
  initialMerged,
  initialMaster,
  onResultId,
  children,
}: {
  board: Storyboard;
  initialVideos: Record<string, string>;
  initialPresenter: string | null;
  initialMerged: string | null;
  initialMaster: MasterScript | null;
  onResultId: (id: string) => void;
  children: ReactNode;
}) {
  const [config, setConfig] = useState<SceneVideosApi['config']>(null);
  const [videos, setVideos] = useState<Record<string, string>>(initialVideos);
  const [results, setResults] = useState<Record<string, SceneVideoResult>>({});
  const [videoStatus, setVideoStatus] = useState<Record<string, Status>>({});
  const [videoErrors, setVideoErrors] = useState<Record<string, string>>({});
  const [master, setMaster] = useState<MasterScript | null>(initialMaster);
  const [scriptStatus, setScriptStatus] = useState<Record<string, Status>>({});
  const [scriptErrors, setScriptErrors] = useState<Record<string, string>>({});
  const [presenter, setPresenter] = useState<string | null>(initialPresenter);
  const [merged, setMerged] = useState<Merged | null>(initialMerged ? { url: initialMerged } : null);
  const [merging, setMerging] = useState(false);
  const [mergeError, setMergeError] = useState('');

  useEffect(() => {
    getVideoConfig().then(setConfig).catch(() => setConfig(null));
  }, []);

  const scripts = useMemo(
    () => Object.fromEntries((master?.scenes ?? []).map((entry) => [entry.sceneId, entry.visualPrompt])),
    [master],
  );

  const adopt = useCallback((resultId: string | undefined) => {
    if (resultId && resultId !== board.resultId) onResultId(resultId);
  }, [board.resultId, onResultId]);

  const writeScript = useCallback(async (scene: Scene) => {
    setScriptStatus((s) => ({ ...s, [scene.id]: 'loading' }));
    setScriptErrors((e) => ({ ...e, [scene.id]: '' }));
    try {
      const result = await generateSceneScript(board, scene.id);
      setMaster(result.script);
      adopt(result.resultId);
      setScriptStatus((s) => ({ ...s, [scene.id]: 'idle' }));
    } catch (cause) {
      setScriptStatus((s) => ({ ...s, [scene.id]: 'error' }));
      setScriptErrors((e) => ({ ...e, [scene.id]: cause instanceof Error ? cause.message : 'Could not write the script.' }));
    }
  }, [board, adopt]);

  const editScript = useCallback((sceneId: string, text: string) => {
    setMaster((current) => current && {
      ...current,
      scenes: current.scenes.map((entry) => (entry.sceneId === sceneId ? { ...entry, visualPrompt: text } : entry)),
    });
  }, []);

  const saveScripts = useCallback(async () => {
    if (!master || !board.resultId) return;
    try {
      await saveMasterScript(board.resultId, master);
    } catch {
      /* the next edit or blur tries again */
    }
  }, [master, board.resultId]);

  const runVideo = useCallback(async (scene: Scene, quality: Quality) => {
    setVideoStatus((s) => ({ ...s, [scene.id]: 'loading' }));
    setVideoErrors((e) => ({ ...e, [scene.id]: '' }));
    try {
      const result = await generateSceneVideo(board, scene.id, quality);
      // cache-bust so a regenerated clip replaces the previous one in the player
      setVideos((v) => ({ ...v, [scene.id]: `${result.videoUrl}?t=${Date.now()}` }));
      setResults((r) => ({ ...r, [scene.id]: result }));
      setMerged(null); // a new scene clip makes any joined video out of date
      adopt(result.resultId);
      if (result.presenterImageUrl) setPresenter(`${result.presenterImageUrl}?t=${Date.now()}`);
      setVideoStatus((s) => ({ ...s, [scene.id]: 'idle' }));
    } catch (cause) {
      setVideoStatus((s) => ({ ...s, [scene.id]: 'error' }));
      setVideoErrors((e) => ({ ...e, [scene.id]: cause instanceof Error ? cause.message : 'Video generation failed.' }));
    }
  }, [board, adopt]);

  const total = board.scenes.length;
  const readyCount = board.scenes.filter((scene) => videos[scene.id]).length;
  const allReady = total > 0 && readyCount === total;

  const mergeAll = useCallback(async () => {
    if (!board.resultId || !allReady) return;
    setMerging(true);
    setMergeError('');
    try {
      const result = await mergeSceneVideos(board.resultId, board.scenes.map((scene) => scene.id));
      setMerged({ url: `${result.url}?t=${Date.now()}`, seconds: result.seconds, scenes: result.sceneCount });
    } catch (cause) {
      setMergeError(cause instanceof Error ? cause.message : 'The scene videos could not be joined.');
    } finally {
      setMerging(false);
    }
  }, [board, allReady]);

  const value: SceneVideosApi = {
    config, videos, results, videoStatus, videoErrors, scripts, scriptStatus, scriptErrors, presenter, merged, merging,
    mergeError, readyCount, total, allReady, writeScript, editScript, saveScripts, runVideo, mergeAll,
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
