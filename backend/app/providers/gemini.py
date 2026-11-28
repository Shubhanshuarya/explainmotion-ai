"""Gemini Interactions API provider for canonical ExplainMotion storyboards."""

import base64
import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.providers.base import StoryboardProvider
from app.providers.openai_llm import (
    OpenAIAuthenticationError,
    OpenAIInvalidStructuredOutputError,
    OpenAIQuotaError,
    OpenAIRateLimitError,
    OpenAIServiceError,
)
from app.schemas.storyboard import (
    ElementRole,
    NarrationAudio,
    NarrationVoiceOptions,
    Scene,
    SceneConnection,
    SceneElement,
    Storyboard,
    VisualType,
)
from app.services.motion_planner import MotionPlanner
from app.services.scene_decomposition import SceneDecompositionService
from app.services.storyboard_generator import _SCENE_INSTRUCTIONS, _STORYBOARD_INSTRUCTIONS
from app.services.visual_composer import compose_scene

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
_INTERACTIONS_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


class GeminiElementDraft(BaseModel):
    id: str
    type: str
    label: str
    role: ElementRole


class GeminiConnectionDraft(BaseModel):
    sourceId: str
    targetId: str
    label: str


class GeminiSceneDraft(BaseModel):
    id: str
    order: int
    title: str
    narration: str
    visualPrompt: str
    visualType: VisualType
    duration: int
    elements: list[GeminiElementDraft]
    connections: list[GeminiConnectionDraft]


class GeminiStoryboardDraft(BaseModel):
    title: str
    description: str
    scenes: list[GeminiSceneDraft]


class GeminiNarrationDraft(BaseModel):
    narration: str


class GeminiInteractions:
    """Small REST adapter keeps Google credentials and SDKs out of the client."""

    def __init__(self, model: str, thinking_level: str):
        self.model = model
        self.thinking_level = thinking_level

    async def generate_structured(
        self,
        *,
        instructions: str,
        input_text: str,
        output_model: type[T],
    ) -> T:
        if not settings.gemini_api_key:
            raise OpenAIAuthenticationError("Set GEMINI_API_KEY to use the Gemini provider.")
        body = {
            "model": self.model,
            "input": f"{instructions}\n\nInput data:\n{input_text}",
            "generation_config": {"thinking_level": self.thinking_level},
            "response_format": {
                "type": "text",
                "mime_type": "application/json",
                "schema": output_model.model_json_schema(),
            },
            "store": False,
        }
        try:
            async with httpx.AsyncClient(timeout=settings.gemini_timeout_seconds) as client:
                response = await client.post(
                    _INTERACTIONS_URL,
                    headers={"x-goog-api-key": settings.gemini_api_key},
                    json=body,
                )
        except httpx.TimeoutException as exc:
            raise OpenAIServiceError("Gemini request timed out.") from exc
        except httpx.HTTPError as exc:
            raise OpenAIServiceError("Gemini could not complete the request.") from exc

        if response.status_code in (401, 403):
            raise OpenAIAuthenticationError("The Gemini API key was rejected.")
        if response.status_code == 429:
            if "quota" in response.text.lower() or "billing" in response.text.lower():
                raise OpenAIQuotaError("Gemini API quota is exhausted. Check the Google AI project billing and limits.")
            raise OpenAIRateLimitError("Gemini is temporarily rate limited.", response.headers.get("retry-after"))
        if response.status_code >= 400:
            detail = response.text[:500]
            logger.warning("Gemini API returned HTTP %s: %s", response.status_code, detail)
            if "quota" in detail.lower() or "billing" in detail.lower():
                raise OpenAIQuotaError("Gemini API quota is exhausted. Check the Google AI project billing and limits.")
            raise OpenAIServiceError(f"Gemini API request failed (HTTP {response.status_code}).")

        try:
            payload = response.json()
            text = payload.get("output_text")
            if not text:
                for step in payload.get("steps", []):
                    if step.get("type") == "model_output":
                        text = "".join(
                            item.get("text", "")
                            for item in step.get("content", [])
                            if item.get("type") == "text"
                        )
            if not text:
                raise ValueError("No JSON model output was returned")
            return output_model.model_validate_json(text)
        except (ValueError, ValidationError, TypeError) as exc:
            raise OpenAIInvalidStructuredOutputError(
                "Gemini returned output that did not match the storyboard schema."
            ) from exc


class GeminiProvider(StoryboardProvider):
    def __init__(self):
        self.storyboard_llm = GeminiInteractions(settings.gemini_model, settings.gemini_thinking_level)
        self.motion_llm = GeminiInteractions(settings.gemini_motion_model, settings.gemini_motion_thinking_level)
        self.motion_planner = MotionPlanner(self.motion_llm)
        self.decomposition = SceneDecompositionService()

    async def generate(self, source_text: str, audience: str, duration: int) -> Storyboard:
        input_data = json.dumps({"sourceText": source_text, "audience": audience, "duration": duration}, ensure_ascii=False)
        draft = await self.storyboard_llm.generate_structured(
            instructions=_STORYBOARD_INSTRUCTIONS,
            input_text=input_data,
            output_model=GeminiStoryboardDraft,
        )
        scenes: list[Scene] = []
        for index, scene_draft in enumerate(draft.scenes, start=1):
            scene = Scene.model_validate({
                **scene_draft.model_dump(exclude={"elements", "connections"}),
                "elements": [SceneElement.model_validate(element.model_dump()) for element in scene_draft.elements],
                "connections": [SceneConnection.model_validate(connection.model_dump()) for connection in scene_draft.connections],
            })
            if scene.order != index:
                raise OpenAIInvalidStructuredOutputError("Gemini returned non-sequential scene order values.")
            scene = self.decomposition.decompose(compose_scene(scene))
            scene.visualAsset = None
            scene.imageGenerationStatus = "disabled"
            scene.imageGenerationError = None
            await self.motion_planner.plan_scene(scene)
            scenes.append(scene)
        storyboard = Storyboard(
            id=f"gemini-{hashlib.sha256(input_data.encode()).hexdigest()[:16]}",
            title=draft.title,
            description=draft.description,
            targetAudience=audience,
            totalDuration=sum(scene.duration for scene in scenes),
            scenes=scenes,
        )
        return storyboard

    async def regenerate(self, source_text: str, scene: Scene, mode: str, instruction: str) -> Scene:
        if mode == "narration_only":
            compact_scene = {
                "title": scene.title,
                "visualType": scene.visualType,
                "elements": [element.label for element in scene.elements],
                "currentNarration": scene.narration,
            }
            narration = await self.storyboard_llm.generate_structured(
                instructions="Rewrite only the scene narration. Keep it source-grounded, concise, and aligned with the listed visual labels.",
                input_text=json.dumps({"sourceText": source_text, "scene": compact_scene, "instruction": instruction}, ensure_ascii=False),
                output_model=GeminiNarrationDraft,
            )
            updated = scene.model_copy(update={"narration": narration.narration}, deep=True)
            updated.narrationAudio = None
            return updated
        compact_scene = {
            "id": scene.id,
            "order": scene.order,
            "title": scene.title,
            "narration": scene.narration,
            "visualPrompt": scene.visualPrompt,
            "visualType": scene.visualType,
            "duration": scene.duration,
            "elements": [
                {"id": item.id, "type": item.type, "label": item.label, "role": item.role, "position": item.position.model_dump() if item.position else None}
                for item in scene.elements
            ],
            "connections": [
                {"sourceId": item.sourceId, "targetId": item.targetId, "label": item.label}
                for item in scene.connections
            ],
        }
        input_data = json.dumps({"sourceText": source_text, "scene": compact_scene, "mode": mode, "instruction": instruction}, ensure_ascii=False)
        updated = await self.storyboard_llm.generate_structured(
            instructions=_SCENE_INSTRUCTIONS,
            input_text=input_data,
            output_model=GeminiSceneDraft,
        )
        if updated.id != scene.id or updated.order != scene.order:
            raise OpenAIInvalidStructuredOutputError("Regenerated scene must preserve its ID and order.")
        updated_scene = Scene.model_validate({
            **updated.model_dump(exclude={"elements", "connections"}),
            "elements": [SceneElement.model_validate(element.model_dump()) for element in updated.elements],
            "connections": [SceneConnection.model_validate(connection.model_dump()) for connection in updated.connections],
        })
        updated_scene.title = scene.title
        if mode == "visual_only":
            updated_scene.narration = scene.narration
            updated_scene.narrationAudio = scene.narrationAudio
        updated_scene.videoAssetUrl = None
        updated_scene.visualAsset = None
        updated_scene.imageGenerationStatus = "disabled"
        updated_scene = self.decomposition.decompose(compose_scene(updated_scene))
        await self.motion_planner.plan_scene(updated_scene)
        return updated_scene

    async def regenerate_visual(self, scene: Scene) -> Scene:
        """Generate and cache a short Omni clip only after an explicit user request."""
        if not settings.gemini_api_key:
            raise OpenAIAuthenticationError("Set GEMINI_API_KEY to generate Gemini scene video.")
        prompt = (
            "Create a clean, source-grounded explainer-video background. Do not render words, "
            "letters, numbers, labels, UI, or subtitles; those are editable overlays. "
            "Use subtle, legible motion and a consistent restrained visual style. "
            f"Scene: {scene.title}. Visual direction: {scene.visualPrompt}. "
            f"Concepts: {', '.join(element.label for element in scene.elements)}."
        )
        cache_id = hashlib.sha256(f"{settings.gemini_video_model}\0{prompt}".encode()).hexdigest()[:32]
        filename = f"omni_{cache_id}.mp4"
        asset_path = settings.visual_asset_dir / filename
        if not asset_path.is_file():
            try:
                async with httpx.AsyncClient(timeout=settings.gemini_timeout_seconds) as client:
                    response = await client.post(
                        _INTERACTIONS_URL,
                        headers={"x-goog-api-key": settings.gemini_api_key},
                        json={
                            "model": settings.gemini_video_model,
                            "input": prompt,
                            "response_format": {
                                "type": "video",
                                "duration": "3s",
                                "resolution": "360p",
                                "aspect_ratio": "16:9",
                            },
                        },
                    )
            except httpx.HTTPError as exc:
                raise OpenAIServiceError("Gemini video generation could not complete.") from exc
            if response.status_code in (401, 403):
                raise OpenAIAuthenticationError("The Gemini API key was rejected.")
            if response.status_code == 429:
                if "quota" in response.text.lower() or "billing" in response.text.lower():
                    raise OpenAIQuotaError("Gemini video quota is exhausted. Check the Google AI project billing and limits.")
                raise OpenAIRateLimitError("Gemini video generation is temporarily rate limited.", response.headers.get("retry-after"))
            if response.status_code >= 400:
                logger.warning("Gemini Omni returned HTTP %s: %s", response.status_code, response.text[:500])
                raise OpenAIServiceError(f"Gemini video generation failed (HTTP {response.status_code}).")
            try:
                result = response.json()
                encoded = result.get("output_video", {}).get("data")
                if not encoded:
                    for step in result.get("steps", []):
                        if step.get("type") != "model_output":
                            continue
                        encoded = next((item.get("data") for item in step.get("content", []) if item.get("type") == "video"), None)
                video_bytes = base64.b64decode(encoded, validate=True)
            except (ValueError, TypeError, AttributeError) as exc:
                raise OpenAIInvalidStructuredOutputError("Gemini Omni returned no valid MP4 video.") from exc
            if not video_bytes.startswith(b"\x00\x00\x00") or b"ftyp" not in video_bytes[:16]:
                raise OpenAIInvalidStructuredOutputError("Gemini Omni output was not a valid MP4.")
            settings.visual_asset_dir.mkdir(parents=True, exist_ok=True)
            temporary_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(dir=settings.visual_asset_dir, suffix=".tmp", delete=False) as temporary:
                    temporary.write(video_bytes)
                    temporary_path = Path(temporary.name)
                os.replace(temporary_path, asset_path)
            except OSError as exc:
                if temporary_path:
                    temporary_path.unlink(missing_ok=True)
                raise OpenAIServiceError("Generated Gemini video could not be saved.") from exc

        updated = scene.model_copy(deep=True)
        updated.videoAssetUrl = f"/assets/{filename}"
        updated.imageGenerationStatus = "ready"
        updated.imageGenerationError = None
        return updated

    async def regenerate_narration(self, scene: Scene, voice_id: str) -> Scene:
        updated = scene.model_copy(deep=True)
        updated.narrationAudio = NarrationAudio(
            sceneId=scene.id,
            narrationText=scene.narration,
            voiceId="browser" if voice_id == "browser" else voice_id,
            generationStatus="disabled",
        )
        return updated

    async def plan_motion(self, scene: Scene) -> Scene:
        await self.motion_planner.plan_scene(scene)
        return scene

    def narration_voice_options(self) -> NarrationVoiceOptions:
        return NarrationVoiceOptions(defaultVoice="browser", voices=[{"id": "browser", "name": "Browser voice"}])
