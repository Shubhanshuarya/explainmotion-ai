export type AudioPlaybackTarget = {
  currentTime: number;
  duration: number;
  play: () => Promise<void>;
  pause: () => void;
};

export async function synchronizeAudioPlayback(
  audio: AudioPlaybackTarget,
  elapsedMilliseconds: number,
  playing: boolean,
): Promise<void> {
  if (!playing) {
    audio.pause();
    return;
  }

  const expectedTime = Math.max(0, elapsedMilliseconds) / 1000;
  const targetTime = Number.isFinite(audio.duration)
    ? Math.min(expectedTime, audio.duration)
    : expectedTime;
  if (Math.abs(audio.currentTime - targetTime) > 0.25) {
    audio.currentTime = targetTime;
  }
  await audio.play();
}
