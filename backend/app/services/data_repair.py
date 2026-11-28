"""One-time, idempotent repair of data saved while narration lengths were read from broken WAV headers.

Symptoms it fixes: every scene lasting 60 s and a preview player showing thousands of minutes. It touches only what is
wrong: WAV headers, a narration's stored duration (with its word timings and subtitles), and the scene length.
Nothing is deleted and nothing is regenerated, so it costs nothing.
"""
import json
import logging
import math
from pathlib import Path

from app.core.config import settings
from app.services.narration_audio_generator import NarrationAudioGenerator
from app.services.wav_fix import repair_wav_file

logger = logging.getLogger(__name__)
_IMPLAUSIBLE_SECONDS = 180  # one scene's narration is never this long


def _fix_audio_metadata(meta: dict, seconds: float) -> bool:
    if abs(meta.get("audioDuration", 0) - seconds) < 0.05:
        return False
    text = meta.get("narrationText", "")
    meta["audioDuration"] = seconds
    meta["wordTimestamps"] = [
        w.model_dump(mode="json") for w in NarrationAudioGenerator._word_timestamps(text, seconds)
    ]
    return True


def repair_saved_data() -> dict:
    """Returns counts of what was repaired. Safe to run on every start."""
    counts = {"wav": 0, "audio_meta": 0, "storyboards": 0}
    seconds_by_asset: dict[str, float] = {}

    audio_dir = settings.narration_asset_dir
    if audio_dir.is_dir():
        for wav in audio_dir.glob("*.wav"):
            seconds = repair_wav_file(wav)
            if seconds is None:
                continue
            seconds_by_asset[wav.stem] = seconds
            meta_path = wav.with_suffix(".json")
            if meta_path.is_file():
                try:
                    meta = json.loads(meta_path.read_text("utf-8"))
                    if _fix_audio_metadata(meta, seconds):
                        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
                        counts["audio_meta"] += 1
                except (OSError, ValueError):
                    logger.warning("Could not repair narration metadata for %s", wav.name)

    root = settings.results_dir
    if not root.is_dir():
        return counts
    for folder in root.iterdir():
        # copies of the voice-over kept inside each result
        for wav in (folder / "audio").glob("*.wav") if (folder / "audio").is_dir() else []:
            repair_wav_file(wav)
        path = folder / "storyboard.json"
        if not path.is_file():
            continue
        try:
            board = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        changed = False
        for scene in board.get("scenes", []):
            audio = scene.get("narrationAudio")
            if not audio or audio.get("generationStatus") != "ready":
                continue
            seconds = seconds_by_asset.get(audio.get("assetId", ""))
            if seconds is None and audio.get("audioDuration", 0) > _IMPLAUSIBLE_SECONDS:
                copy = folder / "audio" / f"{scene.get('id')}.wav"
                seconds = repair_wav_file(copy) if copy.is_file() else None
            if seconds is None:
                continue
            if _fix_audio_metadata(audio, seconds):
                scene["subtitles"] = [
                    s.model_dump(mode="json") for s in NarrationAudioGenerator._subtitle_segments(audio["narrationText"], seconds)
                ]
                changed = True
            wanted = min(60, max(5, math.ceil(seconds) + 1))
            if scene.get("duration") == 60 and wanted < 60:  # 60 s is the cap the broken length was clamped to
                scene["duration"] = wanted
                changed = True
        if changed:
            board["totalDuration"] = max(1, sum(s.get("duration", 0) for s in board.get("scenes", [])))
            path.write_text(json.dumps(board, ensure_ascii=False, indent=2), encoding="utf-8")
            meta_path = folder / "meta.json"
            try:
                meta = json.loads(meta_path.read_text("utf-8"))
                meta["totalDuration"] = board["totalDuration"]
                meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            except (OSError, ValueError):
                pass
            counts["storyboards"] += 1
    if any(counts.values()):
        logger.info("Repaired saved narration timing: %s", counts)
    return counts
