"""Check that the presenter actually said the script: transcribe the clip with GPT and compare."""
import difflib
import logging
import re
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def match_score(expected: str, heard: str) -> float:
    a, b = _words(expected), _words(heard)
    if not a or not b:
        return 0.0
    return round(difflib.SequenceMatcher(None, a, b).ratio(), 2)


async def check_speech(client, video: Path, expected: str) -> dict | None:
    if client is None:
        return None
    try:
        result = await client.audio.transcriptions.create(
            model=settings.openai_transcribe_model,
            file=(video.name, video.read_bytes(), "video/mp4"),
        )
        transcript = (getattr(result, "text", "") or "").strip()
        return {"transcript": transcript, "match": match_score(expected, transcript)}
    except Exception as exc:  # the check is advisory only
        logger.warning("Speech check failed; error_type=%s", type(exc).__name__)
        return None
