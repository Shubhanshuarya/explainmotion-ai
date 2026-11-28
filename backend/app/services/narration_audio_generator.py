import asyncio
import hashlib
import io
import json
import logging
import os
import re
import tempfile
import wave
import importlib.util
from pathlib import Path
from uuid import uuid4
from weakref import WeakKeyDictionary

from pydantic import ValidationError

from app.core.config import settings
from app.providers.speech import SpeechProvider, SpeechProviderError, UnsupportedSpeechVoice
from app.schemas.storyboard import (
    NarrationAudio,
    NarrationVoiceOptions,
    Scene,
    SubtitleSegment,
    WordTimestamp,
)

logger = logging.getLogger(__name__)
_AUDIO_LOCKS: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = (
    WeakKeyDictionary()
)


class NarrationAudioGenerator:
    def __init__(self, provider: SpeechProvider):
        self.provider = provider
        self._semaphore = asyncio.Semaphore(2)

    def voice_options(self) -> NarrationVoiceOptions:
        voices = self.provider.available_voices()
        voice_ids = {voice_id for voice_id, _ in voices}
        if settings.openai_speech_voice not in voice_ids:
            raise SpeechProviderError(
                "The configured default speech voice is not supported by the selected model",
                public_message="The configured default speech voice is not supported by the selected model.",
            )
        return NarrationVoiceOptions(
            defaultVoice=settings.openai_speech_voice,
            voices=[{"id": voice_id, "name": label} for voice_id, label in voices],
        )

    async def generate_for_scene(
        self,
        scene: Scene,
        voice_id: str | None = None,
        *,
        force: bool = False,
    ) -> NarrationAudio:
        selected_voice = voice_id or settings.openai_speech_voice
        try:
            voice_ids = {voice for voice, _ in self.provider.available_voices()}
        except SpeechProviderError as exc:
            return self._failed(scene, selected_voice, exc.public_message)
        if selected_voice not in voice_ids:
            if voice_id is not None:
                raise UnsupportedSpeechVoice(
                    f"Voice {selected_voice!r} is not supported by the configured speech model."
                )
            return self._failed(
                scene,
                selected_voice,
                "The configured default speech voice is not supported by the selected model.",
            )
        if not scene.narration.strip():
            return self._failed(scene, selected_voice, "This scene has no narration text.")

        asset_id = self._asset_id(scene, selected_voice, force=force)
        audio_path = settings.narration_asset_dir / f"{asset_id}.wav"
        metadata_path = settings.narration_asset_dir / f"{asset_id}.json"
        loop_locks = _AUDIO_LOCKS.setdefault(asyncio.get_running_loop(), {})
        lock = loop_locks.setdefault(asset_id, asyncio.Lock())

        async with lock:
            if not force:
                cached = self._read_cached(
                    metadata_path,
                    scene,
                    selected_voice,
                    audio_path,
                )
                if cached:
                    scene.subtitles = self._subtitle_segments(
                        scene.narration,
                        cached.audioDuration,
                    )
                    return cached
            try:
                async with self._semaphore:
                    audio_bytes = await self.provider.synthesize(
                        scene.narration,
                        selected_voice,
                    )
                duration = self._duration_seconds(audio_bytes)
                word_timestamps = self._word_timestamps(scene.narration, duration)
                scene.subtitles = self._subtitle_segments(scene.narration, duration)
                asset = NarrationAudio(
                    sceneId=scene.id,
                    narrationText=scene.narration,
                    voiceId=selected_voice,
                    assetId=asset_id,
                    audioAssetUrl=f"/audio/{asset_id}.wav",
                    audioDuration=duration,
                    wordTimestamps=word_timestamps,
                    alignmentStatus=self._alignment_status(),
                    generationStatus="ready",
                )
                self._store(audio_path, metadata_path, audio_bytes, asset)
            except SpeechProviderError as exc:
                return self._failed(scene, selected_voice, exc.public_message)
            except (OSError, ValueError, wave.Error, EOFError, ZeroDivisionError) as exc:
                logger.warning(
                    "Narration audio could not be stored or parsed; error_type=%s scene_id=%s",
                    type(exc).__name__,
                    scene.id,
                )
                return self._failed(
                    scene,
                    selected_voice,
                    "Narration audio could not be saved or validated. Retry this scene.",
                )
        return asset

    def _alignment_status(self) -> str:
        if settings.alignment_provider != "whisperx":
            return "estimated"
        if importlib.util.find_spec("whisperx") is not None:
            return "whisperx"
        logger.warning(
            "WHISPERX alignment was requested but whisperx is not installed; using estimated alignment"
        )
        return "estimated"

    @staticmethod
    def _word_timestamps(text: str, duration: float) -> list[WordTimestamp]:
        matches = list(re.finditer(r"\S+", text.strip()))
        if not matches:
            return []
        weights = [
            2.8 if re.search(r"[.!?][\"')\]]*$", match.group(0))
            else 1.7 if re.search(r"[,;:][\"')\]]*$", match.group(0))
            else 1.0
            for match in matches
        ]
        total = sum(weights)
        cursor = 0.0
        timestamps: list[WordTimestamp] = []
        for match, weight in zip(matches, weights):
            end = duration * ((cursor + weight) / total)
            timestamps.append(
                WordTimestamp(
                    word=match.group(0),
                    startTime=round(cursor * duration / total, 3),
                    endTime=round(end, 3),
                )
            )
            cursor += weight
        return timestamps

    @staticmethod
    def _subtitle_segments(text: str, duration: float) -> list[SubtitleSegment]:
        sentences = [
            sentence.strip()
            for sentence in re.split(r"(?<=[.!?])\s+", text.strip())
            if sentence.strip()
        ]
        if not sentences:
            return []
        weights = [max(1, len(sentence.split())) for sentence in sentences]
        total = sum(weights)
        cursor = 0.0
        segments: list[SubtitleSegment] = []
        for sentence, weight in zip(sentences, weights):
            start = cursor * duration / total
            end = (cursor + weight) * duration / total
            segments.append(
                SubtitleSegment(
                    text=sentence,
                    startTime=round(start, 3),
                    endTime=round(end, 3),
                )
            )
            cursor += weight
        return segments

    @staticmethod
    def _asset_id(scene: Scene, voice_id: str, *, force: bool) -> str:
        fingerprint = "\0".join(
            (
                scene.id,
                scene.narration,
                voice_id,
                settings.openai_speech_model,
                "wav",
            )
        )
        digest = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:32]
        suffix = f"_{uuid4().hex[:8]}" if force else ""
        return f"narr_{digest}{suffix}"

    @staticmethod
    def _duration_seconds(audio_bytes: bytes) -> float:
        with wave.open(io.BytesIO(audio_bytes), "rb") as audio_file:
            frame_rate = audio_file.getframerate()
            if frame_rate <= 0:
                raise ValueError("Invalid WAV sample rate.")
            return round(audio_file.getnframes() / frame_rate, 3)

    @staticmethod
    def _read_cached(
        metadata_path: Path,
        scene: Scene,
        voice_id: str,
        audio_path: Path,
    ) -> NarrationAudio | None:
        if not metadata_path.is_file() or not audio_path.is_file():
            return None
        try:
            metadata = NarrationAudio.model_validate_json(metadata_path.read_text("utf-8"))
        except (OSError, ValidationError, ValueError) as exc:
            logger.warning(
                "Narration cache metadata is invalid; error_type=%s scene_id=%s",
                type(exc).__name__,
                scene.id,
            )
            return None
        try:
            actual_duration = NarrationAudioGenerator._duration_seconds(audio_path.read_bytes())
        except (OSError, ValueError, wave.Error, EOFError, ZeroDivisionError) as exc:
            logger.warning(
                "Cached narration audio is invalid; error_type=%s scene_id=%s",
                type(exc).__name__,
                scene.id,
            )
            return None
        if (
            metadata.sceneId != scene.id
            or metadata.narrationText != scene.narration
            or metadata.voiceId != voice_id
            or metadata.generationStatus != "ready"
        ):
            return None
        return metadata.model_copy(update={"audioDuration": actual_duration})

    @classmethod
    def _store(
        cls,
        audio_path: Path,
        metadata_path: Path,
        audio_bytes: bytes,
        metadata: NarrationAudio,
    ) -> None:
        settings.narration_asset_dir.mkdir(parents=True, exist_ok=True)
        cls._atomic_write(audio_path, audio_bytes)
        cls._atomic_write(
            metadata_path,
            json.dumps(metadata.model_dump(mode="json"), ensure_ascii=False, indent=2).encode("utf-8"),
        )

    @staticmethod
    def _atomic_write(path: Path, content: bytes) -> None:
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=path.parent,
                prefix=f"{path.stem}-",
                suffix=".tmp",
                delete=False,
            ) as temporary:
                temporary.write(content)
                temporary_path = Path(temporary.name)
            os.replace(temporary_path, path)
        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink()

    @staticmethod
    def _failed(scene: Scene, voice_id: str, message: str) -> NarrationAudio:
        logger.warning("Narration audio generation failed; scene_id=%s", scene.id)
        return NarrationAudio(
            sceneId=scene.id,
            narrationText=scene.narration,
            voiceId=voice_id,
            generationStatus="failed",
            generationError=message,
        )
