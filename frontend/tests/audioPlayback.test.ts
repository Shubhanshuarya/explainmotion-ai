import { expect, test } from 'vitest';
import { synchronizeAudioPlayback, type AudioPlaybackTarget } from '../src/audioPlayback';

function fakeAudio(): AudioPlaybackTarget & { playCount: number; pauseCount: number } {
  return {
    currentTime: 0,
    duration: 5,
    playCount: 0,
    pauseCount: 0,
    async play() { this.playCount += 1; },
    pause() { this.pauseCount += 1; },
  };
}

test('scene playback seeks audio to the current position when starting or resuming', async () => {
  const audio = fakeAudio();
  await synchronizeAudioPlayback(audio, 1250, true);

  expect(audio.currentTime).toBe(1.25);
  expect(audio.playCount).toBe(1);
});

test('pausing audio preserves its position, while sync clamps to the audio duration', async () => {
  const audio = fakeAudio();
  audio.currentTime = 2;
  await synchronizeAudioPlayback(audio, 2000, false);
  expect(audio.pauseCount).toBe(1);
  expect(audio.currentTime).toBe(2);

  await synchronizeAudioPlayback(audio, 8000, true);
  expect(audio.currentTime).toBe(5);
});
