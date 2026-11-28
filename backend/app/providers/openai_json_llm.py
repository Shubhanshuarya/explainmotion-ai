import json
import logging
from typing import TypeVar

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.providers.openai_llm import (
    OpenAIAuthenticationError,
    OpenAIConfigurationError,
    OpenAIInvalidStructuredOutputError,
    OpenAIQuotaError,
    OpenAIRateLimitError,
    OpenAIResponseError,
    OpenAIServiceError,
    get_openai_error_code,
)

logger = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)
_QUOTA_CODES = {"insufficient_quota", "billing_hard_limit_reached"}


class OpenAIJsonLLM:
    """GPT-backed structured output via JSON mode (schema in the prompt, validated with pydantic).

    Used for all text/script generation: lesson outline, scene content, narration and
    video prompts. Works with any OpenAI-compatible chat model.
    """

    def __init__(self, client: AsyncOpenAI | None = None):
        if client is None and not settings.llm_api_key:
            raise OpenAIConfigurationError("Set OPENAI_API_KEY to use the OpenAI provider.")
        self.client = client or AsyncOpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.openai_timeout_seconds,
            max_retries=settings.openai_max_retries,
        )

    async def generate_structured(self, *, instructions: str, input_text: str, output_model: type[T]) -> T:
        schema = json.dumps(output_model.model_json_schema(), ensure_ascii=False)
        system = (
            f"{instructions}\n\nReturn ONLY a JSON object that validates against this JSON Schema "
            f"(no markdown, no commentary). Include every required field:\n{schema}"
        )
        last_error: Exception | None = None
        for attempt in range(2):
            prompt = input_text
            if last_error is not None:
                prompt += f"\n\nYour previous output was invalid: {str(last_error)[:1500]}\nFix it and return valid JSON."
            text = await self._call(system, prompt)
            try:
                return output_model.model_validate_json(text)
            except (ValidationError, json.JSONDecodeError) as exc:
                last_error = exc
                logger.warning("GPT structured output invalid; schema=%s attempt=%s", output_model.__name__, attempt + 1)
        raise OpenAIInvalidStructuredOutputError(
            "GPT returned an invalid structured response after retry."
        ) from last_error

    async def _call(self, system: str, prompt: str) -> str:
        try:
            response = await self.client.chat.completions.create(
                model=settings.llm_model,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
            )
        except RateLimitError as exc:
            if get_openai_error_code(exc) in _QUOTA_CODES:
                raise OpenAIQuotaError(
                    "OpenAI API quota is exhausted. Check the project's billing and usage limits."
                ) from exc
            raise OpenAIRateLimitError(
                "The OpenAI provider is temporarily rate limited.",
                retry_after=exc.response.headers.get("retry-after"),
            ) from exc
        except APIStatusError as exc:
            if exc.status_code in (401, 403):
                raise OpenAIAuthenticationError("The OpenAI API key was rejected.") from exc
            if exc.status_code in (400, 404, 422):
                raise OpenAIResponseError("OpenAI rejected the request (check OPENAI_MODEL).") from exc
            raise OpenAIServiceError("OpenAI is temporarily unavailable.") from exc
        except (APITimeoutError, APIConnectionError) as exc:
            raise OpenAIServiceError("The OpenAI provider could not complete the request.") from exc
        content = response.choices[0].message.content if response.choices else None
        if not content:
            raise OpenAIInvalidStructuredOutputError("GPT returned no content.")
        return content
