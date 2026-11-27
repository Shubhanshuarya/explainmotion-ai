import { expect, test } from 'vitest';
import { PlaybackController } from '../src/playbackController.ts';

test('pause and resume preserve scene position and advance to completion', () => {
  const player = new PlaybackController();
  player.setDuration(1000);
  player.play();
  expect(player.advance(400).elapsedMilliseconds).toBe(400);

  player.pause();
  expect(player.advance(300).elapsedMilliseconds).toBe(400);
  expect(player.snapshot().playing).toBe(false);

  player.play();
  const completed = player.advance(600);
  expect(completed.elapsedMilliseconds).toBe(1000);
  expect(completed.playing).toBe(false);
  expect(completed.progress).toBe(100);
});

test('restart resets progress and can resume playback immediately', () => {
  const player = new PlaybackController();
  player.setDuration(800);
  player.play();
  player.advance(500);

  const restarted = player.restart(true);
  expect(restarted.elapsedMilliseconds).toBe(0);
  expect(restarted.progress).toBe(0);
  expect(restarted.playing).toBe(true);
  expect(player.advance(200).elapsedMilliseconds).toBe(200);
});

test('duration changes clamp elapsed time and zero-duration playback stays stopped', () => {
  const player = new PlaybackController();
  player.setDuration(1000);
  player.play();
  player.advance(800);

  expect(player.setDuration(500).elapsedMilliseconds).toBe(500);
  expect(player.snapshot().playing).toBe(false);
  expect(player.setDuration(0).progress).toBe(0);
  expect(player.play().playing).toBe(false);
});

test('seeking follows an audio preview position without changing the playing state', () => {
  const player = new PlaybackController();
  player.setDuration(3000);
  player.play();

  const moved = player.seek(1200);
  expect(moved.elapsedMilliseconds).toBe(1200);
  expect(moved.playing).toBe(true);
  expect(player.seek(4000).elapsedMilliseconds).toBe(3000);
  expect(player.snapshot().playing).toBe(false);
});
