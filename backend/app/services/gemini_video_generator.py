import base64
import logging
import shutil
import time
from pathlib import Path

import httpx

from app.core.config import settings
from app.schemas.storyboard import Scene, Storyboard

logger = logging.getLogger(__name__)


class GeminiVideoError(RuntimeError):
    """Raised when Gemini video generation or assembly fails."""


class GeminiVideoGenerator:
    """Generates one clip per scene with the Gemini API and joins them into an MP4."""

    def __init__(self, ffmpeg: str | None = None):
        self.ffmpeg = ffmpeg or shutil.which("ffmpeg")

    @staticmethod
    def build_prompt(storyboard: Storyboard, scene: Scene) -> str:
        return (
            f"Cinematic explainer video clip for the video \"{storyboard.title}\". "
            f"Scene: {scene.title}. Visual description: {scene.visualPrompt} "
            f"The clip illustrates this narration: {scene.narration} "
            "Clean, modern, well-lit look. No on-screen text or watermarks."
        )

    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"}

    def _generate_clip(
        self,
        client: httpx.Client,
        storyboard: Storyboard,
        scene: Scene,
        dest: Path,
        prompt: str | None = None,
        seconds: int | None = None,
        reference_images: list[Path] | None = None,
        resolution: str | None = None,
        return_id: bool = False,
    ):
        """Render one clip with the Gemini Omni video model (Interactions API)."""
        if not settings.gemini_api_key:
            raise GeminiVideoError("GEMINI_API_KEY is not configured.")
        text = prompt or self.build_prompt(storyboard, scene)
        body = {
            "model": settings.gemini_video_model,
            # With reference images the input is a list of parts (images first, then the text prompt).
            "input": self._input(text, reference_images),
            "response_format": {
                "type": "video",
                "duration": f"{max(3, min(15, int(seconds or scene.duration)))}s",
                "aspect_ratio": settings.gemini_video_aspect_ratio,
                "resolution": resolution or settings.gemini_video_resolution,
            },
        }
        interaction_id = self._run(client, body, scene, dest)
        return (dest, interaction_id) if return_id else dest

    @staticmethod
    def _input(text: str, reference_images: list[Path] | None):
        images = [
            {"type": "image", "data": base64.b64encode(path.read_bytes()).decode(), "mime_type": "image/png"}
            for path in (reference_images or [])[:6]
        ]
        return [*images, {"type": "text", "text": text}] if images else text

    def _run(self, client: httpx.Client, body: dict, scene, dest: Path) -> str | None:
        base = settings.gemini_api_base_url.rstrip("/")
        response = client.post(
            f"{base}/interactions", headers=self._headers(), json=body,
            timeout=settings.gemini_video_timeout_seconds,
        )
        self._raise_for_status(response, scene)
        data = response.json()

        deadline = time.monotonic() + settings.gemini_video_timeout_seconds
        while data.get("status") in ("in_progress", "queued") and not self._extract_video_b64(data):
            if time.monotonic() > deadline:
                raise GeminiVideoError(f"Gemini timed out generating '{scene.title}'.")
            time.sleep(settings.gemini_video_poll_seconds)
            poll = client.get(f"{base}/interactions/{data.get('id')}", headers=self._headers())
            self._raise_for_status(poll, scene)
            data = poll.json()

        encoded = self._extract_video_b64(data)
        if encoded:
            dest.write_bytes(base64.b64decode(encoded))
            return data.get("id")
        uri = self._extract_video_uri(data)
        if uri:  # large clips may be delivered by URI instead of inline data
            with client.stream("GET", uri, headers={"x-goog-api-key": settings.gemini_api_key}) as video:
                self._raise_for_status(video, scene)
                with dest.open("wb") as handle:
                    for chunk in video.iter_bytes():
                        handle.write(chunk)
            return data.get("id")
        logger.warning("Gemini returned no video; status=%s keys=%s", data.get("status"), list(data))
        raise GeminiVideoError(
            f"Gemini returned no video for '{scene.title}' (it may have been blocked by safety filters)."
        )

    @staticmethod
    def _extract_video_uri(interaction: dict) -> str | None:
        for step in interaction.get("steps") or []:
            for part in step.get("content") or []:
                if part.get("type") == "video" and part.get("uri"):
                    return part["uri"]
        return None

    @staticmethod
    def _extract_video_b64(interaction: dict) -> str | None:
        for step in interaction.get("steps") or []:
            if step.get("type") != "model_output":
                continue
            for part in step.get("content") or []:
                if part.get("type") == "video" and part.get("data"):
                    return part["data"]
        return None

    @staticmethod
    def _raise_for_status(response: httpx.Response, scene: Scene) -> None:
        if response.status_code < 400:
            return
        if response.status_code in (401, 403):
            raise GeminiVideoError("The Gemini API key was rejected or lacks access to the video model.")
        if response.status_code == 429:
            raise GeminiVideoError("Gemini is rate limited or out of quota. Retry later.")
        logger.warning("Gemini request failed; status=%s scene=%s", response.status_code, scene.id)
        raise GeminiVideoError(f"Gemini request failed for scene '{scene.title}' (HTTP {response.status_code}).")
