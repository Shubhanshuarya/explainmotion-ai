import asyncio
import json
import logging
from types import SimpleNamespace
from typing import cast

from fastapi.testclient import TestClient
import httpx
from openai import APIStatusError, AsyncOpenAI, RateLimitError
from pydantic import BaseModel, ValidationError
import pytest

from app.core.config import Settings, settings
from app.core.storyboard_stages import STORYBOARD_STAGES
from app.main import app
import app.providers.openai_llm as openai_module
from app.providers.openai_llm import (
    OpenAILLM,
    OpenAIAuthenticationError,
    OpenAIServiceError,
    OpenAIQuotaError,
    OpenAIRateLimitError,
    OpenAIResponseError,
)
from app.schemas.storyboard import (
    NarrationAudio,
    Scene,
    Storyboard,
    VisualAsset,
)
from app.services.storyboard_generator import StoryboardGenerator
from app.services.narration_audio_generator import NarrationAudioGenerator
from app.services.visual_asset_generator import VisualAssetGenerator


def _storyboard(title: str = "Source-specific explanation") -> Storyboard:
    return Storyboard(
        id="board-1",
        title=title,
        description="A source-grounded explanation.",
        targetAudience="General audience",
        totalDuration=20,
        scenes=[
            Scene(
                id=f"scene-{index}",
                order=index,
                title=stage,
                narration=f"Scene {index} explains a distinct source-grounded step.",
                visualPrompt=f"Scene {index} uses a source-specific composition.",
            )
            for index, stage in enumerate(
                (
                    "Understand the goal",
                    "Plan the execution",
                    "Build the visual",
                    "Animate the sequence",
                    "Evaluate the result",
                    "Refine the video",
                ),
                start=1,
            )
        ],
    )


class FakeResponses:
    def __init__(
        self,
        parsed_output: BaseModel | None,
        error: Exception | None = None,
    ):
        self.parsed_output = parsed_output
        self.error = error
        self.calls: list[dict[str, object]] = []

    async def parse(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(output_parsed=self.parsed_output)


class FakeClient:
    def __init__(
        self,
        parsed_output: BaseModel | None,
        error: Exception | None = None,
    ):
        self.responses = FakeResponses(parsed_output, error)


def test_openai_structured_output_retries_validation_error():
    validation_error: ValidationError | None = None
    try:
        Scene(
            id="invalid",
            order=1,
            title="Invalid",
            narration="Invalid.",
            visualPrompt="Invalid.",
            elements=[
                {"id": "duplicate", "type": "component", "label": "One"},
                {"id": "duplicate", "type": "component", "label": "Two"},
            ],
        )
    except ValidationError as exc:
        validation_error = exc
    else:
        pytest.fail("Expected scene connection validation to fail")

    expected = _storyboard()

    class RetryResponses:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        async def parse(self, **kwargs: object) -> SimpleNamespace:
            self.calls.append(kwargs)
            if len(self.calls) == 1:
                raise validation_error
            return SimpleNamespace(output_parsed=expected)

    class RetryClient:
        def __init__(self) -> None:
            self.responses = RetryResponses()

    llm = OpenAILLM(client=cast(AsyncOpenAI, RetryClient()))

    actual = asyncio.run(
        llm.generate_structured(
            instructions="Create a valid storyboard.",
            input_text="{}",
            output_model=Storyboard,
        )
    )

    assert actual == expected
    assert len(llm.client.responses.calls) == 2
    assert "sourceId and targetId" in llm.client.responses.calls[1]["instructions"]


class FakeVisualAssets:
    async def generate_for_scene(self, scene: Scene) -> VisualAsset:
        return VisualAsset(assetId=f"asset-{scene.id}", url=f"/assets/asset-{scene.id}.png")


class FakeNarrationAudio:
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
            audioAssetUrl=f"/audio/{scene.id}.wav",
            audioDuration=1.0,
            generationStatus="ready",
        )


def test_settings_read_openai_environment_variables(monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-key")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setenv("OPENAI_TIMEOUT_SECONDS", "25")
    monkeypatch.setenv("OPENAI_MAX_RETRIES", "3")
    monkeypatch.setenv("OPENAI_IMAGE_MODEL", "gpt-image-1.5")
    monkeypatch.setenv("OPENAI_IMAGE_QUALITY", "high")
    monkeypatch.setenv("OPENAI_IMAGE_SIZE", "1536x1024")
    monkeypatch.setenv("VISUAL_ASSET_DIR", "test-assets")

    config = Settings(_env_file=None)

    assert config.ai_provider == "openai"
    assert config.llm_api_key == "unit-test-key"
    assert config.llm_model == "test-model"
    assert config.openai_timeout_seconds == 25
    assert config.openai_max_retries == 3
    assert config.openai_image_model == "gpt-image-1.5"
    assert config.openai_image_quality == "high"
    assert config.openai_image_size == "1536x1024"
    assert str(config.visual_asset_dir) == "test-assets"


def test_openai_llm_uses_responses_api_with_pydantic_schema(caplog):
    expected = _storyboard()
    client = FakeClient(expected)
    llm = OpenAILLM(client=cast(AsyncOpenAI, client))

    with caplog.at_level(logging.INFO):
        actual = asyncio.run(
            llm.generate_structured(
                instructions="Create a source-grounded storyboard.",
                input_text='{"sourceText":"A novel source."}',
                output_model=Storyboard,
            )
        )

    assert actual == expected
    assert client.responses.calls == [
        {
            "model": settings.llm_model,
            "instructions": "Create a source-grounded storyboard.",
            "input": '{"sourceText":"A novel source."}',
            "text_format": Storyboard,
            "store": False,
        }
    ]
    assert "A novel source" not in caplog.text


def test_storyboard_generator_sends_distinct_source_inputs_to_model():
    client = FakeClient(_storyboard())
    generator = StoryboardGenerator(
        llm=OpenAILLM(client=cast(AsyncOpenAI, client)),
        visual_assets=cast(VisualAssetGenerator, FakeVisualAssets()),
        narration_audio=cast(NarrationAudioGenerator, FakeNarrationAudio()),
    )

    asyncio.run(
        generator.generate(
            "A research submarine maps deep ocean vents.",
            "Students",
            45,
        )
    )
    asyncio.run(
        generator.generate(
            "A library lends digital books using timed access tokens.",
            "Librarians",
            60,
        )
    )

    first_input = json.loads(str(client.responses.calls[0]["input"]))
    second_input = json.loads(str(client.responses.calls[1]["input"]))
    assert first_input["sourceText"] != second_input["sourceText"]
    assert first_input["audience"] != second_input["audience"]
    instructions = str(client.responses.calls[0]["instructions"])
    assert "do not default to exactly five" in instructions
    assert "Understand the user's goal" in instructions


def test_storyboard_generator_rejects_output_without_sequential_scene_order():
    invalid_storyboard = _storyboard()
    invalid_storyboard.scenes[2].order = 99
    client = FakeClient(invalid_storyboard)
    generator = StoryboardGenerator(
        llm=OpenAILLM(client=cast(AsyncOpenAI, client)),
        visual_assets=cast(VisualAssetGenerator, FakeVisualAssets()),
        narration_audio=cast(NarrationAudioGenerator, FakeNarrationAudio()),
    )

    with pytest.raises(OpenAIResponseError, match="sequential order"):
        asyncio.run(generator.generate("A source with enough details.", "Readers", 60))


def test_storyboard_generator_preserves_visual_data_for_narration_only():
    original = Scene(
        id="scene-1",
        order=1,
        title="Original title",
        narration="Original narration.",
        visualPrompt="Original visual plan.",
        elements=[{"id": "node-1", "type": "actor", "label": "Researcher"}],
    )
    regenerated = Scene(
        id="scene-1",
        order=1,
        title="Changed title",
        narration="Updated narration.",
        visualPrompt="Changed visual plan.",
        elements=[{"id": "node-2", "type": "actor", "label": "Different"}],
    )
    generator = StoryboardGenerator(
        llm=OpenAILLM(client=cast(AsyncOpenAI, FakeClient(regenerated))),
        narration_audio=cast(NarrationAudioGenerator, FakeNarrationAudio()),
    )

    actual = asyncio.run(
        generator.regenerate(
            "A research source with enough detail.",
            original,
            "narration_only",
            "Clarify the explanation.",
        )
    )

    assert actual.narration == "Updated narration."
    assert actual.model_copy(
        update={"narration": original.narration, "narrationAudio": None}
    ) == original


def test_openai_llm_rejects_missing_structured_output():
    llm = OpenAILLM(client=cast(AsyncOpenAI, FakeClient(None)))

    with pytest.raises(OpenAIResponseError, match="no valid structured output"):
        asyncio.run(
            llm.generate_structured(
                instructions="Generate a storyboard.",
                input_text="{}",
                output_model=Storyboard,
            )
        )


def test_openai_llm_maps_rate_limit_after_sdk_retries():
    response = httpx.Response(
        429,
        request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
        headers={"retry-after": "5"},
    )
    error = RateLimitError("Rate limited", response=response, body=None)
    llm = OpenAILLM(client=cast(AsyncOpenAI, FakeClient(None, error)))

    with pytest.raises(OpenAIRateLimitError, match="rate limited") as caught:
        asyncio.run(
            llm.generate_structured(
                instructions="Generate a storyboard.",
                input_text="{}",
                output_model=Storyboard,
            )
        )
    assert caught.value.retry_after == "5"


def test_openai_llm_distinguishes_exhausted_quota_from_throttling():
    response = httpx.Response(
        429,
        request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
    )
    error = RateLimitError(
        "Quota exhausted",
        response=response,
        body={"error": {"code": "insufficient_quota"}},
    )
    llm = OpenAILLM(client=cast(AsyncOpenAI, FakeClient(None, error)))

    with pytest.raises(OpenAIQuotaError, match="quota is exhausted"):
        asyncio.run(
            llm.generate_structured(
                instructions="Generate a storyboard.",
                input_text="{}",
                output_model=Storyboard,
            )
        )


def test_openai_llm_maps_authentication_status():
    response = httpx.Response(
        401,
        request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
    )
    error = APIStatusError(
        "Invalid API key",
        response=response,
        body={"error": {"code": "invalid_api_key"}},
    )
    llm = OpenAILLM(client=cast(AsyncOpenAI, FakeClient(None, error)))

    with pytest.raises(OpenAIAuthenticationError, match="API key"):
        asyncio.run(
            llm.generate_structured(
                instructions="Generate a storyboard.",
                input_text="{}",
                output_model=Storyboard,
            )
        )


def test_openai_llm_maps_upstream_status_as_service_error():
    response = httpx.Response(
        502,
        request=httpx.Request("POST", "https://api.openai.com/v1/responses"),
    )
    error = APIStatusError(
        "Bad gateway",
        response=response,
        body={"error": {"code": "server_error"}},
    )
    llm = OpenAILLM(client=cast(AsyncOpenAI, FakeClient(None, error)))

    with pytest.raises(OpenAIServiceError, match="temporarily unavailable"):
        asyncio.run(
            llm.generate_structured(
                instructions="Generate a storyboard.",
                input_text="{}",
                output_model=Storyboard,
            )
        )


def test_openai_client_uses_configured_timeout_and_retries(monkeypatch):
    observed: dict[str, object] = {}

    def fake_client(**kwargs: object) -> object:
        observed.update(kwargs)
        return object()

    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    monkeypatch.setattr(settings, "openai_timeout_seconds", 31)
    monkeypatch.setattr(settings, "openai_max_retries", 4)
    monkeypatch.setattr(openai_module, "AsyncOpenAI", fake_client)

    OpenAILLM()

    assert observed["api_key"] == "test-key"
    assert observed["timeout"] == 31
    assert observed["max_retries"] == 4


def test_openai_missing_key_falls_back_to_demo(monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "openai")
    monkeypatch.setattr(settings, "llm_api_key", "")

    response = TestClient(app).post(
        "/api/storyboards/generate",
        json={
            "sourceText": "This source text is long enough to make a storyboard.",
            "audience": "General audience",
            "duration": 30,
        },
    )

    assert response.status_code == 200
    assert response.json()["id"].startswith("demo-")


def test_openai_rate_limit_is_returned_as_http_429(monkeypatch):
    class RateLimitedProvider:
        async def generate(self, *args: object) -> None:
            assert len(args) == 3
            raise OpenAIRateLimitError("provider rate limited", retry_after="7")

    monkeypatch.setattr(
        "app.api.storyboards.get_provider",
        lambda: RateLimitedProvider(),
    )
    response = TestClient(app).post(
        "/api/storyboards/generate",
        json={"sourceText": "This source text is long enough to make a storyboard."},
    )

    assert response.status_code == 429
    assert response.headers["retry-after"] == "7"
    assert response.json()["detail"] == "The OpenAI provider is temporarily rate limited."


def test_openai_quota_error_returns_actionable_http_402(monkeypatch):
    class QuotaProvider:
        async def generate(self, *args: object) -> None:
            assert len(args) == 3
            raise OpenAIQuotaError("quota exhausted")

    monkeypatch.setattr(
        "app.api.storyboards.get_provider",
        lambda: QuotaProvider(),
    )
    response = TestClient(app).post(
        "/api/storyboards/generate",
        json={"sourceText": "This source text is long enough to make a storyboard."},
    )

    assert response.status_code == 402
    assert response.json()["detail"] == (
        "OpenAI API quota is exhausted. Check the project's billing and usage limits."
    )
