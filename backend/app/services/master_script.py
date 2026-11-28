"""Scene-wise production script written by GPT: a master bible for the whole video plus a detailed prompt per scene.

Saved with the result, editable by the user, and used by the (paid) scene-wise video generation.
"""
import asyncio
import json
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict

from app.schemas.storyboard import Storyboard
from app.services.scene_video_service import SceneVideoService, clip_seconds_for, video_script

_BIBLE_INSTRUCTIONS = """You are a world-class showrunner and video director. Write the MASTER PRODUCTION PROMPT for an entire teaching video in which ONE recurring presenter character explains a topic to the camera, scene after scene. Every scene will be generated separately by a text-to-video model, so this document is what keeps all scenes looking, sounding and teaching like one coherent video.

Be extremely specific and concrete about everything that can be seen or heard, down to the detail (colours, shapes, materials, sizes, positions, lighting direction). Write 700 to 1000 words of plain labelled paragraphs, in this order:
1. CONCEPT AND LEARNING GOAL: what the viewer will understand by the end, and the arc across the scenes (use `scenes` for titles and goals).
2. AUDIENCE AND TEACHING LEVEL: expand the supplied `teachingLevel` (design it if empty) into rules for vocabulary, sentence length, pace, analogies, tone and depth.
3. PRESENTER: expand the supplied `presenter` (design one if empty; an adult human or a cartoon / animal / robot character, never a child or a real person) with exact face, eyes, hair, skin tone, body, clothing pieces and colours, accessories, posture, signature gestures, facial expressions, and the VOICE (pitch, speed, accent, warmth, pauses).
4. SETTING: expand the supplied `setting` (design one if empty): room layout, background, wall and floor colours, props and where they stand, light sources, direction, colour and softness.
5. VISUAL STYLE AND CAMERA LANGUAGE: rendering style, colour palette and grading, lens and framing (shot sizes), allowed camera moves, depth of field, how teaching visuals (boards, props, diagrams) look.
6. AUDIO DIRECTION: how the presenter speaks, energy curve across the video, room ambience, no music.
7. PACING PER SCENE ROLE: how the energy and visuals differ for hook, build, demonstration, formula, real-world and recap scenes.
8. CONTINUITY RULES AND NEGATIVES: what must never change between scenes (face, clothes, colours, voice, room), what may change (props, board content), and the negatives: no scene cuts, no background music, no captions, no extra characters, no morphing.

Also return `overview` (2 sentences) and `continuity` (a compact 90-120 word paragraph with the exact presenter look, voice, setting and style that will be prepended to EVERY scene's prompt). Return JSON with fields overview, continuity and bible."""


class Bible(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overview: str
    continuity: str
    bible: str


class SceneScript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sceneId: str
    title: str
    clipSeconds: int
    spokenScript: str
    visualPrompt: str


class MasterScript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overview: str
    continuity: str
    bible: str
    scenes: list[SceneScript]
    generatedAt: str = ""


async def generate_master_script(storyboard: Storyboard, llm, concurrency: int = 4) -> MasterScript:
    context = {
        "videoTitle": storyboard.title,
        "audience": storyboard.targetAudience,
        "teachingLevel": storyboard.teachingLevel,
        "presenter": storyboard.presenter,
        "setting": storyboard.setting,
        "scenes": [
            {"order": s.order, "title": s.title, "goal": s.visualPrompt, "spoken": video_script(s),
             "template": s.lesson.template if s.lesson else None}
            for s in storyboard.scenes
        ],
    }
    bible = await llm.generate_structured(
        instructions=_BIBLE_INSTRUCTIONS, input_text=json.dumps(context, ensure_ascii=False), output_model=Bible
    )
    detailed = storyboard.model_copy(deep=True)
    if not detailed.presenter.strip():
        detailed.presenter = bible.continuity
    service = SceneVideoService(llm=llm, generator=object())  # prompt writing only; never touches the video model
    sem = asyncio.Semaphore(concurrency)

    async def one(scene) -> SceneScript:
        seconds = clip_seconds_for(scene)
        async with sem:
            prompt = await service.write_prompt(detailed, scene, seconds, bible=bible.bible, continuity=bible.continuity)
        return SceneScript(
            sceneId=scene.id, title=scene.title, clipSeconds=seconds,
            spokenScript=video_script(scene), visualPrompt=prompt,
        )

    scenes = await asyncio.gather(*(one(s) for s in storyboard.scenes))
    return MasterScript(
        overview=bible.overview, continuity=bible.continuity, bible=bible.bible, scenes=list(scenes),
        generatedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def to_markdown(script: MasterScript, title: str) -> str:
    parts = [f"# {title}: master production prompt\n", script.overview, "\n## Production bible\n", script.bible,
             "\n## Continuity (prepended to every scene)\n", script.continuity]
    for i, sc in enumerate(script.scenes, start=1):
        parts += [f"\n## Scene {i}: {sc.title} ({sc.clipSeconds}s)\n", "**Spoken script**\n", f"> {sc.spokenScript}\n",
                  "**Visual production prompt**\n", sc.visualPrompt]
    return "\n".join(parts) + "\n"


async def write_scene_script(storyboard: Storyboard, scene, llm) -> dict:
    """Write (or rewrite) the video production prompt of ONE scene and save it in the lesson's script file.

    Other scenes' prompts, the bible and the continuity text are kept exactly as they are. Uses the existing bible
    and continuity when the lesson has them, so a scene written on its own still matches the others.
    """
    from app.services import result_store
    from app.services.scene_video_service import video_script

    existing = (result_store.load_script(storyboard.resultId) if storyboard.resultId else None) or {}
    bible, continuity = existing.get("bible", ""), existing.get("continuity", "")
    seconds = clip_seconds_for(scene)
    service = SceneVideoService(llm=llm, generator=object())  # prompt writing only; never touches the video model
    prompt = await service.write_prompt(storyboard, scene, seconds, bible=bible, continuity=continuity)
    entry = {
        "sceneId": scene.id, "title": scene.title, "clipSeconds": seconds,
        "spokenScript": video_script(scene), "visualPrompt": prompt,
    }
    by_id = {e["sceneId"]: e for e in existing.get("scenes", [])}
    by_id[scene.id] = entry
    order = [s.id for s in storyboard.scenes]
    scenes = [by_id[i] for i in order if i in by_id] + [e for i, e in by_id.items() if i not in order]
    master = MasterScript(
        overview=existing.get("overview", ""), continuity=continuity, bible=bible, scenes=scenes,
        generatedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )
    data = master.model_dump(mode="json")
    if storyboard.resultId:
        result_store.save_script(storyboard.resultId, data)
        result_store.save_script_markdown(storyboard.resultId, to_markdown(master, storyboard.title))
    return data
