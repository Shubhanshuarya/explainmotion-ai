import type { NarrationVoiceOptions, Scene, Storyboard } from './types';
const base = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
async function request<T>(path: string, body: unknown): Promise<T> { const res = await fetch(`${base}${path}`, {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)}); if(!res.ok) { const data = await res.json().catch(()=>({})); const detail = data.detail || `Request failed (${res.status})`; const retryAfter = res.headers.get('Retry-After'); throw new Error(retryAfter ? `${detail} Retry-After: ${retryAfter}.` : detail); } return res.json(); }
export const generate = (sourceText:string, audience:string, duration:number) => request<Storyboard>('/api/storyboards/generate',{sourceText,audience,duration});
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
