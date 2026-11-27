import logging

from openai import AsyncOpenAI, OpenAIError, RateLimitError

from app.core.config import settings
from app.providers.openai_llm import get_openai_error_code
from app.providers.speech import SpeechConfigurationError, SpeechProvider, SpeechProviderError

logger = logging.getLogger(__name__)

_GPT_4O_MINI_TTS_MODELS = {
    "gpt-4o-mini-tts",
    "gpt-4o-mini-tts-2025-03-20",
    "gpt-4o-mini-tts-2025-12-15",
}
_TTS_1_MODELS = {"tts-1", "tts-1-hd"}
_GPT_4O_MINI_TTS_VOICES = (
    "alloy",
    "ash",
    "ballad",
    "coral",
    "echo",
    "fable",
    "nova",
    "onyx",
    "sage",
    "shimmer",
    "verse",
    "marin",
    "cedar",
)
_TTS_1_VOICES = (
    "alloy",
    "ash",
    "coral",
    "echo",
    "fable",
    "onyx",
    "nova",
    "sage",
    "shimmer",
)


class OpenAISpeechProvider(SpeechProvider):
    def __init__(self, client: AsyncOpenAI):
        self.client = client

    def available_voices(self) -> list[tuple[str, str]]:
        model = settings.openai_speech_model
        if model in _GPT_4O_MINI_TTS_MODELS:
            voices = _GPT_4O_MINI_TTS_VOICES
        elif model in _TTS_1_MODELS:
            voices = _TTS_1_VOICES
        else:
            raise SpeechConfigurationError(
                f"Unsupported Speech API model: {model}",
                public_message="The configured speech model is not supported by the Speech API.",
            )
        return [(voice, voice.title()) for voice in voices]

    async def synthesize(self, text: str, voice_id: str) -> bytes:
        try:
            response = await self.client.audio.speech.create(
                model=settings.openai_speech_model,
                voice=voice_id,
                input=text,
                response_format="wav",
            )
            audio_bytes = await response.aread()
        except RateLimitError as exc:
            error_code = get_openai_error_code(exc)
            self._log_failure(exc)
            if error_code in {"insufficient_quota", "billing_hard_limit_reached"}:
                raise SpeechProviderError(
                    "OpenAI speech quota is exhausted",
                    public_message=(
                        "OpenAI speech quota is exhausted. Check the project's billing and usage limits."
                    ),
                ) from exc
            raise SpeechProviderError(
                "OpenAI speech is temporarily rate limited",
                public_message="OpenAI speech is temporarily rate limited. Try again shortly.",
            ) from exc
        except OpenAIError as exc:
            self._log_failure(exc)
            raise SpeechProviderError(
                "OpenAI speech generation failed",
                public_message="OpenAI could not generate narration audio. Retry this scene.",
            ) from exc

        if not audio_bytes:
            raise SpeechProviderError(
                "OpenAI returned an empty speech response",
                public_message="OpenAI returned no narration audio. Retry this scene.",
            )
        return audio_bytes

    @staticmethod
    def _log_failure(error: OpenAIError) -> None:
        logger.warning(
            "OpenAI speech request failed; error_type=%s request_id=%s",
            type(error).__name__,
            getattr(error, "request_id", None),
        )
