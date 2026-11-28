import asyncio
import json
import logging

from app.providers.base import StoryboardProvider
from app.providers.openai_llm import OpenAILLM, OpenAIResponseError
from app.providers.openai_speech import OpenAISpeechProvider
from app.core.config import settings
from app.schemas.storyboard import NarrationAudio, NarrationVoiceOptions, Scene, Storyboard
from app.services.narration_audio_generator import NarrationAudioGenerator
from app.services.visual_asset_generator import VisualAssetError, VisualAssetGenerator
from app.services.visual_composer import compose_scene
from app.services.scene_decomposition import SceneDecompositionService
from app.services.motion_planner import MotionPlanner

logger = logging.getLogger(__name__)

_STORYBOARD_INSTRUCTIONS = """You are an expert explainer-video and animation director. Create a source-grounded storyboard that teaches the supplied subject to the specified audience.

Use this creation guideline as the thinking process, not as a requirement for five scenes:
1. Understand the user's goal
2. Plan the execution steps
3. Select and call the relevant tools
4. Evaluate the results
5. Deliver the final response

Determine a natural scene count from the source complexity and requested duration. Create enough scenes to explain the subject clearly, preferably at least three, and do not default to exactly five. Give every scene a descriptive source-specific title and let the five guideline items inform its underlying explanation and production choices. A scene may cover one or more guideline items when that is the clearest structure.

Identify actual entities, steps, decisions, inputs, outputs, relationships, and outcomes from the source. Do not reuse a generic template unless the source supports it. Different subjects must produce meaningfully different scene titles, visual types, element labels, narration, and connections.

Each scene must add a distinct idea. Choose a visualType that best fits that scene: process-flow, architecture, data-flow, timeline, comparison, sequence-diagram, user-flow, or summary. Use 2 to 6 scene elements and source-grounded connections. Set scene order to sequential values starting at 1. Every connection endpoint must reference an element in the same scene by exact matching id. Never invent a connection endpoint ID that is absent from that scene's elements. Place elements inside the 0-100 frame without overlap. Add concise annotations or highlights only where they clarify an important relationship. Narration should explain the visible elements in their displayed order.

Build the video with purposeful motion: stagger element entrances, animate connections to reveal sequence or flow, highlight the key idea, and use an entrance transition for each scene. Scene transitions apply to the entire canvas and MUST use only fade-in or slide-in; never use fade-out, slide-out, or zoom-out for a scene transition. Use concise natural spoken narration. Use only these legacy scene animation values: fade-in, slide-in, or highlight. Motion instruction types must be fade-in, fade-out, slide-in, slide-out, scale-in, zoom-in, zoom-out, character-move, arrow-move, path-draw, highlight, emphasis, pulse, bounce, float, reveal, rotate, follow-path, or flow. loop=true is only for pulse or flow. Do not invent details missing from the source. Set totalDuration to the requested duration and distribute it naturally across the scene count. Set visualAsset and motionPlan to null, imageGenerationStatus to pending, and imageGenerationError to null; the backend creates the image asset and plans deterministic motion in a later stage.

When visual separation is supported, populate foregroundLayers with source-grounded objects. Give each layer a stable id, zIndex, optional position, and only purposeful animations. Camera and animation startTime/endTime and subtitle timestamps are scene-local offsets in seconds. Leave audioStart/audioEnd unset; generated narration starts at its scene boundary and the master timeline derives global frame offsets from scene boundaries."""

_SCENE_INSTRUCTIONS = """Regenerate exactly one storyboard scene using only the supplied source text. Preserve the same id, order, and title unless the user's instruction explicitly asks to improve the title. Make its structure and visual plan specific to the source rather than applying a generic template. Use a fitting visualType from process-flow, architecture, data-flow, timeline, comparison, sequence-diagram, user-flow, or summary. Every connection endpoint must reference an existing scene element; keep positions between 0 and 100 and narration aligned with visible labels. Add purposeful motion and concise annotations or highlights only when they clarify the scene. Update camera timing, foregroundLayers, and subtitles only when they remain meaningfully aligned with the narration; subtitle timestamps are scene-local offsets in seconds and audioStart/audioEnd must remain unset. Set motionPlan to null; the separate animation-planning stage creates it.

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
        self._decomposition = SceneDecompositionService()
        self.motion_planner = MotionPlanner(self.llm)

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
        self._validate_storyboard(storyboard)
        storyboard.scenes = [
            self._decomposition.decompose(compose_scene(scene))
            for scene in storyboard.scenes
        ]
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
    def _validate_storyboard(storyboard: Storyboard) -> None:
        actual_orders = tuple(scene.order for scene in storyboard.scenes)
        expected_orders = tuple(range(1, len(storyboard.scenes) + 1))
        if actual_orders != expected_orders:
            raise OpenAIResponseError(
                "The generated storyboard scenes must use sequential order values starting at 1."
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

    async def plan_motion(self, scene: Scene) -> Scene:
        await self.motion_planner.plan_scene(scene)
        return scene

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
        scene.subtitles = []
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
