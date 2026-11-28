from app.core.config import settings
from app.providers.demo_provider import DemoProvider
from app.services.storyboard_generator import StoryboardGenerator
from app.providers.gemini import GeminiProvider
from app.providers.openai_llm import OpenAIConfigurationError

def get_provider():
    if settings.ai_provider == "demo":
        return DemoProvider()
    if settings.ai_provider in ("openai", "openai_compatible"):
        if not settings.llm_api_key:
            return DemoProvider()
        return StoryboardGenerator()
    if settings.ai_provider == "gemini":
        if not settings.gemini_api_key:
            raise OpenAIConfigurationError("Set GEMINI_API_KEY to use the Gemini provider.")
        return GeminiProvider()
    raise ValueError(f"Unsupported AI_PROVIDER: {settings.ai_provider}")
