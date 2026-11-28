from app.core.config import settings
from app.providers.demo_provider import DemoProvider
from app.services.storyboard_generator import StoryboardGenerator

def get_provider():
    if settings.ai_provider == "demo":
        return DemoProvider()
    if settings.ai_provider in ("openai", "openai_compatible"):
        if not settings.llm_api_key:
            return DemoProvider()
        return StoryboardGenerator()
    raise ValueError(f"Unsupported AI_PROVIDER: {settings.ai_provider}")
