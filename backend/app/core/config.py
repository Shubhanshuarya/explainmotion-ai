from typing import Literal
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    ai_provider: Literal["demo", "openai", "openai_compatible", "gemini"] = "demo"
    llm_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("OPENAI_API_KEY", "LLM_API_KEY"),
    )
    llm_base_url: str = Field(
        default="https://api.openai.com/v1",
        validation_alias=AliasChoices("OPENAI_BASE_URL", "LLM_BASE_URL"),
    )
    llm_model: str = Field(
        default="gpt-4o-mini",
        validation_alias=AliasChoices("OPENAI_MODEL", "LLM_MODEL"),
    )
    gemini_api_key: str = Field(default="", validation_alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-3.8-flash", validation_alias="GEMINI_MODEL")
    gemini_motion_model: str = Field(default="gemini-3.5-flash-lite", validation_alias="GEMINI_MOTION_MODEL")
    gemini_video_model: str = Field(default="gemini-omni-1.2-flash", validation_alias="GEMINI_VIDEO_MODEL")
    gemini_thinking_level: Literal["low", "medium", "high"] = Field(default="low", validation_alias="GEMINI_THINKING_LEVEL")
    gemini_motion_thinking_level: Literal["minimal", "low", "medium", "high"] = Field(default="minimal", validation_alias="GEMINI_MOTION_THINKING_LEVEL")
    gemini_timeout_seconds: float = Field(default=180, ge=1, le=600, validation_alias="GEMINI_TIMEOUT_SECONDS")
    openai_timeout_seconds: float = Field(
        default=60, ge=1, le=300, validation_alias="OPENAI_TIMEOUT_SECONDS"
    )
    openai_max_retries: int = Field(
        default=2, ge=0, le=5, validation_alias="OPENAI_MAX_RETRIES"
    )
    openai_image_model: str = Field(
        default="gpt-image-2.6-sunburst",
        validation_alias="OPENAI_IMAGE_MODEL",
    )
    openai_image_quality: Literal["low", "medium", "high", "auto"] = Field(
        default="low",
        validation_alias="OPENAI_IMAGE_QUALITY",
    )
    openai_image_size: Literal["1024x1024", "1536x1024", "1024x1536", "auto"] = Field(
        default="1024x1024",
        validation_alias="OPENAI_IMAGE_SIZE",
    )
    openai_speech_model: str = Field(
        default="gpt-4o-mini-tts",
        validation_alias="OPENAI_SPEECH_MODEL",
    )
    openai_speech_voice: str = Field(
        default="marin",
        validation_alias="OPENAI_SPEECH_VOICE",
    )
    narration_asset_dir: Path = Field(
        default=Path("generated_audio"),
        validation_alias="NARRATION_ASSET_DIR",
    )
    visual_asset_dir: Path = Field(
        default=Path("generated_assets"),
        validation_alias="VISUAL_ASSET_DIR",
    )
    frontend_origin: str = "http://localhost:5173"
    alignment_provider: Literal["estimated", "whisperx"] = Field(
        default="estimated",
        validation_alias="ALIGNMENT_PROVIDER",
    )
    whisperx_model: str = Field(
        default="small",
        validation_alias="WHISPERX_MODEL",
    )
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

settings = Settings()
