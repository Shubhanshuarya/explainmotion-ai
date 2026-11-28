"""Helpers that make small, real, identically-encoded MP4 clips (like the ones Gemini returns) for tests."""
import shutil
import subprocess
from pathlib import Path

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


def make_clip(path: Path, seconds: float = 2, color: str = "blue", freq: int = 440, size: str = "320x180") -> Path:
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=24:duration={seconds}",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={seconds}",
            "-vf", f"hue=h={abs(hash(color)) % 360}", "-c:v", "libx264", "-profile:v", "high", "-bf", "2", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ac", "2", "-ar", "48000", "-b:a", "128k", "-shortest", str(path),
        ],
        check=True,
    )
    return path


def decode_errors(path: Path) -> str:
    done = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "null", "-"], capture_output=True, text=True)
    return done.stderr.strip()


def frame_hashes(path: Path) -> list[str]:
    done = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-f", "framemd5", "-"], capture_output=True, text=True
    )
    return [line.rsplit(", ", 1)[-1] for line in done.stdout.splitlines() if line and not line.startswith("#")]
