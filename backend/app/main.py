from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app.core.config import settings
from app.api.storyboards import router

from contextlib import asynccontextmanager
import logging


@asynccontextmanager
async def lifespan(_app):
    try:  # repairs narration lengths saved from broken WAV headers; idempotent, free, never blocks startup
        from app.services.data_repair import repair_saved_data

        repair_saved_data()
    except Exception:
        logging.getLogger(__name__).warning("Saved-data repair skipped", exc_info=True)
    yield


app = FastAPI(title="ExplainMotion AI API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[settings.frontend_origin, "http://localhost:5173"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"], expose_headers=["Retry-After"])
app.include_router(router)
app.mount(
    "/assets",
    StaticFiles(directory=settings.visual_asset_dir, check_dir=False),
    name="visual-assets",
)
app.mount(
    "/audio",
    StaticFiles(directory=settings.narration_asset_dir, check_dir=False),
    name="narration-audio",
)

app.mount(
    "/videos",
    StaticFiles(directory=settings.video_asset_dir, check_dir=False),
    name="scene-videos",
)

app.mount(
    "/results",
    StaticFiles(directory=settings.results_dir, check_dir=False),
    name="results",
)

@app.get("/health")
async def health():
    return {"status": "ok", "provider": settings.ai_provider}
