import logging

from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, HTTPException, Response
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
    Outline,
    OutlineRequest,
    RegenerateNarrationRequest,
    RegenerateRequest,
    RegenerateVisualRequest,
    Scene,
    Storyboard,
)
from app.providers.speech import SpeechProviderError, UnsupportedSpeechVoice
from app.services import result_store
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

def _persist_new_storyboard(storyboard: Storyboard, request: GenerateRequest) -> None:
    """Save the generation as files: request, outline, storyboard and narration audio."""
    try:
        result_id = request.outline.resultId if request.outline else None
        try:
            result_store.result_dir(result_id) if result_id else None
        except result_store.ResultNotFound:
            result_id = None
        if not result_id:
            result_id = result_store.create_result(
                request.sourceText, request.audience, request.duration, storyboard.title
            )
            if request.outline:
                result_store.save_outline(result_id, request.outline.model_dump(mode="json"))
        storyboard.resultId = result_id
        for scene in storyboard.scenes:
            audio = scene.narrationAudio
            if audio and audio.generationStatus == "ready" and audio.assetId:
                result_store.copy_audio(
                    result_id, scene.id, settings.narration_asset_dir / f"{audio.assetId}.wav"
                )
        result_store.save_storyboard(result_id, storyboard.model_dump(mode="json"))
    except OSError:
        logger.warning("Could not write result files", exc_info=True)


@router.post("/storyboards/generate", response_model=Storyboard)
async def generate_storyboard(request: GenerateRequest):
    logger.info("Storyboard generation requested; provider=%s", settings.ai_provider)
    try:
        state = await ExplainMotionAgentOrchestrator(get_provider()).run(
            request.sourceText,
            request.audience,
            request.duration,
            outline=request.outline,
        )
        storyboard = state["storyboard"]
        _persist_new_storyboard(storyboard, request)
        return storyboard
    except OpenAIQuotaError as exc:
        logger.warning("Storyboard generation blocked by OpenAI quota limits")
        raise HTTPException(
            status_code=402,
            detail=str(exc) if "Gemini" in str(exc) else "OpenAI API quota is exhausted. Check the project's billing and usage limits.",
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
        logger.warning("Storyboard generation failed; error_type=%s", type(exc).__name__)
        raise HTTPException(
            status_code=502,
            detail="The AI could not write valid scenes this time. Please click Create my scenes again.",
        ) from exc


@router.post("/storyboards/outline", response_model=Outline)
async def generate_outline(request: OutlineRequest):
    provider = get_provider()
    if not hasattr(provider, "generate_outline"):
        raise HTTPException(
            status_code=503,
            detail="Scene plans need AI_PROVIDER=openai and OPENAI_API_KEY.",
        )
    try:
        outline = await provider.generate_outline(request.sourceText, request.audience, request.duration)
        outline.resultId = result_store.create_result(
            request.sourceText, request.audience, request.duration, outline.title
        )
        result_store.save_outline(outline.resultId, outline.model_dump(mode="json"))
        return outline
    except OpenAIQuotaError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(status_code=401, detail="The OpenAI API key was rejected.") from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(status_code=429, detail="The AI provider is temporarily rate limited.") from exc
    except OpenAIServiceError as exc:
        raise HTTPException(status_code=503, detail="OpenAI is temporarily unavailable. Retry shortly.") from exc
    except OpenAIProviderError as exc:
        raise HTTPException(status_code=502, detail="GPT could not plan the scenes.") from exc


@router.post("/storyboards/validate")
async def validate_storyboard(request: Storyboard):
    return validate_animation_storyboard(request)


@router.post("/storyboards/timeline")
async def storyboard_timeline(request: Storyboard):
    return build_master_timeline(request)


@router.post("/exports/render")
async def render_export(request: ExportRequest):
    try:
        content, media_type = await run_in_threadpool(
            ExportRenderer().render, request.storyboard, request.format
        )
    except ExportNotAvailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if request.storyboard.resultId:
        try:
            result_store.save_export(request.storyboard.resultId, f"explainmotion.{request.format}", content)
        except (OSError, result_store.ResultNotFound):
            logger.warning("Could not store export", exc_info=True)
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
            detail=str(exc) if "Gemini" in str(exc) else "OpenAI API quota is exhausted. Check the project's billing and usage limits.",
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
            detail=str(exc) if "Gemini" in str(exc) else "OpenAI API quota is exhausted. Check the project's billing and usage limits.",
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


def _result_exists(result_id: str) -> bool:
    try:
        result_store.result_dir(result_id)
        return True
    except result_store.ResultNotFound:
        return False


@router.get("/video/config")
async def video_config():
    """What a click on "Generate video" would call (video is never generated automatically)."""
    return {
        "model": settings.gemini_video_model,
        "resolution": settings.gemini_video_resolution,
        "draftResolution": "360p",
        "configured": bool(settings.gemini_api_key),
    }


# ---- Library of previous generations (file based) ----

@router.get("/results")
async def list_results():
    return result_store.list_results()


@router.get("/results/{result_id}")
async def get_result(result_id: str):
    try:
        return result_store.load_result(result_id)
    except result_store.ResultNotFound as exc:
        raise HTTPException(status_code=404, detail="Result not found") from exc


@router.put("/results/{result_id}/storyboard")
async def save_result_storyboard(result_id: str, storyboard: Storyboard):
    try:
        storyboard.resultId = result_id
        result_store.save_storyboard(result_id, storyboard.model_dump(mode="json"))
    except result_store.ResultNotFound as exc:
        raise HTTPException(status_code=404, detail="Result not found") from exc
    return {"saved": True}


@router.delete("/results/{result_id}")
async def delete_result(result_id: str):
    try:
        result_store.delete_result(result_id)
    except result_store.ResultNotFound as exc:
        raise HTTPException(status_code=404, detail="Result not found") from exc
    return {"deleted": True}


# ---- Scene-wise: production script (GPT) and per-scene AI video (paid Gemini, only on a confirmed click) ----

class SceneVideoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storyboard: Storyboard
    sceneId: str
    quality: Literal["draft", "final"] = "final"


class ScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storyboard: Storyboard


@router.post("/scenes/video/generate")
async def generate_scene_video(request: SceneVideoRequest):
    """Paid Gemini call: runs only because the user clicked Generate and confirmed."""
    from app.services.gemini_video_generator import GeminiVideoError
    from app.services.scene_video_service import SceneVideoService

    scene = next((s for s in request.storyboard.scenes if s.id == request.sceneId), None)
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found")
    try:
        rid = _ensure_result(request.storyboard)
        service = SceneVideoService()
        made = await service.generate_scene(request.storyboard, scene, request.quality)
    except OpenAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY or GEMINI_API_KEY is not configured.") from exc
    except OpenAIQuotaError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(status_code=401, detail="The OpenAI API key was rejected.") from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(status_code=429, detail="The AI provider is temporarily rate limited.") from exc
    except GeminiVideoError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except OpenAIProviderError as exc:
        raise HTTPException(status_code=502, detail="GPT could not write the scene video prompt.") from exc
    return {
        "sceneId": scene.id,
        "resultId": rid,
        "videoUrl": service.url_for(made["path"]),
        "quality": made["quality"],
        "presenterImageUrl": f"/results/{rid}/presenter.png" if made["reference"] else None,
        "speechMatch": made["speech"]["match"] if made["speech"] else None,
        "transcript": made["speech"]["transcript"] if made["speech"] else None,
    }


class SceneMergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sceneIds: list[str] = Field(min_length=1, max_length=100)


@router.post("/results/{result_id}/scene-videos/merge")
async def merge_scene_videos(result_id: str, request: SceneMergeRequest):
    """Free: join the scene videos generated one by one into a single video. No Gemini call is made."""
    from app.services.scene_video_service import join_scene_videos

    try:
        merged = await run_in_threadpool(join_scene_videos, result_id, request.sceneIds)
    except result_store.ResultNotFound as exc:
        raise HTTPException(status_code=404, detail="Result not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"resultId": result_id, **merged}


class SceneScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storyboard: Storyboard
    sceneId: str


@router.post("/scenes/script/generate")
async def generate_scene_script(request: SceneScriptRequest):
    """GPT writes the video production prompt for ONE scene and saves it with the lesson. No video is generated."""
    from app.providers.openai_json_llm import OpenAIJsonLLM
    from app.services.master_script import write_scene_script

    scene = next((s for s in request.storyboard.scenes if s.id == request.sceneId), None)
    if scene is None:
        raise HTTPException(status_code=404, detail="Scene not found")
    try:
        result_id = _ensure_result(request.storyboard)
        master = await write_scene_script(request.storyboard, scene, OpenAIJsonLLM())
    except OpenAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY is not configured.") from exc
    except OpenAIQuotaError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(status_code=401, detail="The OpenAI API key was rejected.") from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(status_code=429, detail="The AI provider is temporarily rate limited.") from exc
    except OpenAIServiceError as exc:
        raise HTTPException(status_code=503, detail="OpenAI is temporarily unavailable. Retry shortly.") from exc
    except OpenAIProviderError as exc:
        raise HTTPException(status_code=502, detail="GPT could not write the script for this scene.") from exc
    return {"resultId": result_id, "script": master}


@router.post("/results/{result_id}/script/generate")
async def generate_master_script_endpoint(result_id: str, request: ScriptRequest):
    from app.providers.openai_json_llm import OpenAIJsonLLM
    from app.services.master_script import generate_master_script, to_markdown

    try:
        result_store.result_dir(result_id)
    except result_store.ResultNotFound as exc:
        raise HTTPException(status_code=404, detail="Result not found") from exc
    try:
        script = await generate_master_script(request.storyboard, OpenAIJsonLLM())
    except OpenAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY is not configured.") from exc
    except OpenAIQuotaError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(status_code=401, detail="The OpenAI API key was rejected.") from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(status_code=429, detail="The AI provider is temporarily rate limited.") from exc
    except OpenAIServiceError as exc:
        raise HTTPException(status_code=503, detail="OpenAI is temporarily unavailable. Retry shortly.") from exc
    except OpenAIProviderError as exc:
        raise HTTPException(status_code=502, detail="GPT could not write the production script.") from exc
    data = script.model_dump(mode="json")
    result_store.save_script(result_id, data)
    result_store.save_script_markdown(result_id, to_markdown(script, request.storyboard.title))
    return data


@router.put("/results/{result_id}/script")
async def save_script_endpoint(result_id: str, script: dict):
    from app.services.master_script import MasterScript, to_markdown

    try:
        parsed = MasterScript.model_validate(script)
        result_store.save_script(result_id, parsed.model_dump(mode="json"))
        meta = result_store.load_result(result_id)["meta"]
        result_store.save_script_markdown(result_id, to_markdown(parsed, meta.get("title", "Video")))
    except result_store.ResultNotFound as exc:
        raise HTTPException(status_code=404, detail="Result not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid script") from exc
    return {"saved": True}


# ---- Single whole-topic animated video (any length from 10 s; made of parts of at most 15 s). GPT writes the script; Gemini only renders on click. ----

class FullScriptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storyboard: Storyboard
    totalSeconds: int = Field(default=30, ge=10, le=600)


class FullVideoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storyboard: Storyboard
    quality: Literal["draft", "final"] = "draft"


def _ensure_result(storyboard: Storyboard) -> str:
    """Every generated file must live in the Library: give an unsaved lesson a result folder first."""
    if not storyboard.resultId or not _result_exists(storyboard.resultId):
        storyboard.resultId = result_store.create_result(
            storyboard.description or storyboard.title, storyboard.targetAudience,
            storyboard.totalDuration, storyboard.title,
        )
        result_store.save_storyboard(storyboard.resultId, storyboard.model_dump(mode="json"))
    return storyboard.resultId


@router.post("/full-video/script")
async def generate_full_video_script(request: FullScriptRequest):
    from app.providers.openai_json_llm import OpenAIJsonLLM
    from app.services import full_video

    try:
        result_id = _ensure_result(request.storyboard)
        script = await full_video.generate_full_script(request.storyboard, request.totalSeconds, OpenAIJsonLLM())
    except OpenAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY is not configured.") from exc
    except OpenAIQuotaError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(status_code=401, detail="The OpenAI API key was rejected.") from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(status_code=429, detail="The AI provider is temporarily rate limited.") from exc
    except OpenAIServiceError as exc:
        raise HTTPException(status_code=503, detail="OpenAI is temporarily unavailable. Retry shortly.") from exc
    except OpenAIProviderError as exc:
        raise HTTPException(status_code=502, detail="GPT could not write the video script.") from exc
    result_store.save_full_script(result_id, script.model_dump(mode="json"), full_video.to_markdown(script))
    return {"resultId": result_id, "script": script.model_dump(mode="json")}


@router.put("/results/{result_id}/full-script")
async def save_full_script(result_id: str, script: dict):
    from app.services import full_video

    try:
        parsed = full_video.FullScript.model_validate(script)
        full_video.check_fits(parsed)
        result_store.save_full_script(result_id, parsed.model_dump(mode="json"), full_video.to_markdown(parsed))
    except result_store.ResultNotFound as exc:
        raise HTTPException(status_code=404, detail="Result not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return parsed.model_dump(mode="json")


@router.post("/full-video/generate")
async def generate_full_video_endpoint(request: FullVideoRequest):
    """Paid Gemini call(s): runs only because the user clicked Generate and confirmed."""
    from app.providers.openai_json_llm import OpenAIJsonLLM
    from app.services import full_video
    from app.services.gemini_video_generator import GeminiVideoError, GeminiVideoGenerator

    result_id = _ensure_result(request.storyboard)
    raw = result_store.load_full_script(result_id)
    if not raw:
        raise HTTPException(status_code=409, detail="Generate the video script first.")
    try:
        script = full_video.FullScript.model_validate(raw)
        client = None
        try:
            client = OpenAIJsonLLM().client  # reference image + speech check (GPT); both optional
        except OpenAIConfigurationError:
            pass
        manifest = await full_video.generate_full_video(result_id, script, client, GeminiVideoGenerator(), request.quality)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except GeminiVideoError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"resultId": result_id, **manifest}


class PresenterImageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Optional: draw from this text instead of the saved script (e.g. an unsaved edit).
    presenter: str | None = Field(default=None, max_length=900)
    setting: str | None = Field(default=None, max_length=900)


@router.post("/results/{result_id}/full-video/presenter-image")
async def redraw_full_video_presenter(result_id: str, request: PresenterImageRequest):
    """GPT image only (small cost, no Gemini call): draw a new character reference for the single video."""
    from types import SimpleNamespace

    from app.providers.openai_json_llm import OpenAIJsonLLM
    from app.services.presenter_image import ensure_presenter_image

    raw = result_store.load_full_script(result_id)
    if not raw:
        raise HTTPException(status_code=409, detail="Generate the video script first.")
    presenter = (request.presenter if request.presenter is not None else raw.get("presenter", "")).strip()
    setting = request.setting if request.setting is not None else raw.get("setting", "")
    if not presenter:
        raise HTTPException(status_code=422, detail="Describe the character first.")
    try:
        client = OpenAIJsonLLM().client
    except OpenAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    path = await ensure_presenter_image(
        SimpleNamespace(
            resultId=result_id, presenter=presenter, setting=setting,
            animated=True, image_name="full_video_presenter.png",
        ),
        client,
        force=True,
    )
    if path is None:
        raise HTTPException(status_code=502, detail="Could not draw the character. Try again.")
    return {"presenterImage": f"/results/{result_id}/full_video_presenter.png?v={int(path.stat().st_mtime)}"}


@router.post("/results/{result_id}/full-video/merge")
async def merge_full_video(result_id: str):
    """Free: join the separate parts of an already generated video into one file. No Gemini call is made."""
    from app.services import full_video

    try:
        manifest = await run_in_threadpool(full_video.join_existing, result_id)
    except result_store.ResultNotFound as exc:
        raise HTTPException(status_code=404, detail="Result not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"resultId": result_id, **manifest}


# ---- Quiz (GPT only) ----

class QuizRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storyboard: Storyboard
    count: int = Field(default=8, ge=5, le=10)


@router.post("/quiz/generate")
async def generate_quiz_endpoint(request: QuizRequest):
    from app.providers.openai_json_llm import OpenAIJsonLLM
    from app.services import quiz as quiz_service

    try:
        result_id = _ensure_result(request.storyboard)
        quiz = await quiz_service.generate_quiz(request.storyboard, request.count, OpenAIJsonLLM())
    except OpenAIConfigurationError as exc:
        raise HTTPException(status_code=503, detail="OPENAI_API_KEY is not configured.") from exc
    except OpenAIQuotaError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    except OpenAIAuthenticationError as exc:
        raise HTTPException(status_code=401, detail="The OpenAI API key was rejected.") from exc
    except OpenAIRateLimitError as exc:
        raise HTTPException(status_code=429, detail="The AI provider is temporarily rate limited.") from exc
    except OpenAIServiceError as exc:
        raise HTTPException(status_code=503, detail="OpenAI is temporarily unavailable. Retry shortly.") from exc
    except OpenAIProviderError as exc:
        raise HTTPException(status_code=502, detail="GPT could not write the quiz.") from exc
    data = quiz.model_dump(mode="json")
    result_store.save_quiz(result_id, data)
    return {"resultId": result_id, "quiz": data}
