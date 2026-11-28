import asyncio
import io
import json
import wave
from types import SimpleNamespace
from typing import cast

from fastapi.testclient import TestClient
from openai import AsyncOpenAI
import pytest

from app.core.config import settings
from app.main import app
from app.providers.openai_llm import OpenAILLM
from app.providers.openai_speech import OpenAISpeechProvider
from app.providers.speech import SpeechProvider, SpeechProviderError, UnsupportedSpeechVoice
from app.schemas.storyboard import NarrationAudio, Scene
from app.services.narration_audio_generator import NarrationAudioGenerator
from app.services.storyboard_generator import StoryboardGenerator
from app.services.visual_asset_generator import VisualAssetGenerator


def _wav_bytes() -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as audio_file:
        audio_file.setnchannels(1)
        audio_file.setsampwidth(2)
        audio_file.setframerate(8_000)
        audio_file.writeframes(b"\0\0" * 8_000)
    return output.getvalue()


def _scene(scene_id: str = "scene-1") -> Scene:
    return Scene(
        id=scene_id,
        order=1,
        title="A clear explanation",
        narration="The scene explains the process.",
        visualPrompt="A source-grounded visual.",
    )


class FakeSpeechProvider(SpeechProvider):
    def __init__(self, error: Exception | None = None):
        self.calls: list[tuple[str, str]] = []
        self.error = error

    def available_voices(self) -> list[tuple[str, str]]:
        return [("marin", "Marin"), ("cedar", "Cedar")]

    async def synthesize(self, text: str, voice_id: str) -> bytes:
        self.calls.append((text, voice_id))
        if self.error:
            raise self.error
        return _wav_bytes()


def test_narration_audio_is_cached_with_metadata_and_force_regeneration(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(settings, "narration_asset_dir", tmp_path)
    monkeypatch.setattr(settings, "openai_speech_model", "gpt-4o-mini-tts")
    provider = FakeSpeechProvider()
    generator = NarrationAudioGenerator(provider)
    scene = _scene()

    first = asyncio.run(generator.generate_for_scene(scene, "marin"))
    metadata_file = tmp_path / f"{first.assetId}.json"
    metadata = json.loads(metadata_file.read_text("utf-8"))
    metadata["audioDuration"] = 99
    metadata_file.write_text(json.dumps(metadata), encoding="utf-8")
    scene.subtitles = []
    cached = asyncio.run(generator.generate_for_scene(scene, "marin"))
    regenerated = asyncio.run(generator.generate_for_scene(scene, "marin", force=True))

    assert first.generationStatus == "ready"
    assert first.audioDuration == 1
    assert first.assetId
    assert first.audioAssetUrl == f"/audio/{first.assetId}.wav"
    assert cached.assetId == first.assetId
    assert cached.audioAssetUrl == first.audioAssetUrl
    assert cached.audioDuration == 1
    assert regenerated.assetId != first.assetId
    assert len(provider.calls) == 2
    assert json.loads(metadata_file.read_text("utf-8"))["narrationText"] == scene.narration
    assert first.wordTimestamps
    assert first.alignmentStatus in ("estimated", "provider", "whisperx")
    assert scene.subtitles
    assert scene.subtitles[-1].endTime == 1


def test_openai_speech_provider_uses_configured_model_voice_and_wav(monkeypatch):
    observed: dict[str, object] = {}

    class FakeResponse:
        async def aread(self) -> bytes:
            return _wav_bytes()

    class FakeSpeech:
        async def create(self, **kwargs: object) -> FakeResponse:
            observed.update(kwargs)
            return FakeResponse()

    fake_client = SimpleNamespace(
        audio=SimpleNamespace(speech=FakeSpeech()),
    )
    monkeypatch.setattr(settings, "openai_speech_model", "gpt-4o-mini-tts")

    audio = asyncio.run(
        OpenAISpeechProvider(cast(AsyncOpenAI, fake_client)).synthesize(
            "The scene explains the process.",
            "marin",
        )
    )

    assert len(audio) > 0
    assert observed == {
        "model": "gpt-4o-mini-tts",
        "voice": "marin",
        "input": "The scene explains the process.",
        "response_format": "wav",
    }


def test_failed_speech_provider_returns_explicit_failed_audio_status(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "narration_asset_dir", tmp_path)
    provider = FakeSpeechProvider(
        SpeechProviderError(
            "provider details are private",
            public_message="Narration generation failed.",
        )
    )

    result = asyncio.run(
        NarrationAudioGenerator(provider).generate_for_scene(_scene())
    )

    assert result.generationStatus == "failed"
    assert result.audioAssetUrl is None
    assert result.generationError == "Narration generation failed."
    assert not list(tmp_path.iterdir())


def test_unsupported_requested_voice_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "narration_asset_dir", tmp_path)
    generator = NarrationAudioGenerator(FakeSpeechProvider())

    with pytest.raises(UnsupportedSpeechVoice):
        asyncio.run(generator.generate_for_scene(_scene(), "not-a-supported-voice"))


def test_scene_narration_regeneration_targets_only_selected_scene():
    class FakeNarrationGenerator:
        def __init__(self):
            self.calls: list[tuple[str, str | None, bool]] = []

        async def generate_for_scene(
            self,
            scene: Scene,
            voice_id: str | None = None,
            *,
            force: bool = False,
        ) -> NarrationAudio:
            self.calls.append((scene.id, voice_id, force))
            return NarrationAudio(
                sceneId=scene.id,
                narrationText=scene.narration,
                voiceId=voice_id or "marin",
                assetId="narration-asset",
                audioAssetUrl="/audio/narration-asset.wav",
                audioDuration=1,
                generationStatus="ready",
            )

    fake_audio = FakeNarrationGenerator()
    generator = StoryboardGenerator(
        llm=OpenAILLM(client=cast(AsyncOpenAI, SimpleNamespace())),
        visual_assets=cast(VisualAssetGenerator, object()),
        narration_audio=cast(NarrationAudioGenerator, fake_audio),
    )

    regenerated = asyncio.run(generator.regenerate_narration(_scene("scene-2"), "cedar"))

    assert regenerated.id == "scene-2"
    assert regenerated.narrationAudio is not None
    assert regenerated.narrationAudio.voiceId == "cedar"
    assert fake_audio.calls == [("scene-2", "cedar", True)]


def test_failed_narration_regeneration_clears_stale_subtitle_cues():
    class FailedNarrationGenerator:
        async def generate_for_scene(
            self,
            scene: Scene,
            voice_id: str | None = None,
            *,
            force: bool = False,
        ) -> NarrationAudio:
            return NarrationAudio(
                sceneId=scene.id,
                narrationText=scene.narration,
                voiceId=voice_id or "marin",
                generationStatus="failed",
                generationError="Narration generation failed.",
            )

    scene = _scene()
    scene.subtitles = [
        {"text": "Old narration cue", "startTime": 0, "endTime": 1}
    ]
    generator = StoryboardGenerator(
        llm=OpenAILLM(client=cast(AsyncOpenAI, SimpleNamespace())),
        visual_assets=cast(VisualAssetGenerator, object()),
        narration_audio=cast(NarrationAudioGenerator, FailedNarrationGenerator()),
    )

    regenerated = asyncio.run(generator.regenerate_narration(scene, "cedar"))

    assert regenerated.narrationAudio is not None
    assert regenerated.narrationAudio.generationStatus == "failed"
    assert regenerated.subtitles == []


def test_narration_regeneration_route_returns_422_for_unsupported_voice(monkeypatch):
    class FakeProvider:
        async def regenerate_narration(self, scene: Scene, voice_id: str) -> Scene:
            assert scene.id == "scene-1"
            raise UnsupportedSpeechVoice(voice_id)

    monkeypatch.setattr("app.api.storyboards.get_provider", lambda: FakeProvider())
    response = TestClient(app).post(
        "/api/scenes/narration/regenerate",
        json={
            "scene": _scene().model_dump(mode="json"),
            "voiceId": "invalid",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "The selected voice is not supported by the configured speech model."
    )
