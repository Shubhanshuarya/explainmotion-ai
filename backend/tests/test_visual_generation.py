import asyncio
import base64
from types import SimpleNamespace
from typing import cast

from openai import AsyncOpenAI
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.storyboard_stages import STORYBOARD_STAGES
from app.main import app
from app.providers.demo_provider import DemoProvider
from app.schemas.storyboard import NarrationAudio, Scene, SceneElement, Storyboard
from app.providers.openai_llm import OpenAILLM
from app.services.narration_audio_generator import NarrationAudioGenerator
from app.services.storyboard_generator import StoryboardGenerator
from app.services.visual_asset_generator import (
    VisualAssetError,
    VisualAssetGenerator,
)
from app.services.visual_composer import (
    SUPPORTED_VISUAL_TYPES,
    compose_scene,
    select_visual_composition,
)


@pytest.mark.parametrize(
    ("visual_type", "composition"),
    [
        ("process-flow", "process-flow"),
        ("architecture", "architecture"),
        ("data-flow", "data-flow"),
        ("timeline", "timeline"),
        ("comparison", "comparison"),
        ("sequence-diagram", "sequence-diagram"),
        ("user-flow", "process-flow"),
        ("summary", "timeline"),
    ],
)
def test_visual_type_selects_and_composes_its_layout(visual_type, composition):
    scene = Scene(
        id=f"scene-{visual_type}",
        order=1,
        title="A source-specific scene",
        narration="The scene explains its elements.",
        visualPrompt="Illustrate this source-specific idea.",
        visualType=visual_type,
        elements=[
            SceneElement(id=f"node-{index}", type="component", label=f"Step {index}")
            for index in range(3)
        ],
    )

    composed = compose_scene(scene)

    assert select_visual_composition(visual_type) == composition
    assert all(element.position is not None for element in composed.elements)
    assert len(composed.connections) == 2
    assert all(connection.pathData for connection in composed.connections)


def test_every_declared_visual_type_has_composition_selection():
    assert len(SUPPORTED_VISUAL_TYPES) == 8
    assert all(select_visual_composition(visual_type) for visual_type in SUPPORTED_VISUAL_TYPES)


class FakeImages:
    def __init__(self, response: SimpleNamespace):
        self.response = response
        self.calls: list[dict[str, object]] = []

    async def generate(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        await asyncio.sleep(0)
        return self.response


class FakeImageClient:
    def __init__(self, response: SimpleNamespace):
        self.images = FakeImages(response)


def _scene(title: str = "A research submarine"):
    return Scene(
        id="scene-1",
        order=1,
        title=title,
        narration="The submarine maps the ocean floor.",
        visualPrompt="A submarine exploring a deep ocean vent.",
        visualType="architecture",
        elements=[
            SceneElement(id="sub", type="object", label="Research submarine"),
            SceneElement(id="vent", type="environment", label="Ocean vent"),
        ],
    )


def test_visual_asset_generator_caches_stable_scene_assets(tmp_path, monkeypatch):
    image_bytes = b"fake-png-content"
    response = SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(image_bytes).decode("ascii"))]
    )
    client = FakeImageClient(response)
    monkeypatch.setattr(settings, "visual_asset_dir", tmp_path)
    monkeypatch.setattr(settings, "openai_image_model", "gpt-image-1")
    monkeypatch.setattr(settings, "openai_image_quality", "low")
    monkeypatch.setattr(settings, "openai_image_size", "1024x1024")
    generator = VisualAssetGenerator(client=cast(AsyncOpenAI, client))

    first = asyncio.run(generator.generate_for_scene(_scene()))
    second = asyncio.run(generator.generate_for_scene(_scene()))

    assert first == second
    assert first.url == f"/assets/{first.assetId}.png"
    assert (tmp_path / f"{first.assetId}.png").read_bytes() == image_bytes
    assert len(client.images.calls) == 1
    assert client.images.calls[0]["model"] == "gpt-image-1"
    assert client.images.calls[0]["quality"] == "low"
    assert client.images.calls[0]["size"] == "1024x1024"


def test_visual_asset_cache_key_changes_with_scene_prompt(tmp_path, monkeypatch):
    response = SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(b"image").decode("ascii"))]
    )
    client = FakeImageClient(response)
    monkeypatch.setattr(settings, "visual_asset_dir", tmp_path)
    generator = VisualAssetGenerator(client=cast(AsyncOpenAI, client))

    first = asyncio.run(generator.generate_for_scene(_scene("A research submarine")))
    second = asyncio.run(generator.generate_for_scene(_scene("A library lends digital books")))

    assert first.assetId != second.assetId
    assert len(client.images.calls) == 2


def test_concurrent_generators_do_not_duplicate_the_same_image(tmp_path, monkeypatch):
    response = SimpleNamespace(
        data=[SimpleNamespace(b64_json=base64.b64encode(b"image").decode("ascii"))]
    )
    first_client = FakeImageClient(response)
    second_client = FakeImageClient(response)
    monkeypatch.setattr(settings, "visual_asset_dir", tmp_path)
    first_generator = VisualAssetGenerator(client=cast(AsyncOpenAI, first_client))
    second_generator = VisualAssetGenerator(client=cast(AsyncOpenAI, second_client))

    async def generate_both():
        return await asyncio.gather(
            first_generator.generate_for_scene(_scene()),
            second_generator.generate_for_scene(_scene()),
        )

    first, second = asyncio.run(generate_both())

    assert first.assetId == second.assetId
    assert len(first_client.images.calls) + len(second_client.images.calls) == 1


def test_visual_asset_generator_rejects_empty_image_response(tmp_path, monkeypatch):
    client = FakeImageClient(SimpleNamespace(data=[]))
    monkeypatch.setattr(settings, "visual_asset_dir", tmp_path)
    generator = VisualAssetGenerator(client=cast(AsyncOpenAI, client))

    with pytest.raises(VisualAssetError, match="no image data"):
        asyncio.run(generator.generate_for_scene(_scene()))


def test_storyboard_generation_returns_explicit_image_failure_status():
    class FakeLLM:
        async def generate_structured(self, **kwargs: object) -> object:
            assert kwargs["output_model"] is Storyboard
            return Storyboard(
                id="board-1",
                title="Storyboard",
                description="Description",
                targetAudience="Audience",
                totalDuration=20,
                scenes=[
                    _scene().model_copy(
                        update={"id": f"scene-{index}", "order": index, "title": stage}
                    )
                    for index, stage in enumerate(STORYBOARD_STAGES, start=1)
                ],
            )

    class FailingAssets:
        async def generate_for_scene(self, scene: Scene):
            assert scene.id.startswith("scene-")
            raise VisualAssetError("upstream detail should not reach the response")

    class FakeNarrationAudio:
        async def generate_for_scene(
            self, scene: Scene, *args: object, **kwargs: object
        ) -> NarrationAudio:
            return NarrationAudio(
                sceneId=scene.id,
                narrationText=scene.narration,
                voiceId="marin",
                generationStatus="failed",
                generationError="test failure",
            )

    generator = StoryboardGenerator(
        llm=cast(OpenAILLM, FakeLLM()),
        visual_assets=cast(VisualAssetGenerator, FailingAssets()),
        narration_audio=cast(NarrationAudioGenerator, FakeNarrationAudio()),
    )

    storyboard = asyncio.run(generator.generate("Source text", "Audience", 20))

    assert storyboard.scenes[0].visualAsset is None
    assert storyboard.scenes[0].imageGenerationStatus == "failed"
    assert storyboard.scenes[0].imageGenerationError == (
        "Illustration generation failed. Retry this scene."
    )


def test_demo_provider_keeps_visual_image_generation_disabled():
    scene = _scene()

    result = asyncio.run(DemoProvider().regenerate_visual(scene))

    assert result.visualAsset is None
    assert result.imageGenerationStatus == "disabled"


def test_demo_visual_regeneration_endpoint_returns_disabled_status(monkeypatch):
    monkeypatch.setattr(settings, "ai_provider", "demo")

    response = TestClient(app).post(
        "/api/scenes/visual/regenerate",
        json={
            "scene": _scene().model_dump(mode="json"),
        },
    )

    assert response.status_code == 200
    assert response.json()["visualAsset"] is None
    assert response.json()["imageGenerationStatus"] == "disabled"
