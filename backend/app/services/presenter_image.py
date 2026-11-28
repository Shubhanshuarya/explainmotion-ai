"""One reference image of the presenter, drawn by GPT and reused for every scene's video."""
import base64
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


async def ensure_presenter_image(storyboard, client) -> Path | None:
    """Return the saved reference image, drawing it with GPT on first use. None if it cannot be made."""
    path = presenter_image_path(storyboard)
    if path is None or not storyboard.presenter.strip() or client is None:
        return None
    if path.is_file() and path.stat().st_size > 0:
        return path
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
        return path
    except Exception as exc:  # the video can still be made without a reference image
        logger.warning("Presenter reference image failed; error_type=%s", type(exc).__name__)
        return None
