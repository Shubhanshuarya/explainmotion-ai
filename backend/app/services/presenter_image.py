"""One reference image of the presenter, drawn by GPT and reused for every scene's video."""
import base64
import hashlib
import logging
from pathlib import Path

from app.core.config import settings
from app.services import result_store

logger = logging.getLogger(__name__)


def presenter_image_path(storyboard) -> Path | None:
    if not storyboard.resultId:
        return None
    return result_store.result_dir(storyboard.resultId) / getattr(storyboard, "image_name", "presenter.png")


def build_image_prompt(storyboard) -> str:
    return (
        "Character reference image for the recurring "
        + ("ANIMATED " if getattr(storyboard, "animated", False) else "")
        + "teacher character of an explainer video"
        + (" (stylised animation, not a photograph). " if getattr(storyboard, "animated", False) else ". ")
        + "\n"
        f"{storyboard.presenter}\n"
        f"Visual style matches this setting: {storyboard.setting or 'a bright, clean teaching space'}.\n"
        "Show the character from head to mid-thigh, standing, facing the camera, friendly neutral expression, "
        "arms relaxed at the sides, plain light background, soft even lighting. Clear, sharp, consistent rendering "
        "of the face, hair and clothing. No text, no logos, no watermark, no other people."
    )


def _signature(storyboard) -> str:
    """Fingerprint of everything the picture is drawn from, so an edited character gets a new picture."""
    return hashlib.sha256(build_image_prompt(storyboard).encode("utf-8")).hexdigest()


def _sig_path(path: Path) -> Path:
    return path.with_suffix(".sig")


async def ensure_presenter_image(storyboard, client, force: bool = False) -> Path | None:
    """Return the reference image, drawing it with GPT when it is missing, out of date or `force` is set.

    "Out of date" means the character or setting text changed since the image was drawn (or the image predates
    this check), so editing the character really changes the character. None if it cannot be made.
    """
    path = presenter_image_path(storyboard)
    if path is None or not storyboard.presenter.strip() or client is None:
        return None
    signature = _signature(storyboard)
    if not force and path.is_file() and path.stat().st_size > 0:
        try:
            if _sig_path(path).read_text(encoding="utf-8").strip() == signature:
                return path
        except OSError:
            pass  # no fingerprint: drawn before this check existed, so draw it again from the current text
    try:
        response = await client.images.generate(
            model=settings.openai_image_model,
            prompt=build_image_prompt(storyboard),
            n=1,
            size="1024x1536",
            quality=settings.openai_image_quality,
            output_format="png",
        )
        path.write_bytes(base64.b64decode(response.data[0].b64_json))
        _sig_path(path).write_text(signature, encoding="utf-8")
        return path
    except Exception as exc:  # the video can still be made without a reference image
        logger.warning("Presenter reference image failed; error_type=%s", type(exc).__name__)
        return None
