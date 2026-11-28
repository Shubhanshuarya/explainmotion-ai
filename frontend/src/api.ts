import type { FullScript, FullVideoManifest, LoadedResult, MasterScript, Quiz, NarrationVoiceOptions, Outline, ResultMeta, Scene, Storyboard } from './types';
const base = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
async function request<T>(path: string, body: unknown): Promise<T> { const res = await fetch(`${base}${path}`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)}); if(!res.ok) { const data = await res.json().catch(()=>({})); const detail = data.detail || `Request failed (${res.status})`; const retryAfter = res.headers.get('Retry-After'); throw new Error(retryAfter ? `${detail} Retry-After: ${retryAfter}.` : detail); } return res.json(); }
export const generateOutline = (sourceText:string, audience:string, duration:number) => request<Outline>('/api/storyboards/outline',{sourceText,audience,duration});
export const generate = (sourceText:string, audience:string, duration:number, outline?: Outline) => request<Storyboard>('/api/storyboards/generate',{sourceText,audience,duration,outline: outline ?? null});
export const regenerate = (sourceText:string, storyboard:Storyboard, sceneId:string, mode:string, instruction:string) => request<Scene>('/api/scenes/regenerate',{sourceText,storyboard,sceneId,mode,instruction});
export const regenerateVisual = (scene: Scene) => request<Scene>('/api/scenes/visual/regenerate',{scene});
export const regenerateNarration = (scene: Scene, voiceId: string) => request<Scene>('/api/scenes/narration/regenerate',{scene,voiceId});
export async function exportStoryboard(storyboard: Storyboard, format: 'mp4' | 'gif'): Promise<Blob> {
  const response = await fetch(`${base}/api/exports/render`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ storyboard, format }),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || `Export failed (${response.status})`);
  }
  return response.blob();
}
export async function getNarrationVoices(): Promise<NarrationVoiceOptions> {
  const response = await fetch(`${base}/api/narration/voices`);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return response.json();
}
export function getAssetUrl(url: string) { return new URL(url, `${base}/`).toString(); }
export type SceneVideoResult = {
  sceneId: string;
  resultId: string;
  videoUrl: string;
  quality: 'draft' | 'final';
  presenterImageUrl: string | null;
  speechMatch: number | null;
  transcript: string | null;
};
export async function generateSceneVideo(storyboard: Storyboard, sceneId: string, quality: 'draft' | 'final'): Promise<SceneVideoResult> {
  return request('/api/scenes/video/generate', { storyboard, sceneId, quality });
}
export async function getVideoConfig(): Promise<{ model: string; resolution: string; draftResolution: string; configured: boolean }> {
  const response = await fetch(`${base}/api/video/config`);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json();
}
async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${base}${path}`, init);
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || `Request failed (${response.status})`);
  }
  return response.json();
}
export const listResults = () => call<ResultMeta[]>('/api/results');
export const getResult = (id: string) => call<LoadedResult>(`/api/results/${encodeURIComponent(id)}`);
export const deleteResult = (id: string) => call<{ deleted: boolean }>(`/api/results/${encodeURIComponent(id)}`, { method: 'DELETE' });
export const saveStoryboard = (id: string, storyboard: Storyboard) => call<{ saved: boolean }>(
  `/api/results/${encodeURIComponent(id)}/storyboard`,
  { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(storyboard) },
);
export const generateFullScript = (storyboard: Storyboard, totalSeconds: number) =>
  call<{ resultId: string; script: FullScript }>('/api/full-video/script', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ storyboard, totalSeconds }),
  });
export const saveFullScript = (id: string, script: FullScript) => call<FullScript>(
  `/api/results/${encodeURIComponent(id)}/full-script`,
  { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(script) },
);
export const generateFullVideo = (storyboard: Storyboard, quality: 'draft' | 'final' = 'draft') =>
  call<FullVideoManifest & { resultId: string }>('/api/full-video/generate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ storyboard, quality }),
  });
export const redrawPresenterImage = (id: string, presenter: string, setting: string) => call<{ presenterImage: string }>(
  `/api/results/${encodeURIComponent(id)}/full-video/presenter-image`,
  { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ presenter, setting }) },
);
export const generateMasterScript = (id: string, storyboard: Storyboard) => call<MasterScript>(
  `/api/results/${encodeURIComponent(id)}/script/generate`,
  { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ storyboard }) },
);
export const saveMasterScript = (id: string, script: MasterScript) => call<{ saved: boolean }>(
  `/api/results/${encodeURIComponent(id)}/script`,
  { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(script) },
);
export const mergeFullVideo = (id: string) => call<FullVideoManifest & { resultId: string }>(
  `/api/results/${encodeURIComponent(id)}/full-video/merge`,
  { method: 'POST' },
);
export const generateQuiz = (storyboard: Storyboard, count: number) =>
  call<{ resultId: string; quiz: Quiz }>('/api/quiz/generate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ storyboard, count }),
  });
export const mergeSceneVideos = (id: string, sceneIds: string[]) =>
  call<{ resultId: string; url: string; sceneCount: number; seconds: number }>(
    `/api/results/${encodeURIComponent(id)}/scene-videos/merge`,
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ sceneIds }) },
  );
export const generateSceneScript = (storyboard: Storyboard, sceneId: string) =>
  request<{ resultId: string; script: MasterScript }>('/api/scenes/script/generate', { storyboard, sceneId });
