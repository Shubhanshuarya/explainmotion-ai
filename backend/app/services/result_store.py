"""File-based library of past generations.

Every generation gets its own folder under RESULTS_DIR:

    results/<result_id>/
        meta.json         id, title, timestamps, audience, scene count, flags
        request.json      the prompt, audience and requested length
        outline.json      the approved/edited lesson outline
        storyboard.json   the full storyboard (kept up to date as the user edits)
        audio/<scene>.wav narration audio generated for each scene
        quiz.json          the multiple-choice quiz
        merged/            all scene videos joined into one file (on request)
        script.json/.md    scene-by-scene production script (optional)
        videos/<scene>.mp4 scene-wise AI clips (also copied to generated_videos/<id>/) (only created on an explicit, confirmed user click)
        full_video/        the single animated teaching video: script.json/.md, part-N.mp4, prompts, manifest.json
                           (clips are only created on an explicit, confirmed user click)
        exports/*         MP4/GIF exports downloaded from the app
"""
import json
import re
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import settings

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_lock = threading.Lock()


class ResultNotFound(KeyError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "lesson"


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", name)[:80] or "scene"


def valid_id(result_id: str) -> str:
    if not _ID_RE.fullmatch(result_id or ""):
        raise ResultNotFound(result_id)
    return result_id


def result_dir(result_id: str) -> Path:
    path = settings.results_dir / valid_id(result_id)
    if not path.is_dir():
        raise ResultNotFound(result_id)
    return path


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def create_result(source_text: str, audience: str, duration: int, title: str = "") -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    with _lock:
        base = f"{stamp}-{_slug(title or source_text)}"
        result_id, n = base, 1
        while (settings.results_dir / result_id).exists():
            n += 1
            result_id = f"{base}-{n}"
        folder = settings.results_dir / result_id
        folder.mkdir(parents=True)
    _write_json(folder / "request.json", {"sourceText": source_text, "audience": audience, "duration": duration})
    _write_json(
        folder / "meta.json",
        {
            "id": result_id,
            "title": title or source_text[:60],
            "createdAt": _now(),
            "updatedAt": _now(),
            "audience": audience,
            "duration": duration,
            "status": "planned",
            "sceneCount": 0,
        },
    )
    return result_id


def _touch(folder: Path, **changes: Any) -> None:
    meta = _read_json(folder / "meta.json", {}) or {}
    meta.update(changes)
    meta["updatedAt"] = _now()
    _write_json(folder / "meta.json", meta)


def save_outline(result_id: str, outline: dict) -> None:
    folder = result_dir(result_id)
    _write_json(folder / "outline.json", outline)
    _touch(folder, title=outline.get("title") or None or _read_json(folder / "meta.json", {}).get("title"))


def save_storyboard(result_id: str, storyboard: dict) -> None:
    folder = result_dir(result_id)
    _write_json(folder / "storyboard.json", storyboard)
    _touch(
        folder,
        title=storyboard.get("title"),
        status="ready",
        sceneCount=len(storyboard.get("scenes", [])),
        totalDuration=storyboard.get("totalDuration"),
    )


def copy_audio(result_id: str, scene_id: str, source: Path) -> None:
    if not source.is_file():
        return
    target = result_dir(result_id) / "audio"
    target.mkdir(exist_ok=True)
    shutil.copyfile(source, target / f"{_safe(scene_id)}.wav")


def audio_path(result_id: str, scene_id: str) -> Path:
    return result_dir(result_id) / "audio" / f"{_safe(scene_id)}.wav"


def video_path(result_id: str, scene_id: str) -> Path:
    folder = result_dir(result_id) / "videos"
    folder.mkdir(exist_ok=True)
    return folder / f"{_safe(scene_id)}.mp4"


def mirror_video(result_id: str, source: Path, name: str) -> Path | None:
    """Also keep every generated video in the generated_videos folder: generated_videos/<result_id>/<name>.

    The Library keeps working from the result folder; this is the plain archive of the video files.
    """
    import logging

    try:
        target = settings.video_asset_dir / valid_id(result_id)
        target.mkdir(parents=True, exist_ok=True)
        destination = target / name
        shutil.copyfile(source, destination)
        return destination
    except (OSError, ResultNotFound):
        logging.getLogger(__name__).warning("Could not copy the video to generated_videos", exc_info=True)
        return None


def merged_scenes_path(result_id: str) -> Path:
    """Where the joined scene-by-scene video lives (kept out of videos/ so it is not mistaken for a scene clip)."""
    folder = result_dir(result_id) / "merged"
    folder.mkdir(exist_ok=True)
    return folder / "scenes-merged.mp4"


def save_export(result_id: str, filename: str, content: bytes) -> None:
    folder = result_dir(result_id) / "exports"
    folder.mkdir(exist_ok=True)
    (folder / filename).write_bytes(content)


def _clips(folder: Path) -> list[Path]:
    """Finished clips only (ignore in-progress *.tmp.mp4 files)."""
    videos = folder / "videos"
    if not videos.is_dir():
        return []
    return sorted(p for p in videos.glob("*.mp4") if ".tmp" not in p.name)


def list_results() -> list[dict]:
    root = settings.results_dir
    if not root.is_dir():
        return []
    items = []
    for folder in root.iterdir():
        meta = _read_json(folder / "meta.json") if folder.is_dir() else None
        if not meta:
            continue
        count = len(_clips(folder)) + len(
            [p for p in (folder / "full_video").glob("part-*.mp4") if ".tmp" not in p.name]
        ) if (folder / "full_video").is_dir() else len(_clips(folder))
        meta["hasVideo"] = count > 0
        meta["videoCount"] = count
        items.append(meta)
    return sorted(items, key=lambda m: m.get("updatedAt", ""), reverse=True)


def load_result(result_id: str) -> dict:
    folder = result_dir(result_id)
    videos = {clip.stem: f"/results/{result_id}/videos/{clip.name}" for clip in _clips(folder)}
    audios = {}
    if (folder / "audio").is_dir():
        for clip in (folder / "audio").glob("*.wav"):
            audios[clip.stem] = f"/results/{result_id}/audio/{clip.name}"
    return {
        "presenterImage": f"/results/{result_id}/presenter.png" if (folder / "presenter.png").is_file() else None,
        "audios": audios,
        "sceneMerged": (
            f"/results/{result_id}/merged/scenes-merged.mp4" if (folder / "merged" / "scenes-merged.mp4").is_file() else None
        ),
        "script": _read_json(folder / "script.json"),
        "quiz": _read_json(folder / "quiz.json"),
        "fullScript": _read_json(folder / "full_video" / "script.json"),
        "fullVideo": _read_json(folder / "full_video" / "manifest.json"),
        "meta": _read_json(folder / "meta.json", {}),
        "request": _read_json(folder / "request.json", {}),
        "outline": _read_json(folder / "outline.json"),
        "storyboard": _read_json(folder / "storyboard.json"),
        "videos": videos,
    }


def save_script(result_id: str, script: dict) -> None:
    folder = result_dir(result_id)
    _write_json(folder / "script.json", script)
    _touch(folder)


def load_script(result_id: str) -> dict | None:
    return _read_json(result_dir(result_id) / "script.json")


def save_script_markdown(result_id: str, text: str) -> None:
    (result_dir(result_id) / "script.md").write_text(text, encoding="utf-8")


def save_quiz(result_id: str, quiz: dict) -> None:
    folder = result_dir(result_id)
    _write_json(folder / "quiz.json", quiz)
    _touch(folder)


def save_full_script(result_id: str, script: dict, markdown: str) -> None:
    folder = result_dir(result_id)
    (folder / "full_video").mkdir(exist_ok=True)
    _write_json(folder / "full_video" / "script.json", script)
    (folder / "full_video" / "script.md").write_text(markdown, encoding="utf-8")
    _touch(folder)


def load_full_script(result_id: str) -> dict | None:
    return _read_json(result_dir(result_id) / "full_video" / "script.json")


def delete_result(result_id: str) -> None:
    shutil.rmtree(result_dir(result_id))
