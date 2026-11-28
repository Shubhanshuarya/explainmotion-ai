"""One teaching video for the WHOLE topic, taught by a single animated character (10-30 seconds).

The user sees and edits ONE spoken script and ONE visual production prompt for the whole video.
Gemini makes at most 15 s per call, so up to 15 s is ONE video (one call) and anything longer (up to 30 s) is
exactly TWO videos of at most 15 s each, which are joined into ONE file right after they are generated. The split only happens at generation time;
it never shows in the script. Generating the video (paid Gemini calls) only ever happens from an explicit,
confirmed user click.
"""
import asyncio
import hashlib
import json
import logging
import math
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
from pydantic import BaseModel, ConfigDict, model_validator

from app.core.config import settings
from app.schemas.storyboard import Storyboard
from app.services import result_store
from app.services.mp4_merge import MergeError, merge_mp4, mp4_duration_seconds

logger = logging.getLogger(__name__)

MIN_TOTAL_SECONDS = 10
MAX_TOTAL_SECONDS = 600  # a safety cap (40 paid calls), not a product limit
SPEECH_CHECK_MAX_SECONDS = 90
MAX_CLIP_SECONDS = 15
SPEECH_WPS = 2.3
DRAFT_RESOLUTION = "360p"

_CORE_INSTRUCTIONS = """You are a world-class children's-TV-grade teacher, scriptwriter and director. Write ONE complete teaching video script that explains the WHOLE topic from start to finish, performed by a single recurring ANIMATED character who talks straight to the camera. It is ONE video of `totalSeconds` seconds: it must flow as one continuous lesson with a beginning (a hook), a middle (the key ideas, built up one after another with one concrete example or demonstration) and an end (a one-sentence takeaway).

Use `sourceMaterial` (the lesson outline the user already approved) only as the content to cover and its order; condense it into the most important 2-3 ideas that fit the time. Never invent facts.

Teaching level: follow `teachingLevel` exactly (design sensible rules from the audience if empty): vocabulary, sentence length, pace, analogies, tone, depth. Spoken words must be easy to HEAR: short sentences, formulas spelled out in words, no parentheses, emojis or stage directions.

`spokenScript`: the complete words the character says, as plain continuous speech, at most `maxWords` words (speech runs about 2 words per second). No headings, no segments, no stage directions.

Also design the production bible for this one video (be concrete down to the detail):
- `presenter`: ONE animated character (a stylised 3D or 2D cartoon person, animal, robot or mascot; friendly, expressive, adult-looking or non-human, never a child or a real person). Exact face and eyes, hair or fur, colours, body proportions, clothing pieces with exact colours, accessories, signature gestures, expressions and VOICE (pitch, speed, accent, warmth). Use the supplied presenter if one is given, but make it an animated character.
- `setting`: one consistent place: layout, background, wall and floor colours, props and where they stand, light sources and colour.
- `continuity`: a compact 90-120 word paragraph with the exact look, voice, setting and animation style.
- `bible`: 500-800 words of plain labelled paragraphs covering concept and learning goal, audience and teaching level, animation style and colour palette, camera language, how the character teaches with props and demonstrations, voice and audio direction (no music), and the continuity rules and negatives (no scene cuts, no captions, no extra characters, no morphing).
Return JSON with: title, overview (2 sentences), presenter, setting, continuity, bible and spokenScript."""

_VISUAL_INSTRUCTIONS = """You are a world-class animation director and prompt engineer for a text-to-video model that generates animated picture AND synchronized speech. Write the ONE complete, extremely detailed production prompt for the whole video: a single animated teaching video, `totalSeconds` long, in which one recurring character explains the topic to the camera.

Leave nothing to chance: describe every important thing the viewer will see, with concrete visual detail (colours, shapes, materials, sizes, positions, motion). Write 450 to 650 words of flowing description in this order, as plain labelled paragraphs:
1. FORMAT: begin with "In a single continuous shot, no scene cuts," then the exact length (`totalSeconds`), 16:9, an animated look. Gentle camera moves only (slow push-in, small pan).
2. CHARACTER: repeat the `presenter` description faithfully and in full detail (face, eyes, hair or fur, colours, proportions, clothing and accessories) plus expressions and the hand gestures used at specific moments. Natural lip-sync, eye contact with the camera.
3. SETTING AND LIGHTING: repeat the `setting` (and follow `productionBible` and `continuityRules`, which override anything vaguer).
4. TEACHING VISUALS: the exact props, diagrams or demonstrations the character uses, in the order of the lesson: shape, colour, size, position in the frame and how each moves; use the concrete example from the script. If any text appears use at most 3 short words, large and clear; otherwise no text.
5. TIMELINE across the WHOLE video written as "[0-4s] ...", "[4-8s] ..." and so on up to `totalSeconds`: what the character does and says (which words of the script), the camera, and what changes on screen. Visuals illustrate each phrase at the moment it is spoken. One unbroken shot from start to finish, with the character, room and lighting never changing.
6. LEVEL AND AUDIO: gestures, energy and visual simplicity matched to `teachingLevel`; the character's voice per `presenter`; no background music.
7. NEGATIVES: no scene cuts, no captions or subtitles, no extra characters, no morphing or flicker, no change to the character's face, clothes or colours.
Do not write or quote the spoken script; it is added separately. Return the prompt in the `prompt` field."""


class Core(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    overview: str
    presenter: str
    setting: str
    continuity: str
    bible: str
    spokenScript: str


class VisualPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str


class FullScript(BaseModel):
    """ONE script and ONE visual prompt for the whole video."""

    model_config = ConfigDict(extra="forbid")
    title: str
    totalSeconds: int
    overview: str
    presenter: str
    setting: str
    continuity: str
    bible: str
    spokenScript: str
    visualPrompt: str
    generatedAt: str = ""

    @model_validator(mode="before")
    @classmethod
    def _from_older_format(cls, data):
        """Scripts saved when the video was split into parts: fold them into one script and one prompt."""
        if isinstance(data, dict) and "parts" in data:
            data = {k: v for k, v in data.items() if k not in ("parts", "fullScript")} | {
                "spokenScript": data.get("fullScript") or " ".join(p.get("spokenScript", "") for p in data["parts"]),
                "visualPrompt": "\n\n".join(p.get("visualPrompt", "") for p in data["parts"]),
            }
        return data


def word_count(text: str) -> int:
    return len(re.findall(r"\S+", text))


def speech_seconds(text: str) -> int:
    return math.ceil(word_count(text) / SPEECH_WPS)


def plan_segments(total_seconds: int) -> list[int]:
    """Equal parts of at most 15 s: 10 -> [10], 30 -> [15, 15], 45 -> [15, 15, 15], 25 -> [13, 12]."""
    total = max(MIN_TOTAL_SECONDS, min(MAX_TOTAL_SECONDS, int(total_seconds)))
    parts = math.ceil(total / MAX_CLIP_SECONDS)
    base, extra = divmod(total, parts)
    return [base + (1 if i < extra else 0) for i in range(parts)]


def check_fits(script: FullScript) -> None:
    """The script must be speakable inside the video length."""
    if not MIN_TOTAL_SECONDS <= script.totalSeconds <= MAX_TOTAL_SECONDS:
        raise ValueError(f"The video must be between {MIN_TOTAL_SECONDS} and {MAX_TOTAL_SECONDS} seconds.")
    needed = speech_seconds(script.spokenScript) + 1
    if needed > script.totalSeconds:
        raise ValueError(
            f"The script needs about {needed} seconds to speak but the video is {script.totalSeconds} seconds. "
            "Shorten the script or choose a longer video."
        )


def split_script(text: str, segments: list[int]) -> list[str]:
    """Cut the spoken script at sentence ends so each Gemini call speaks its share of the words."""
    if len(segments) == 1:
        return [text.strip()]
    sentences = [s.strip() for s in re.findall(r"[^.!?]+[.!?]+[\"')]*|[^.!?]+$", text.strip()) if s.strip()]
    total_words = max(1, word_count(text))
    total_seconds = sum(segments)
    out: list[str] = []
    cursor = 0
    for index, seconds in enumerate(segments):
        if index == len(segments) - 1:
            out.append(" ".join(sentences[cursor:]).strip())
            break
        target = total_words * seconds / total_seconds
        remaining_segments = len(segments) - index - 1
        taken: list[str] = []
        words = 0
        while cursor < len(sentences) - remaining_segments:
            next_words = word_count(sentences[cursor])
            if taken and words + next_words / 2 > target:
                break
            taken.append(sentences[cursor])
            words += next_words
            cursor += 1
        out.append(" ".join(taken).strip())
    if sum(1 for chunk in out if chunk) < len(segments):  # fewer sentences than calls: cut by words instead
        words = text.split()
        size = math.ceil(len(words) / len(segments))
        out = [" ".join(words[i * size:(i + 1) * size]) for i in range(len(segments))]
    return out


async def generate_full_script(storyboard: Storyboard, total_seconds: int, llm) -> FullScript:
    total = max(MIN_TOTAL_SECONDS, min(MAX_TOTAL_SECONDS, int(total_seconds)))
    max_words = max(15, int((total - 1) * 2.0))
    core_input = {
                "topic": storyboard.title,
                "description": storyboard.description,
                "audience": storyboard.targetAudience,
                "teachingLevel": storyboard.teachingLevel,
                "suppliedPresenter": storyboard.presenter,
                "suppliedSetting": storyboard.setting,
                "totalSeconds": total,
                "maxWords": max_words,
                "sourceMaterial": [
                    {"title": s.title, "goal": s.visualPrompt, "spoken": s.narration} for s in storyboard.scenes
                ],
    }
    core = await llm.generate_structured(
        instructions=_CORE_INSTRUCTIONS, input_text=json.dumps(core_input, ensure_ascii=False), output_model=Core
    )
    if word_count(core.spokenScript) > max_words:  # too long to speak in the video: ask once for a shorter script
        core_input["problem"] = (
            f"Your previous spokenScript had {word_count(core.spokenScript)} words but the limit is {max_words}. "
            f"Rewrite the WHOLE result with a spokenScript of at most {max_words} words."
        )
        core = await llm.generate_structured(
            instructions=_CORE_INSTRUCTIONS, input_text=json.dumps(core_input, ensure_ascii=False), output_model=Core
        )
    visual = await llm.generate_structured(
        instructions=_VISUAL_INSTRUCTIONS,
        input_text=json.dumps(
            {
                "audience": storyboard.targetAudience,
                "teachingLevel": storyboard.teachingLevel,
                "presenter": core.presenter,
                "setting": core.setting,
                "productionBible": core.bible,
                "continuityRules": core.continuity,
                "totalSeconds": total,
                "videoTopic": core.title,
                "scriptTheCharacterSpeaks": core.spokenScript,
            },
            ensure_ascii=False,
        ),
        output_model=VisualPrompt,
    )
    return FullScript(
        title=core.title, totalSeconds=total, overview=core.overview, presenter=core.presenter, setting=core.setting,
        continuity=core.continuity, bible=core.bible, spokenScript=core.spokenScript.strip(),
        visualPrompt=visual.prompt.strip(), generatedAt=datetime.now(timezone.utc).isoformat(timespec="seconds"),
    )


def to_markdown(script: FullScript) -> str:
    return "\n".join([
        f"# {script.title}\n", script.overview, f"\nLength: {script.totalSeconds}s\n",
        "## Spoken script\n", script.spokenScript, "\n## Visual production prompt\n", script.visualPrompt,
        "\n## Production bible\n", script.bible, "\n## Presenter\n", script.presenter, "\n## Setting\n", script.setting,
        "\n## Continuity\n", script.continuity,
    ]) + "\n"


def call_prompt(script: FullScript, index: int, seconds: list[int], words: str, has_reference: bool) -> str:
    """The prompt for one Gemini call: the single visual prompt, plus which part of the timeline this video covers."""
    start = sum(seconds[:index])
    end = start + seconds[index]
    reference = (
        "REFERENCE IMAGE: the attached image shows the animated presenter character. Keep the character's face, body, "
        "clothing and colours exactly as in that image in every frame.\n\n"
        if has_reference else ""
    )
    count = len(seconds)
    if count == 1:
        window = ""
    elif index == 0:
        window = (
            f"This video is part 1 of {count}: it covers the first {seconds[0]} seconds ([0s]-[{end}s]) of a "
            f"{script.totalSeconds}-second lesson. Perform only the beats of the timeline below that fall in "
            f"[0s]-[{end}s]. It ends mid-lesson, not with a conclusion, because part 2 follows.\n\n"
        )
    else:
        last = index == count - 1
        window = (
            f"This video is part {index + 1} of {count}: it covers seconds {start}-{end} of a {script.totalSeconds}-second "
            f"lesson and directly follows part {index}. Open in the same room, lighting and character pose as the end of "
            f"part {index}, without re-introducing the topic. Treat second {start} of the timeline below as [0s] and "
            f"perform only the beats that fall in {start}-{end}s. "
            + ("It is the last part, so it ends the lesson with the takeaway." if last else f"It ends mid-lesson because part {index + 2} follows.")
            + "\n\n"
        )
    continuity = f"{script.continuity.strip()}\n\n" if script.continuity.strip() else ""
    return (
        f"{reference}{window}{continuity}FULL-VIDEO PRODUCTION PROMPT:\n{script.visualPrompt.strip()}\n\n"
        f"SPOKEN SCRIPT FOR THIS {seconds[index]}-SECOND VIDEO (the character says exactly these words, in a natural "
        f"teaching voice with accurate lip-sync, adding and omitting nothing, and finishing about half a second before "
        f"the video ends):\n\"{words.strip()}\""
    )


def _prompt_hash(prompt: str, seconds: int, quality: str) -> str:
    return hashlib.sha256(f"{quality}|{seconds}|{prompt}".encode("utf-8")).hexdigest()[:24]


def _load_state(folder: Path) -> dict:
    try:
        return json.loads((folder / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


async def generate_full_video(
    result_id: str, script: FullScript, client, generator, quality: str = "draft"
) -> dict:
    """Render the video: one Gemini call per part of at most 15 s, then join the parts into ONE file.

    Paid: only call from an explicit, confirmed user click. Parts that were already generated for exactly the same
    prompt and quality are reused (not paid for again), so repeating a run after a failed part only pays for what is
    missing.
    """
    from types import SimpleNamespace

    from app.services.gemini_video_generator import GeminiVideoError
    from app.services.presenter_image import ensure_presenter_image
    from app.services.speech_check import check_speech

    check_fits(script)
    seconds = plan_segments(script.totalSeconds)
    words = split_script(script.spokenScript, seconds)
    folder = result_store.result_dir(result_id) / "full_video"
    folder.mkdir(exist_ok=True)
    reference = await ensure_presenter_image(
        SimpleNamespace(
            resultId=result_id, presenter=script.presenter, setting=script.setting,
            animated=True, image_name="full_video_presenter.png",
        ),
        client,
    )
    resolution = DRAFT_RESOLUTION if quality == "draft" else None
    refs = [reference] if reference else None
    sem = asyncio.Semaphore(max(1, settings.gemini_video_concurrency))
    state = _load_state(folder)
    (folder / "video.mp4").unlink(missing_ok=True)  # a joined file from an earlier run is rebuilt below

    prompts = [call_prompt(script, i, seconds, words[i], reference is not None) for i in range(len(seconds))]
    hashes = [_prompt_hash(prompts[i], seconds[i], quality) for i in range(len(seconds))]

    def render(index: int) -> tuple[Path, bool]:
        number = index + 1
        dest = folder / f"part-{number}.mp4"
        (folder / f"call-{number}.prompt.txt").write_text(prompts[index], encoding="utf-8")
        if state.get(str(number)) == hashes[index] and dest.is_file() and mp4_duration_seconds(dest) is not None:
            return dest, True  # already generated for exactly this prompt: no new paid call
        scene = SimpleNamespace(id=f"part-{number}", title=script.title, duration=seconds[index])
        tmp = dest.with_name(dest.stem + ".tmp.mp4")
        with httpx.Client(timeout=60, follow_redirects=True) as http:
            generator._generate_clip(
                http, None, scene, tmp, prompt=prompts[index], seconds=seconds[index],
                reference_images=refs, resolution=resolution,
            )
        tmp.replace(dest)
        return dest, False

    async def run(index: int):
        async with sem:
            return await asyncio.to_thread(render, index)

    results = await asyncio.gather(*(run(i) for i in range(len(seconds))), return_exceptions=True)
    done = [(i, r[0]) for i, r in enumerate(results) if not isinstance(r, BaseException)]
    failed = [(i, r) for i, r in enumerate(results) if isinstance(r, BaseException)]
    reused = sum(1 for r in results if not isinstance(r, BaseException) and r[1])
    for i, _ in done:  # remember what is finished, so a repeated run only pays for the missing parts
        state[str(i + 1)] = hashes[i]
    (folder / "state.json").write_text(json.dumps(state), encoding="utf-8")
    if not done:
        raise failed[0][1]
    warning = None
    if failed:
        missing = ", ".join(str(i + 1) for i, _ in failed)
        warning = (
            f"Part{'s' if len(failed) > 1 else ''} {missing} could not be generated ({failed[0][1]}). "
            f"The finished parts were saved. Click Generate again to retry only the missing part"
            f"{'s' if len(failed) > 1 else ''}: finished parts are reused and not paid for twice."
        )
        logger.warning("Video parts failed; parts=%s error=%s", missing, failed[0][1])

    # Join the parts into ONE video file right away. Never fatal: if it cannot be done safely the parts are kept.
    parts = []
    joined_path = None
    if len(done) > 1 and not failed:
        joined_path, merge_note = _try_join(folder, [path for _, path in done])
        if merge_note:
            warning = merge_note
    check_speech_ok = script.totalSeconds <= SPEECH_CHECK_MAX_SECONDS  # long videos are too big to transcribe in one go
    if joined_path is not None:
        result_store.mirror_video(result_id, joined_path, "single-video.mp4")
        check = await check_speech(client, joined_path, " ".join(words)) if check_speech_ok else None
        parts.append({
            "part": 1,
            "url": f"/results/{result_id}/full_video/{joined_path.name}",
            "clipSeconds": sum(seconds),
            "speechMatch": check["match"] if check else None,
            "transcript": check["transcript"] if check else None,
        })
    else:
        for number, (index, path) in enumerate(done, start=1):
            archive = "single-video.mp4" if len(done) == 1 else f"single-video-part-{index + 1}.mp4"
            result_store.mirror_video(result_id, path, archive)
            check = await check_speech(client, path, words[index]) if check_speech_ok else None
            parts.append({
                "part": number,
                "url": f"/results/{result_id}/full_video/{path.name}",
                "clipSeconds": seconds[index],
                "speechMatch": check["match"] if check else None,
                "transcript": check["transcript"] if check else None,
            })
    manifest = {
        "quality": quality,
        "totalSeconds": sum(seconds[i] for i, _ in done),
        "joined": len(parts) == 1,
        "callCount": len(seconds),
        "reusedParts": reused,
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "parts": parts,
        "presenterImage": f"/results/{result_id}/full_video_presenter.png" if reference else None,
        "warning": warning,
    }
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def _try_join(folder: Path, parts: list[Path]) -> tuple[Path | None, str | None]:
    """Join the part files into full_video/video.mp4. Returns (path, None) or (None, why-not). Never raises."""
    target = folder / "video.mp4"
    try:
        merge_mp4(parts, target)
        return target, None
    except MergeError as exc:
        logger.warning("Could not join the parts; keeping them separate: %s", exc)
        return None, f"The parts could not be joined into one file ({exc}), so they play one after another."
    except Exception as exc:  # joining is a convenience; it must never lose the generated videos
        logger.warning("Unexpected error while joining; keeping the parts: %s", type(exc).__name__)
        return None, "The parts could not be joined into one file, so they play one after another."


def join_existing(result_id: str) -> dict:
    """Free (no Gemini call): join the parts of an already generated video into one file and update its manifest."""
    folder = result_store.result_dir(result_id) / "full_video"
    manifest_path = folder / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("There is no generated video to join.") from exc
    if manifest.get("joined") or len(manifest.get("parts", [])) < 2:
        return manifest
    files = [folder / part["url"].rsplit("/", 1)[-1] for part in manifest["parts"]]
    missing = [f.name for f in files if not f.is_file()]
    if missing:
        raise ValueError("Some parts are missing: " + ", ".join(missing))
    joined, note = _try_join(folder, files)
    if joined is None:
        raise ValueError(note or "The parts could not be joined.")
    result_store.mirror_video(result_id, joined, "single-video.mp4")
    manifest["parts"] = [{
        "part": 1, "url": f"/results/{result_id}/full_video/{joined.name}",
        "clipSeconds": sum(p["clipSeconds"] for p in manifest["parts"]), "speechMatch": None, "transcript": None,
    }]
    manifest["joined"] = True
    manifest["warning"] = None
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
