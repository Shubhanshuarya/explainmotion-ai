import asyncio
import json
import logging

from app.providers.base import StoryboardProvider
from app.providers.openai_llm import OpenAILLM, OpenAIResponseError
from app.providers.openai_speech import OpenAISpeechProvider
from app.core.config import settings
from app.core.storyboard_stages import STORYBOARD_STAGES
from app.schemas.storyboard import NarrationAudio, NarrationVoiceOptions, Scene, Storyboard
from app.services.narration_audio_generator import NarrationAudioGenerator
from app.services.visual_asset_generator import VisualAssetError, VisualAssetGenerator
from app.services.visual_composer import compose_scene

logger = logging.getLogger(__name__)

_STORYBOARD_INSTRUCTIONS = """You are an expert explainer-video director. Create a source-grounded storyboard that teaches the supplied subject to the specified audience.

Create exactly five scenes, one for each stage below, in this exact order. Use the exact stage text as each scene title:
1. Understanding the user's goal
2. Planning the execution steps
3. Selecting and calling tools
4. Evaluating the results
5. Delivering the final response

Keep the stage titles fixed, but ground each scene's explanation, visual plan, labels, and connections in the particular source text. Identify its actual entities, steps, decisions, inputs, outputs, and relationships. Do not reuse a generic payment, cloud, AI, or process template unless that subject and those details are present in the source. Different source subjects must still result in meaningfully different visual types, element labels, narration, and connections. When a stage's title implies a detail not specified by the source, do not invent it; explain the relevant source-grounded concept without asserting unsupported tools or actions.

Each scene must add a distinct idea. Choose a visualType that best fits that scene: process-flow, architecture, data-flow, timeline, comparison, or sequence-diagram. Use 2 to 6 scene elements and source-grounded connections. Set scene order to 1 through 5 to match the stage sequence. Every connection endpoint must reference an element in the same scene. Place elements inside the 0-100 frame without overlap. Add concise annotations or highlights only where they clarify an important relationship. Narration should explain the visible elements in their displayed order.

Use concise natural spoken narration. Vary scene-specific visual compositions and use supported animations. Use loop=true only for pulse or flow. Do not invent details missing from the source. Set totalDuration to the requested duration, distributing it across the five scenes. Set visualAsset to null, imageGenerationStatus to pending, and imageGenerationError to null; the backend creates the image asset."""

_SCENE_INSTRUCTIONS = """Regenerate exactly one storyboard scene using only the supplied source text. Return a scene with the same id, order, and title; the title identifies its assigned stage in the five-stage plan. Make its structure and visual plan specific to the source rather than applying a generic template. Use a fitting visualType from process-flow, architecture, data-flow, timeline, comparison, or sequence-diagram. Every connection endpoint must reference an existing scene element; keep positions between 0 and 100 and narration aligned with visible labels. Add concise annotations or highlights only when they clarify the scene.

For narration_only, change only narration. For visual_only, preserve narration and semantic element labels. Use only supported animations; loop=true is only for pulse or flow. Do not add unsupported facts. Set visualAsset to null, imageGenerationStatus to pending, and imageGenerationError to null; the backend creates the image asset."""


class StoryboardGenerator(StoryboardProvider):
    def __init__(
        self,
        llm: OpenAILLM | None = None,
        visual_assets: VisualAssetGenerator | None = None,
        narration_audio: NarrationAudioGenerator | None = None,
    ):
        self.llm = llm or OpenAILLM()
        self.visual_assets = visual_assets or VisualAssetGenerator(self.llm.client)
        self.narration_audio = narration_audio or NarrationAudioGenerator(
            OpenAISpeechProvider(self.llm.client)
        )
        self._image_semaphore = asyncio.Semaphore(2)

    async def generate(
        self, source_text: str, audience: str, duration: int
    ) -> Storyboard:
        prompt = json.dumps(
            {
                "sourceText": source_text,
                "audience": audience,
                "duration": duration,
            },
            ensure_ascii=False,
        )
        storyboard = await self.llm.generate_structured(
            instructions=_STORYBOARD_INSTRUCTIONS,
            input_text=prompt,
            output_model=Storyboard,
        )
        self._validate_storyboard_stages(storyboard)
        storyboard.scenes = [compose_scene(scene) for scene in storyboard.scenes]
        await asyncio.gather(
            asyncio.gather(
                *(self._generate_scene_asset(scene) for scene in storyboard.scenes)
            ),
            asyncio.gather(
                *(self._generate_scene_narration(scene) for scene in storyboard.scenes)
            ),
        )
        return storyboard

    @staticmethod
    def _validate_storyboard_stages(storyboard: Storyboard) -> None:
        actual_titles = tuple(scene.title for scene in storyboard.scenes)
        actual_orders = tuple(scene.order for scene in storyboard.scenes)
        expected_orders = tuple(range(1, len(STORYBOARD_STAGES) + 1))
        if actual_titles != STORYBOARD_STAGES or actual_orders != expected_orders:
            raise OpenAIResponseError(
                "The generated storyboard must contain the five required stages in order."
            )

    async def regenerate(
        self, source_text: str, scene: Scene, mode: str, instruction: str
    ) -> Scene:
        prompt = json.dumps(
            {
                "sourceText": source_text,
                "scene": scene.model_dump(mode="json"),
                "mode": mode,
                "instruction": instruction,
            },
            ensure_ascii=False,
        )
        updated = await self.llm.generate_structured(
            instructions=_SCENE_INSTRUCTIONS,
            input_text=prompt,
            output_model=Scene,
        )
        if updated.id != scene.id or updated.order != scene.order:
            raise OpenAIResponseError(
                "The regenerated scene must preserve its id and order."
            )
        updated.title = scene.title
        if mode == "visual_only":
            updated.narration = scene.narration
            updated.narrationAudio = scene.narrationAudio
            updated = compose_scene(updated)
            await self._generate_scene_asset(updated)
            return updated
        elif mode == "narration_only":
            updated = scene.model_copy(
                update={
                    "narration": updated.narration,
                    "narrationAudio": None,
                },
                deep=True,
            )
            updated.narrationAudio = await self._generate_scene_narration(
                updated,
                force=True,
            )
            return updated
        updated = compose_scene(updated)
        await asyncio.gather(
            self._generate_scene_asset(updated),
            self._generate_scene_narration(updated, force=True),
        )
        return updated

    async def regenerate_visual(self, scene: Scene) -> Scene:
        updated = compose_scene(scene)
        await self._generate_scene_asset(updated)
        return updated

    def narration_voice_options(self) -> NarrationVoiceOptions:
        return self.narration_audio.voice_options()

    async def regenerate_narration(self, scene: Scene, voice_id: str) -> Scene:
        updated = scene.model_copy(deep=True)
        updated.narrationAudio = await self._generate_scene_narration(
            updated,
            voice_id=voice_id,
            force=True,
        )
        return updated

    async def _generate_scene_narration(
        self,
        scene: Scene,
        *,
        voice_id: str | None = None,
        force: bool = False,
    ) -> NarrationAudio:
        scene.narrationAudio = NarrationAudio(
            sceneId=scene.id,
            narrationText=scene.narration,
            voiceId=voice_id or settings.openai_speech_voice,
            generationStatus="pending",
        )
        audio = await self.narration_audio.generate_for_scene(
            scene,
            voice_id,
            force=force,
        )
        scene.narrationAudio = audio
        if audio.generationStatus == "failed":
            logger.warning(
                "Narration generation failed; scene_id=%s",
                scene.id,
            )
        return audio

    async def _generate_scene_asset(self, scene: Scene) -> None:
        scene.imageGenerationStatus = "pending"
        scene.imageGenerationError = None
        scene.visualAsset = None
        try:
            async with self._image_semaphore:
                scene.visualAsset = await self.visual_assets.generate_for_scene(scene)
        except VisualAssetError as exc:
            scene.imageGenerationStatus = "failed"
            scene.imageGenerationError = exc.public_message
            logger.warning(
                "Scene illustration generation failed; scene_id=%s",
                scene.id,
            )
        else:
            scene.imageGenerationStatus = "ready"
