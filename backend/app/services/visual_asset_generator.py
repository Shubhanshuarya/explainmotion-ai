import asyncio
import base64
import binascii
import hashlib
import logging
import os
import tempfile
from pathlib import Path
from weakref import WeakKeyDictionary

from openai import (
    APIStatusError,
    AsyncOpenAI,
    OpenAIError,
    RateLimitError,
)

from app.core.config import settings
from app.providers.openai_llm import get_openai_error_code
from app.schemas.storyboard import Scene, VisualAsset

logger = logging.getLogger(__name__)
_ASSET_LOCKS: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Lock]] = (
    WeakKeyDictionary()
)


class VisualAssetError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        public_message: str = "Illustration generation failed. Retry this scene.",
    ):
        super().__init__(message)
        self.public_message = public_message


class VisualAssetGenerator:
    def __init__(self, client: AsyncOpenAI):
        self.client = client

    async def generate_for_scene(self, scene: Scene) -> VisualAsset:
        prompt = self._image_prompt(scene)
        digest = hashlib.sha256(
            "\0".join(
                (
                    settings.openai_image_model,
                    settings.openai_image_quality,
                    settings.openai_image_size,
                    prompt,
                )
            ).encode("utf-8")
        ).hexdigest()
        asset_id = f"img_{digest[:32]}"
        path = settings.visual_asset_dir / f"{asset_id}.png"
        loop_locks = _ASSET_LOCKS.setdefault(asyncio.get_running_loop(), {})
        lock = loop_locks.setdefault(asset_id, asyncio.Lock())

        async with lock:
            if path.is_file() and path.stat().st_size > 0:
                return self._asset(asset_id)

            try:
                response = await self.client.images.generate(
                    model=settings.openai_image_model,
                    prompt=prompt,
                    n=1,
                    size=settings.openai_image_size,
                    quality=settings.openai_image_quality,
                    output_format="png",
                )
            except RateLimitError as exc:
                error_code = get_openai_error_code(exc)
                self._log_failure(exc)
                if error_code in {"insufficient_quota", "billing_hard_limit_reached"}:
                    raise VisualAssetError(
                        "OpenAI image quota is exhausted",
                        public_message=(
                            "OpenAI image quota is exhausted. Check the project's billing and usage limits."
                        ),
                    ) from exc
                raise VisualAssetError(
                    "The image provider is rate limited",
                    public_message="The image provider is temporarily rate limited.",
                ) from exc
            except APIStatusError as exc:
                self._log_failure(exc)
                if exc.status_code in (401, 403):
                    raise VisualAssetError(
                        "OpenAI image authentication failed",
                        public_message="OpenAI illustration generation is not authorized. Check OPENAI_API_KEY.",
                    ) from exc
                if exc.status_code == 400:
                    try:
                        response = await self.client.images.generate(
                            model="gpt-image-1.5",
                            prompt=prompt,
                            n=1,
                            size=settings.openai_image_size,
                            quality=settings.openai_image_quality,
                            output_format="png",
                        )
                    except (RateLimitError, APIStatusError, OpenAIError) as fallback_error:
                        self._log_failure(fallback_error)
                        raise VisualAssetError(
                            "OpenAI image request remained invalid after fallback",
                            public_message="OpenAI could not generate this illustration with the configured image settings.",
                        ) from fallback_error
                else:
                    raise VisualAssetError(
                        "The image provider returned an API error",
                        public_message="The image provider returned an API error. Retry this scene.",
                    ) from exc
            except OpenAIError as exc:
                self._log_failure(exc)
                raise VisualAssetError("The image provider could not complete the request.") from exc

            if not response.data or not response.data[0].b64_json:
                raise VisualAssetError("The image provider returned no image data.")
            try:
                image_bytes = base64.b64decode(response.data[0].b64_json, validate=True)
            except (binascii.Error, ValueError) as exc:
                logger.warning("Image provider returned invalid base64 image data.")
                raise VisualAssetError("The image provider returned invalid image data.") from exc

            try:
                settings.visual_asset_dir.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(
                    dir=settings.visual_asset_dir,
                    prefix=f"{asset_id}-",
                    suffix=".tmp",
                    delete=False,
                ) as temporary:
                    temporary.write(image_bytes)
                    temporary_path = Path(temporary.name)
                os.replace(temporary_path, path)
            except OSError as exc:
                logger.warning("Generated image could not be saved; error_type=%s", type(exc).__name__)
                raise VisualAssetError("The generated image could not be saved.") from exc

        return self._asset(asset_id)

    @staticmethod
    def _image_prompt(scene: Scene) -> str:
        elements = ", ".join(
            f"{element.label} ({element.role})"
            for element in scene.elements
            if element.label.strip()
        )
        return (
            "Create one polished editorial illustration for an educational explainer. "
            "Illustrate the scene subject with relevant characters, environments, objects, "
            "or conceptual imagery. Use a clean, cohesive composition with a restrained "
            "color palette. Do not include text, letters, labels, numbers, logos, UI, or "
            "watermarks; editable labels and diagram connectors are overlaid separately. "
            f"Visual type: {scene.visualType}. Scene: {scene.title}. "
            f"Visual direction: {scene.visualPrompt}. Visible concepts: {elements or 'the scene subject'}."
        )

    @staticmethod
    def _asset(asset_id: str) -> VisualAsset:
        return VisualAsset(assetId=asset_id, url=f"/assets/{asset_id}.png")

    @staticmethod
    def _log_failure(error: Exception) -> None:
        logger.warning(
            "Image generation request failed; error_type=%s request_id=%s status_code=%s message=%s body=%s",
            type(error).__name__,
            getattr(error, "request_id", None),
            getattr(error, "status_code", None),
            str(error),
            getattr(error, "body", None),
        )
