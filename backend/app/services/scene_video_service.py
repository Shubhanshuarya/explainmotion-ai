"""Scene-wise AI video: one clip per scene (picture and speech together), only on an explicit user click."""
import asyncio
import hashlib
import json
import logging
import math
import re
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict

from app.core.config import settings
from app.providers.openai_json_llm import OpenAIJsonLLM
from app.schemas.storyboard import Scene, Storyboard
from app.services import result_store

logger = logging.getLogger(__name__)

_SPEECH_WORDS_PER_SECOND = 2.3
QUALITY_RESOLUTION = {"draft": "360p"}

_PROMPT_INSTRUCTIONS = """You are a world-class video director and prompt engineer for a text-to-video model that generates picture AND synchronized speech in ONE clip. Write the complete, extremely detailed production prompt for ONE scene of a teaching video in which a single recurring presenter character explains the topic to the camera.

The prompt must leave nothing to chance: describe every important thing the viewer will see and hear, with concrete, specific, visual detail (colours, shapes, materials, sizes, positions, motion). Write 350 to 500 words of flowing description in the order below, using plain labelled paragraphs. Never use vague words like "nice", "cool" or "various".

1. FORMAT: begin with "In a single continuous shot, no scene cuts," then give the exact clip length in seconds (`clipSeconds`) and 16:9. Natural, gentle camera moves only (slow push-in, small pan); the model otherwise defaults to cutting between several shots.
2. PRESENTER (identical in every scene): repeat the supplied `presenter` description faithfully and in full detail - face, hair, skin tone, clothing and exact colours, accessories, build, age - so the same character appears in every scene. Describe their expression, eye contact with the camera, posture and the specific hand gestures they use at which moments. The presenter speaks directly to the viewer with natural, accurate lip-sync.
3. SETTING AND LIGHTING: repeat the supplied `setting` (and follow `productionBible` / `continuityRules` when given, they override anything vaguer) in detail: location, background, colour palette, props, light direction, light colour, depth of field, mood. It must match every other scene.
4. TEACHING VISUALS: what the presenter shows to teach this scene's idea: the exact objects, props, diagram, screen or demonstration - their shape, colour, size, where in the frame they sit, how they move, and what each part represents. Use a concrete demonstration or example from the scene content (`lesson`), not abstract decoration. If any text appears (a label on a board), use at most 3 short words, large and clear; otherwise no text, captions, logos or watermarks.
5. BEAT-BY-BEAT TIMELINE: split the clip into timed beats written exactly in this form: "[0-3s] ...", "[3-6s] ..." covering `clipSeconds`. For each beat state what the presenter does and says (which part of the script), where the camera is (shot size, angle, movement) and what changes in the visuals. The visuals must illustrate each spoken phrase at the moment it is spoken, in the same order.
6. LEVEL: shape gestures, energy, pacing and visual complexity to the `teachingLevel` and audience given (a young child: bigger gestures, brighter and simpler visuals, slower, playful pacing; an expert: restrained, precise, information-rich visuals and brisker pacing).
7. AUDIO: the presenter's voice (use the voice in `presenter`: pitch, pace, accent, warmth), clear and close-miked; the spoken script is appended separately and must NOT be changed; the speech should finish naturally about half a second before the clip ends. No background music; at most very quiet, natural room ambience.
8. STYLE AND NEGATIVES: the consistent visual style of the whole video (from `presenter` and `setting`), high detail, sharp focus, stable framing. End with explicit negatives in plain words: no scene cuts, no background music, no subtitles or captions, no extra characters, no morphing or flicker, no changes to the presenter's face or clothing.

Do not write the spoken script yourself and do not quote it. Return the prompt text in the `prompt` field."""


class VideoPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str


def scene_cache_key(storyboard: Storyboard, scene: Scene) -> str:
    raw = "\0".join(
        [settings.llm_model, settings.gemini_video_model, storyboard.title, scene.title,
         scene.narration, scene.visualPrompt, str(scene.duration)]
    )
    return "scene_" + hashlib.sha256(raw.encode()).hexdigest()[:24]


MAX_CLIP_WORDS = 32  # about 14 s of speech: what one 15 s Gemini clip can say


def video_script(scene: Scene) -> str:
    """What the presenter says in the scene's AI video clip: it must fit ONE clip of at most 15 seconds.

    Uses the short script written for the video; older lessons fall back to the narration cut at a sentence end.
    """
    if scene.videoScript and scene.videoScript.strip():
        return scene.videoScript.strip()
    text = scene.narration.strip()
    if len(text.split()) <= MAX_CLIP_WORDS:
        return text
    kept: list[str] = []
    for sentence in re.findall(r"[^.!?]+[.!?]+[\"')]*|[^.!?]+$", text):
        if len(" ".join(kept + [sentence.strip()]).split()) > MAX_CLIP_WORDS:
            break
        kept.append(sentence.strip())
    return " ".join(kept) if kept else " ".join(text.split()[:MAX_CLIP_WORDS])


def clip_seconds_for(scene: Scene) -> int:
    """One generation makes picture and speech together, so size the clip to fit the spoken script."""
    words = len(re.findall(r"\S+", video_script(scene)))
    return max(3, min(15, math.ceil(words / _SPEECH_WORDS_PER_SECOND) + 1))  # +1s so the sentence ends before the clip does


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


class SceneVideoService:
    """GPT writes a detailed production prompt; the configured Gemini video model renders picture and speech together."""

    def __init__(self, llm: OpenAIJsonLLM | None = None, generator=None):
        self.llm = llm or OpenAIJsonLLM()
        if generator is None:
            from app.services.gemini_video_generator import GeminiVideoGenerator

            generator = GeminiVideoGenerator()
        self.generator = generator

    @staticmethod
    def path_for(storyboard: Storyboard, scene: Scene) -> Path:
        if storyboard.resultId:
            return result_store.video_path(storyboard.resultId, scene.id)
        settings.video_asset_dir.mkdir(parents=True, exist_ok=True)
        return settings.video_asset_dir / f"{scene_cache_key(storyboard, scene)}.mp4"

    @staticmethod
    def url_for(path: Path) -> str:
        if path.parent.name == "videos" and path.parent.parent.parent == settings.results_dir:
            return f"/results/{path.parent.parent.name}/videos/{path.name}"
        return f"/videos/{path.name}"

    async def write_prompt(
        self, storyboard: Storyboard, scene: Scene, seconds: int, bible: str = "", continuity: str = ""
    ) -> str:
        scenes = storyboard.scenes
        index = next((i for i, s in enumerate(scenes) if s.id == scene.id), 0)
        context = {
            "videoTitle": storyboard.title,
            "audience": storyboard.targetAudience,
            "teachingLevel": storyboard.teachingLevel,
            "presenter": storyboard.presenter,
            "setting": storyboard.setting,
            "productionBible": bible or None,
            "continuityRules": continuity or None,
            "clipSeconds": seconds,
            "sceneNumber": index + 1,
            "sceneCount": len(scenes),
            "previousScene": scenes[index - 1].title if index > 0 else None,
            "nextScene": scenes[index + 1].title if index + 1 < len(scenes) else None,
            "sceneTitle": scene.title,
            "sceneGoal": scene.visualPrompt,
            "scriptSpokenInThisScene": video_script(scene),
            "lesson": scene.lesson.model_dump(mode="json") if scene.lesson else None,
        }
        result = await self.llm.generate_structured(
            instructions=_PROMPT_INSTRUCTIONS, input_text=_json(context), output_model=VideoPrompt
        )
        return result.prompt.strip()

    @staticmethod
    def with_script(prompt: str, scene: Scene, seconds: int, has_reference: bool = False) -> str:
        """Append the exact script so the presenter speaks these words, and only these words."""
        reference = (
            "REFERENCE IMAGE: the attached image shows the presenter. Keep the presenter's face, hair, body, clothing and "
            "colours exactly as in that image in every frame.\n\n"
            if has_reference
            else ""
        )
        return (
            f"{reference}{prompt}\n\nSPOKEN SCRIPT (the presenter says exactly these words, in a natural teaching voice with "
            f"accurate lip-sync, adding and omitting nothing, and finishing about half a second before the {seconds}-second "
            f"clip ends):\n\"{video_script(scene)}\""
        )

    @staticmethod
    def _saved_prompt(storyboard: Storyboard, scene: Scene) -> str | None:
        """Use the reviewed/edited scene-wise script's prompt for this scene when one exists."""
        if not storyboard.resultId:
            return None
        try:
            script = result_store.load_script(storyboard.resultId)
        except result_store.ResultNotFound:
            return None
        for entry in (script or {}).get("scenes", []):
            if entry.get("sceneId") == scene.id and entry.get("visualPrompt", "").strip():
                continuity = (script.get("continuity") or "").strip()
                prefix = f"{continuity}\n\n" if continuity else ""
                return prefix + entry["visualPrompt"].strip()
        return None

    async def generate_scene(self, storyboard: Storyboard, scene: Scene, quality: str = "final") -> dict:
        """Render ONE clip containing picture and speech together (same length by construction).

        Always runs the (paid) video model: it is only called on an explicit user click.
        quality="draft" renders at 360p (cheaper) to check the script, character and speech first.
        """
        from app.services.presenter_image import ensure_presenter_image
        from app.services.speech_check import check_speech

        client = getattr(self.llm, "client", None)
        dest = self.path_for(storyboard, scene)
        seconds = clip_seconds_for(scene)
        reference = await ensure_presenter_image(storyboard, client)
        saved = self._saved_prompt(storyboard, scene)
        visual = saved or await self.write_prompt(storyboard, scene, seconds)
        prompt = self.with_script(visual, scene, seconds, has_reference=reference is not None)
        resolution = QUALITY_RESOLUTION.get(quality)
        logger.info(
            "Rendering scene video; scene_id=%s model=%s seconds=%s quality=%s reference=%s",
            scene.id, settings.gemini_video_model, seconds, quality, bool(reference),
        )
        if storyboard.resultId:
            try:
                (dest.parent / f"{dest.stem}.prompt.txt").write_text(prompt, encoding="utf-8")
            except OSError:
                logger.warning("Could not store the video prompt", exc_info=True)

        def render() -> None:
            with httpx.Client(timeout=60, follow_redirects=True) as http:
                tmp = dest.with_name(dest.stem + ".tmp.mp4")
                self.generator._generate_clip(
                    http, storyboard, scene, tmp, prompt=prompt, seconds=seconds,
                    reference_images=[reference] if reference else None, resolution=resolution,
                )
                tmp.replace(dest)

        await asyncio.to_thread(render)
        if storyboard.resultId:
            (dest.parent.parent / "merged" / "scenes-merged.mp4").unlink(missing_ok=True)  # joined video is now out of date
            result_store.mirror_video(storyboard.resultId, dest, dest.name)
        check = await check_speech(client, dest, video_script(scene))
        if check and storyboard.resultId:
            try:
                (dest.parent / f"{dest.stem}.check.json").write_text(_json(check), encoding="utf-8")
            except OSError:
                logger.warning("Could not store the speech check", exc_info=True)
        return {"path": dest, "quality": quality, "reference": reference, "speech": check}


def join_scene_videos(result_id: str, scene_ids: list[str]) -> dict:
    """Join the already generated scene videos, in the given scene order, into ONE file. Free: no Gemini call.

    Raises ValueError with a message the user can act on.
    """
    from app.services.mp4_merge import MergeError, merge_mp4, validate_mp4

    if not scene_ids:
        raise ValueError("There are no scenes to join.")
    paths = [result_store.video_path(result_id, scene_id) for scene_id in scene_ids]
    missing = [scene_id for scene_id, path in zip(scene_ids, paths) if not path.is_file()]
    if missing:
        raise ValueError("Generate a video for every scene first. Missing: " + ", ".join(missing))
    target = result_store.merged_scenes_path(result_id)
    try:
        merge_mp4(paths, target)
        seconds = validate_mp4(target)["duration"]
    except MergeError as exc:
        raise ValueError(
            "The scene videos could not be joined. This usually means some were generated at a different quality "
            f"(draft and final) or size; generate them all the same way and try again. ({exc})"
        ) from exc
    result_store.mirror_video(result_id, target, "scenes-merged.mp4")
    return {
        "url": f"/results/{result_id}/merged/{target.name}",
        "sceneCount": len(paths),
        "seconds": round(seconds, 1),
    }
