export type PlaybackSnapshot = {
  elapsedMilliseconds: number;
  durationMilliseconds: number;
  playing: boolean;
  progress: number;
};

export class PlaybackController {
  private elapsedMilliseconds = 0;
  private durationMilliseconds = 0;
  private playing = false;

  setDuration(durationMilliseconds: number): PlaybackSnapshot {
    this.durationMilliseconds = Math.max(0, durationMilliseconds);
    this.elapsedMilliseconds = Math.min(this.elapsedMilliseconds, this.durationMilliseconds);
    if (this.durationMilliseconds === 0 || this.elapsedMilliseconds >= this.durationMilliseconds) {
      this.playing = false;
    }
    return this.snapshot();
  }

  play(): PlaybackSnapshot {
    if (this.durationMilliseconds === 0) return this.snapshot();
    if (this.elapsedMilliseconds >= this.durationMilliseconds) this.elapsedMilliseconds = 0;
    this.playing = true;
    return this.snapshot();
  }

  pause(): PlaybackSnapshot {
    this.playing = false;
    return this.snapshot();
  }

  restart(autoplay = false): PlaybackSnapshot {
    this.elapsedMilliseconds = 0;
    this.playing = autoplay && this.durationMilliseconds > 0;
    return this.snapshot();
  }

  advance(deltaMilliseconds: number): PlaybackSnapshot {
    if (!this.playing) return this.snapshot();
    this.elapsedMilliseconds = Math.min(
      this.durationMilliseconds,
      this.elapsedMilliseconds + Math.max(0, deltaMilliseconds),
    );
    if (this.elapsedMilliseconds >= this.durationMilliseconds) this.playing = false;
    return this.snapshot();
  }

  seek(elapsedMilliseconds: number): PlaybackSnapshot {
    this.elapsedMilliseconds = Math.min(
      this.durationMilliseconds,
      Math.max(0, elapsedMilliseconds),
    );
    if (this.elapsedMilliseconds >= this.durationMilliseconds) this.playing = false;
    return this.snapshot();
  }

  snapshot(): PlaybackSnapshot {
    return {
      elapsedMilliseconds: this.elapsedMilliseconds,
      durationMilliseconds: this.durationMilliseconds,
      playing: this.playing,
      progress: this.durationMilliseconds
        ? (this.elapsedMilliseconds / this.durationMilliseconds) * 100
        : 0,
    };
  }
}
