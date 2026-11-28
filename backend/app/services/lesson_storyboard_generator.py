from app.schemas.storyboard import (
    NarrationAudio,
    NarrationVoiceOptions,
    Outline,
    OutlineScene,
    Scene,
    Storyboard,
)
import asyncio
import logging
import math

from app.providers.openai_speech import OpenAISpeechProvider
from app.services.lesson_generator import LessonGenerator, narration_budget
from app.services.narration_audio_generator import NarrationAudioGenerator

logger = logging.getLogger(__name__)
from app.services.provider_factory_base import StoryboardProviderBase


class LessonStoryboardGenerator(StoryboardProviderBase):
    """Teaching-video storyboards written by GPT (any structured-output LLM).

    Scenes are editable, template-driven lessons rendered locally; no OpenAI services,
    generated images or generated video files are involved. Narration plays through the
    browser's built-in voices.
    """

    def __init__(self, llm):
        self.llm = llm
        self.lessons = LessonGenerator(self.llm)
        client = getattr(llm, "client", None)
        # GPT text-to-speech gives a real voice-over that matches the narration word for word.
        self.narration_audio = NarrationAudioGenerator(OpenAISpeechProvider(client)) if client else None

    async def generate_outline(self, source_text: str, audience: str, duration: int) -> Outline:
        return await self.lessons.generate_outline(source_text, audience, duration)

    async def generate(
        self, source_text: str, audience: str, duration: int, outline: Outline | None = None
    ) -> Storyboard:
        outline = outline or await self.generate_outline(source_text, audience, duration)
        storyboard = await self.lessons.build_storyboard(outline, source_text, audience, duration)
        await self._narrate(storyboard)
        return storyboard

    async def _narrate(self, storyboard) -> None:
        if not self.narration_audio:
            return

        async def one(scene: Scene) -> None:
            try:
                audio = await self.narration_audio.generate_for_scene(scene)
            except Exception as exc:  # narration is best-effort; the browser voice is the fallback
                logger.warning("Narration audio failed; scene_id=%s error=%s", scene.id, type(exc).__name__)
                return
            scene.narrationAudio = audio
            if audio.generationStatus == "ready" and audio.audioDuration > 0:
                scene.duration = max(scene.duration, min(60, math.ceil(audio.audioDuration + 0.3)))  # never shorter than the speech

        await asyncio.gather(*(one(scene) for scene in storyboard.scenes))
        storyboard.totalDuration = max(1, sum(scene.duration for scene in storyboard.scenes))

    async def regenerate(self, source_text: str, scene: Scene, mode: str, instruction: str) -> Scene:
        template = scene.lesson.template if scene.lesson else "steps"
        outline_scene = OutlineScene(id=scene.id, title=scene.title, goal=scene.visualPrompt, template=template)
        outline = Outline(
            title=scene.title,
            description="",
            flowType=scene.visualType if scene.visualType != "summary" else "process-flow",
            scenes=[outline_scene, outline_scene],
        )
        updated = await self.lessons.build_scene(
            outline, outline_scene, scene.order, source_text, "the same audience", instruction,
            budget=narration_budget(scene.duration, 1),
        )
        if mode == "narration_only":
            return scene.model_copy(update={"narration": updated.narration, "duration": updated.duration})
        if mode == "visual_only":
            return updated.model_copy(update={"narration": scene.narration, "duration": scene.duration})
        return updated

    async def regenerate_visual(self, scene: Scene) -> Scene:
        return scene

    async def regenerate_narration(self, scene: Scene, voice_id: str) -> Scene:
        updated = scene.model_copy(deep=True)
        updated.narrationAudio = NarrationAudio(
            sceneId=scene.id, narrationText=scene.narration, voiceId=voice_id, generationStatus="disabled"
        )
        return updated

    async def plan_motion(self, scene: Scene) -> Scene:
        return scene

    def narration_voice_options(self) -> NarrationVoiceOptions:
        return NarrationVoiceOptions(defaultVoice="browser", voices=[])
