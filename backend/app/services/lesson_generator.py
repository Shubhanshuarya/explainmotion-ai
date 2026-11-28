"""Two-stage teaching-video generation with GPT.

Stage 1 (`generate_outline`): turn the prompt into a short, ordered lesson outline.
Stage 2 (`build_storyboard`): expand each approved outline scene into an editable,
template-driven `Lesson` plus narration. Rendering is done locally (Remotion).
"""
import asyncio
import json
import re

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.storyboard import (
    AnimationInstruction,
    Lesson,
    Outline,
    OutlineScene,
    Scene,
    Storyboard,
)

MIN_SCENE_SECONDS = 5
MAX_SCENE_SECONDS = 40
WORDS_PER_SECOND = 2.4

_OUTLINE_INSTRUCTIONS = """You are an award-winning teacher and explainer-video director (think Kurzgesagt, Veritasium, Khan Academy, Sesame Street for little ones). Plan a COMPLETE teaching video in which ONE recurring on-screen teacher character explains the topic, and the viewer genuinely understands it by the end.

Think first about: who the audience is, what they already know, what the 2-4 key ideas are, and which misconception or "why should I care" will hook them.

STEP 1 - TEACHING LEVEL (field `teachingLevel`). Decide from the audience how this video must be taught and write it as concrete rules the script writers will follow. Always cover: assumed prior knowledge; vocabulary rules (e.g. only everyday words / define every technical term the first time / domain jargon allowed); sentence length and pace (e.g. 6-9 word sentences, slow and playful vs. precise and brisk); where analogies come from (toys, animals, sports, games / school labs / the viewer's own job); tone and energy; how deep to go (one idea per scene, whether to include formulas or numbers); what to avoid (abstract maths, long sentences, unexplained symbols). Examples: a young child (4-8) -> toys, animals, snacks, playground; one tiny idea at a time; words a first-grader knows; lots of repetition and a playful, encouraging voice; no formulas. A school student -> friendly but precise terms defined on first use, relatable examples, simple formulas explained by intuition first. An adult beginner -> plain language, everyday analogies, no assumed background. A professional -> domain vocabulary, real systems and numbers, brisk and exact.

STEP 2 - PRESENTER (field `presenter`). Design ONE teacher character who appears in every scene, suited to the audience, and describe them precisely enough to be drawn identically every time: name, apparent age and build, face, hair, skin tone, clothing with exact colours, accessories, signature gesture, facial expressiveness, VOICE (pitch, speed, accent, warmth), and personality. For young children a friendly cartoon-style character or kind animal-like guide works well; for older audiences a warm, credible human teacher or a polished stylised presenter. Keep the visual style consistent (e.g. soft 3D animated look, or photorealistic). The presenter must be an ADULT human or a non-human / cartoon character (a friendly animal, robot or mascot), never a child or a real or famous person, because their picture is used as a reference image.

STEP 3 - SETTING (field `setting`). One consistent place where the presenter teaches (e.g. a bright science studio with a clean whiteboard wall, a cosy playroom with a big picture screen), with colour palette, lighting and key props, so every scene feels like the same show.

STEP 4 - SCENES. Teaching arc (adapt to the topic):
1. HOOK - a relatable question, surprising fact or everyday situation.
2. BUILD - one key idea per scene, simplest first, each scene building on the previous one. Go deep rather than wide: explain the idea fully (what, why, how) before moving on.
3. SEE IT - at least one scene that demonstrates the idea with a concrete example (the presenter shows a real object, a demonstration, a before/after).
4. FORMULA / RULE - only if the topic has one and the audience level calls for it; it follows the intuition, never before it.
5. REAL-WORLD - connect to something the audience meets in daily life.
6. COMMON MISTAKE - one scene that names a typical misunderstanding and corrects it (when the topic has one).
7. RECAP - the key takeaways, ending with the single most important idea.

Rules:
- Choose the best flowType for THIS topic: user-flow, data-flow, process-flow, timeline, comparison, architecture, sequence-diagram.
- Scene count: use `suggestedSceneCount` (about one scene per 20 seconds of the requested video length; the video must fit its requested length, so a short video has few scenes). Every scene teaches exactly ONE distinct idea, and each scene has room to EXPLAIN it properly: what it is, why it works that way, and a concrete example.
- Templates: hook, steps (flow of 2-5 labelled steps), stage (animated demonstration with moving labelled objects and arrows), equation, compare, recap.
- Never invent facts. Titles are short, specific to the topic, never generic ("Introduction", "Overview").
- Scene ids must be scene-1, scene-2, ... in order. The `goal` states what the viewer should understand after that scene and which example or analogy the presenter uses."""

_SCENE_INSTRUCTIONS = """You are an award-winning teacher writing ONE scene of a video in which the presenter character speaks to the camera. You output (a) the exact words the presenter SPEAKS and (b) the matching on-screen teaching content. The spoken words will be performed by the presenter in a generated video, so the audio and the visuals MUST say the same thing in the same order.

Follow the `teachingLevel` rules you are given to the letter: vocabulary, sentence length, pace, analogy sources, tone and depth. Re-read them before writing every sentence. If the audience is young, use simple words and short sentences even if the topic is hard; if it is expert, use exact domain terms.

NARRATION (what the presenter says):
- LENGTH IS A HARD LIMIT: write between `narrationWords.min` and `narrationWords.max` words (about `targetSeconds` seconds of speech). The whole video has a fixed length that the viewer chose, so never go over `narrationWords.max`, even if the idea feels incomplete. First person, directly to the viewer, as this presenter would actually talk (see `presenter`): warm and conversational, contractions fine, SHORT sentences, simple words.
- TEACH it properly within that budget, in this order: (1) say the idea in one simple sentence; (2) explain HOW or WHY it works in plain words; (3) give one concrete everyday example; (4) finish with a tiny takeaway or a quick question. With a large budget do all four; with a small budget (under about 25 words) keep only the idea and a tiny example. Define any new word the first time you use it.
- Written to be HEARD: spell out symbols and formulas in words ("force equals mass times acceleration"), no parentheses, bullets, emojis or stage directions, no unexplained jargon.
- Name the things being shown in the order they appear and use the same key words as the on-screen labels.
- Flow with the rest of the video (see allScenes): never repeat earlier scenes or give away later ones; use a natural bridge ("Now...", "But what if...") when it fits. The hook opens with the question; the recap ends on the single most important idea.

VIDEO SCRIPT (`videoScript`): a SHORT version of this scene's narration for a separate AI video clip of at most 15 seconds: at most 32 words (and never more than `narrationWords.max`), same simple language, the single most important idea plus the example. It must stand on its own.

ON-SCREEN CONTENT by template (fill only what the template needs, leave the rest empty):
- hook: headline = a curious question or surprising fact (<= 12 words); subline = one supporting line.
- steps: headline = the scene idea; items = 3 to 6 ordered steps that really explain the process (label <= 4 words, detail <= 16 words saying what happens and why, icon = one fitting emoji).
- stage: an animated demonstration that SHOWS the idea truthfully. headline = what we are watching. actors = 1 to 3 objects (label, one emoji, keyframes). Keyframes give position over normalized time t from 0 to 1 (include t=0 and t=1; x,y are 0..100 with x=0 left, y=0 top; keep objects within x 8..92 and y 30..80, floor line at y=78). arrows = force/direction arrows attached to an actor: dx,dy in -1..1 give direction (dx=1 points right), label e.g. "Push", start/end are normalized times when the arrow shows. The motion must match the narration step by step.
- equation: formula = plain text (e.g. "F = m x a"); items = one per symbol (label = the symbol, detail = plain-language meaning with a tiny example); headline = the rule in words.
- compare: headline; items with side "left" or "right" (2 to 3 per side; the first item of each side is that side's title).
- recap: headline like "What we learned"; items = 4 to 5 takeaways (label <= 10 words).
Also set: `explain` = ONE plain-language sentence (<= 30 words) that explains the idea shown, displayed under the headline; `example` = one real-life example (<= 24 words) shown as a callout; `takeaway` = a short memorable one-liner (<= 14 words) shown at the end. Any of these may be empty only if the template has no use for it.
All ids unique within the scene (i1, i2, a1...). Never invent facts.

JSON SHAPE (follow exactly): the top level has ONLY `narration`, `videoScript` and `lesson`. EVERYTHING that appears on screen (template, headline, subline, formula, explain, example, takeaway, items, actors, arrows) goes INSIDE the `lesson` object, never beside it. Output nothing except the JSON object."""


_LESSON_FIELDS = ("template", "headline", "subline", "formula", "explain", "example", "takeaway", "items", "actors", "arrows")


class SceneContent(BaseModel):
    """One scene as written by the model.

    Models sometimes put lesson fields (explain, example, takeaway, formula...) next to `narration` instead of inside
    `lesson`. That slip is repaired here rather than failing the whole lesson; unknown extra keys are ignored.
    """

    model_config = ConfigDict(extra="ignore")

    narration: str = Field(max_length=800)
    videoScript: str = Field(default="", max_length=300)
    lesson: Lesson

    @model_validator(mode="before")
    @classmethod
    def _gather_misplaced_lesson_fields(cls, data):
        if isinstance(data, dict) and isinstance(data.get("lesson"), dict):
            lesson = dict(data["lesson"])
            for key in _LESSON_FIELDS:
                value = data.get(key)
                if value not in (None, "", []) and lesson.get(key) in (None, "", []):
                    lesson[key] = value
            data = {**data, "lesson": lesson}
        return data


SECONDS_PER_SCENE = 20  # a scene explains one idea properly in about this long
PLAYER_PAD_SECONDS = 0.5  # the player holds every scene a moment longer than its speech


def suggested_scene_count(total_seconds: int) -> int:
    return max(2, min(30, round(total_seconds / SECONDS_PER_SCENE)))


def narration_budget(total_seconds: int, scene_count: int) -> dict:
    """How many words each scene may use so that all scenes together fit the length the user asked for."""
    target = max(3.0, total_seconds / max(1, scene_count) - PLAYER_PAD_SECONDS)
    max_words = max(8, round(target * 2.4))  # the voice speaks about 2.5 words a second
    min_words = min(max_words, max(6, round(target * 2.0)))
    return {"targetSeconds": round(target), "min": min_words, "max": max_words}


def outline_scene_seconds(outline: Outline) -> int:
    return len(outline.scenes) * SECONDS_PER_SCENE


def trim_to_words(text: str, max_words: int) -> str:
    """Keep whole sentences while they fit; if even the first is too long, cut it at the word limit."""
    text = text.strip()
    if word_count(text) <= max_words:
        return text
    kept: list[str] = []
    for sentence in re.findall(r"[^.!?]+[.!?]+[\"')]*|[^.!?]+$", text):
        if word_count(" ".join(kept + [sentence.strip()])) > max_words:
            break
        kept.append(sentence.strip())
    if kept:
        return " ".join(kept)
    return " ".join(text.split()[:max_words]).rstrip(",;:") + "."


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def duration_for_narration(narration: str, min_seconds: int = MIN_SCENE_SECONDS) -> int:
    words = len(re.findall(r"\S+", narration))
    return max(min_seconds, min(MAX_SCENE_SECONDS, round(words / WORDS_PER_SECOND) + 1))


class LessonGenerator:
    def __init__(self, llm, concurrency: int = 4):
        self.llm = llm
        self._sem = asyncio.Semaphore(concurrency)

    async def generate_outline(self, source_text: str, audience: str, duration: int) -> Outline:
        outline = await self.llm.generate_structured(
            instructions=_OUTLINE_INSTRUCTIONS,
            input_text=json.dumps(
                {
                    "topic": source_text,
                    "audience": audience,
                    "videoLengthSeconds": duration,
                    "suggestedSceneCount": suggested_scene_count(duration),
                },
                ensure_ascii=False,
            ),
            output_model=Outline,
        )
        for index, scene in enumerate(outline.scenes, start=1):
            scene.id = f"scene-{index}"
        return outline

    async def build_scene(
        self,
        outline: Outline,
        outline_scene: OutlineScene,
        order: int,
        source_text: str,
        audience: str,
        instruction: str = "",
        budget: dict | None = None,
    ) -> Scene:
        budget = budget or narration_budget(outline_scene_seconds(outline), len(outline.scenes))
        async with self._sem:
            payload = {
                        "videoTitle": outline.title,
                        "topic": source_text,
                        "audience": audience,
                        "teachingLevel": outline.teachingLevel,
                        "presenter": outline.presenter,
                        "setting": outline.setting,
                        "flowType": outline.flowType,
                        "allScenes": [
                            {"order": i, "title": s.title, "template": s.template}
                            for i, s in enumerate(outline.scenes, start=1)
                        ],
                        "thisScene": {
                            "order": order,
                            "title": outline_scene.title,
                            "goal": outline_scene.goal,
                            "template": outline_scene.template,
                        },
                        "narrationWords": {"min": budget["min"], "max": budget["max"]},
                        "targetSeconds": budget["targetSeconds"],
                        "extraInstruction": instruction,
                    }
            content = await self._structured_with_retry(
                instructions=_SCENE_INSTRUCTIONS,
                input_text=json.dumps(payload, ensure_ascii=False),
                output_model=SceneContent,
            )
            if word_count(content.narration) > budget["max"] + 3:  # the model ignored the limit: ask once more, by name
                payload["problem"] = (
                    f"Your narration had {word_count(content.narration)} words but the limit is {budget['max']}. "
                    f"Rewrite this scene with a narration of at most {budget['max']} words."
                )
                content = await self._structured_with_retry(
                    instructions=_SCENE_INSTRUCTIONS,
                    input_text=json.dumps(payload, ensure_ascii=False),
                    output_model=SceneContent,
                )
        # whatever the model did, the video keeps the length that was asked for
        content.narration = trim_to_words(content.narration, budget["max"])
        if content.videoScript:
            content.videoScript = trim_to_words(content.videoScript, min(32, budget["max"]))
        content.lesson.template = outline_scene.template
        # a short video leaves less than the usual 5 s minimum per scene
        return self.to_scene(outline, outline_scene, order, content, max(2, min(MIN_SCENE_SECONDS, budget["targetSeconds"])))

    async def _structured_with_retry(self, **kwargs):
        """The model occasionally returns an invalid shape twice in a row; one more full try rescues almost all of those."""
        from app.providers.openai_llm import OpenAIInvalidStructuredOutputError

        try:
            return await self.llm.generate_structured(**kwargs)
        except OpenAIInvalidStructuredOutputError:
            return await self.llm.generate_structured(**kwargs)

    @staticmethod
    def to_scene(
        outline: Outline, outline_scene: OutlineScene, order: int, content: SceneContent, min_seconds: int = MIN_SCENE_SECONDS
    ) -> Scene:
        visual_type = outline.flowType if outline_scene.template == "steps" else {
            "hook": "user-flow",
            "stage": "data-flow",
            "equation": "architecture",
            "compare": "comparison",
            "recap": "summary",
        }.get(outline_scene.template, "process-flow")
        return Scene(
            id=outline_scene.id,
            order=order,
            title=outline_scene.title,
            narration=content.narration.strip(),
            visualPrompt=outline_scene.goal,
            visualType=visual_type,
            duration=duration_for_narration(content.narration, min_seconds),
            transition=AnimationInstruction(type="fade-in", duration=400),
            lesson=content.lesson,
            videoScript=content.videoScript.strip() or None,
        )

    async def build_storyboard(
        self, outline: Outline, source_text: str, audience: str, total_seconds: int | None = None
    ) -> Storyboard:
        budget = narration_budget(total_seconds or len(outline.scenes) * SECONDS_PER_SCENE, len(outline.scenes))
        scenes = await asyncio.gather(
            *(
                self.build_scene(outline, s, index, source_text, audience, budget=budget)
                for index, s in enumerate(outline.scenes, start=1)
            )
        )
        return Storyboard(
            id="storyboard-" + re.sub(r"[^a-z0-9]+", "-", outline.title.lower()).strip("-")[:40],
            title=outline.title,
            description=outline.description or outline.title,
            targetAudience=audience,
            totalDuration=max(1, sum(s.duration for s in scenes)),
            scenes=list(scenes),
            teachingLevel=outline.teachingLevel,
            presenter=outline.presenter,
            setting=outline.setting,
        )
