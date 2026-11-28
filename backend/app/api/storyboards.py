import hashlib
import logging
import os
import re
import tempfile

from pathlib import Path
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from app.core.config import settings
from app.providers.openai_llm import (
    OpenAIAuthenticationError,
    OpenAIConfigurationError,
    OpenAIProviderError,
    OpenAIQuotaError,
    OpenAIRateLimitError,
    OpenAIServiceError,
)
from app.schemas.storyboard import (
    GenerateRequest,
    RegenerateNarrationRequest,
    RegenerateRequest,
    RegenerateVisualRequest,
    Scene,
    Storyboard,
)
from app.providers.speech import SpeechProviderError, UnsupportedSpeechVoice
from app.services.provider_factory import get_provider
from app.services.animation_timeline import (
    build_master_timeline,
    validate_animation_storyboard,
)
from app.services.export_renderer import ExportNotAvailableError, ExportRenderer
from app.services.agent_orchestrator import ExplainMotionAgentOrchestrator

router = APIRouter(prefix="/api", tags=["storyboards"])
logger = logging.getLogger(__name__)


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storyboard: Storyboard
    format: Literal["mp4", "gif"] = "mp4"


class ElementAssetUploadResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assetId: str
    url: str
    contentType: Literal["image/png", "image/jpeg", "image/webp"]


@router.post("/storyboards/generate", response_model=Storyboard)
async def generate_storyboard(request: GenerateRequest):
    logger.info("Storyboard generation requested; provider=%s", settings.ai_provider)
    try:
        state = await ExplainMotionAgentOrchestrator(get_provider()).run(
            request.sourceText,
            request.audience,
            request.duration,
        )
        return state["storyboard"]
    except OpenAIQuotaError as exc:
        logger.warning("Storyboard generation blocked by OpenAI quota limits")
        raise HTTPException(
            status_code=402,
            detail="The AI provider quota is exhausted. Check the provider project's billing and usage limits.",
        ) from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="The AI provider is temporarily rate limited.",
            headers={"Retry-After": exc.retry_after} if exc.retry_after else None,
        ) from exc
    except OpenAIConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="The selected AI provider is not configured. Check its API key setting.",
        ) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail="The configured AI provider API key was rejected.",
        ) from exc
    except OpenAIServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail="The AI provider is temporarily unavailable. Retry in a few seconds.",
        ) from exc
    except OpenAIProviderError as exc:
        logger.warning("Storyboard generation failed; error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="The AI provider could not generate a valid storyboard.",
        ) from exc


@router.post("/storyboards/validate")
async def validate_storyboard(request: Storyboard):
    return validate_animation_storyboard(request)


@router.post("/storyboards/timeline")
async def storyboard_timeline(request: Storyboard):
    return build_master_timeline(request)


@router.post("/assets/elements", response_model=ElementAssetUploadResponse)
async def upload_element_asset(request: Request):
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    image_formats = {
        "image/png": (".png", b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": (".jpg", b"\xff\xd8\xff"),
        "image/webp": (".webp", None),
    }
    image_format = image_formats.get(content_type)
    if image_format is None:
        raise HTTPException(status_code=415, detail="Upload a PNG, JPEG, or WebP image.")

    body = bytearray()
    max_bytes = 5 * 1024 * 1024
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > max_bytes:
            raise HTTPException(status_code=413, detail="Image uploads are limited to 5 MB.")

    data = bytes(body)
    extension, signature = image_format
    valid_image = (
        data.startswith(signature)
        if signature is not None
        else len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    )
    if not valid_image:
        raise HTTPException(status_code=415, detail="The uploaded file does not match its image type.")

    digest = hashlib.sha256(data).hexdigest()[:32]
    asset_id = f"element_{digest}"
    filename = f"{asset_id}{extension}"
    asset_path = settings.visual_asset_dir / filename
    settings.visual_asset_dir.mkdir(parents=True, exist_ok=True)
    if not asset_path.exists():
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=settings.visual_asset_dir,
                prefix=f"{asset_id}_",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = Path(temporary_file.name)
                temporary_file.write(data)
            os.replace(temporary_path, asset_path)
        finally:
            if temporary_path and temporary_path.exists():
                temporary_path.unlink()

    return ElementAssetUploadResponse(
        assetId=asset_id,
        url=f"/assets/{filename}",
        contentType=content_type,
    )


@router.post("/exports/render")
async def render_export(request: ExportRequest):
    try:
        content, media_type = ExportRenderer().render(request.storyboard, request.format)
    except ExportNotAvailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="explainmotion.{request.format}"'
        },
    )

@router.post("/scenes/regenerate", response_model=Scene)
async def regenerate_scene(request: RegenerateRequest):
    scene = next((s for s in request.storyboard.scenes if s.id == request.sceneId), None)
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found")
    logger.info("Scene regeneration requested; provider=%s", settings.ai_provider)
    try:
        return await get_provider().regenerate(request.sourceText, scene, request.mode, request.instruction)
    except OpenAIQuotaError as exc:
        logger.warning("Scene regeneration blocked by OpenAI quota limits")
        raise HTTPException(
            status_code=402,
            detail="OpenAI API quota is exhausted. Check the project's billing and usage limits.",
        ) from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="The OpenAI provider is temporarily rate limited.",
            headers={"Retry-After": exc.retry_after} if exc.retry_after else None,
        ) from exc
    except OpenAIConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="The OpenAI provider is not configured.",
        ) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail="The OpenAI API key was rejected. Rotate or replace the configured key.",
        ) from exc
    except OpenAIServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail="OpenAI is temporarily unavailable. Retry in a few seconds.",
        ) from exc
    except OpenAIProviderError as exc:
        logger.warning("Scene regeneration failed; error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="The AI provider could not regenerate a valid scene.",
        ) from exc


@router.post("/scenes/visual/regenerate", response_model=Scene)
async def regenerate_scene_visual(request: RegenerateVisualRequest):
    logger.info(
        "Scene illustration regeneration requested; provider=%s",
        settings.ai_provider,
    )
    try:
        return await get_provider().regenerate_visual(request.scene)
    except OpenAIQuotaError as exc:
        logger.warning("Scene illustration regeneration blocked by OpenAI quota limits")
        raise HTTPException(
            status_code=402,
            detail="OpenAI API quota is exhausted. Check the project's billing and usage limits.",
        ) from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail="The OpenAI provider is temporarily rate limited.",
            headers={"Retry-After": exc.retry_after} if exc.retry_after else None,
        ) from exc
    except OpenAIConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="The OpenAI provider is not configured.",
        ) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail="The OpenAI API key was rejected. Rotate or replace the configured key.",
        ) from exc
    except OpenAIServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail="OpenAI is temporarily unavailable. Retry in a few seconds.",
        ) from exc
    except OpenAIProviderError as exc:
        logger.warning(
            "Scene illustration regeneration failed; error_type=%s",
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=502,
            detail="The AI provider could not regenerate the illustration.",
        ) from exc


@router.get("/narration/voices")
async def narration_voice_options():
    try:
        return get_provider().narration_voice_options()
    except OpenAIConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="The OpenAI provider is not configured.",
        ) from exc
    except SpeechProviderError as exc:
        raise HTTPException(status_code=503, detail=exc.public_message) from exc


@router.post("/scenes/narration/regenerate", response_model=Scene)
async def regenerate_scene_narration(request: RegenerateNarrationRequest):
    logger.info(
        "Scene narration regeneration requested; scene_id=%s voice_id=%s",
        request.scene.id,
        request.voiceId,
    )
    try:
        return await get_provider().regenerate_narration(
            request.scene,
            request.voiceId,
        )
    except UnsupportedSpeechVoice as exc:
        raise HTTPException(
            status_code=422,
            detail="The selected voice is not supported by the configured speech model.",
        ) from exc
    except OpenAIConfigurationError as exc:
        raise HTTPException(
            status_code=503,
            detail="The OpenAI provider is not configured.",
        ) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail="The OpenAI API key was rejected. Rotate or replace the configured key.",
        ) from exc
    except OpenAIServiceError as exc:
        raise HTTPException(
            status_code=503,
            detail="OpenAI is temporarily unavailable. Retry in a few seconds.",
        ) from exc
