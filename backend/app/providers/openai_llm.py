import logging
from collections.abc import Mapping
from typing import TypeVar, cast

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    OpenAIError,
    RateLimitError,
)
from pydantic import BaseModel, ValidationError

from app.core.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
_QUOTA_ERROR_CODES = {"insufficient_quota", "billing_hard_limit_reached"}


def get_openai_error_code(error: OpenAIError) -> str | None:
    body = error.body
    if not isinstance(body, Mapping):
        return None
    detail = body.get("error", body)
    if not isinstance(detail, Mapping):
        return None
    code = detail.get("code")
    return code if isinstance(code, str) else None


class OpenAIProviderError(RuntimeError):
    pass


class OpenAIConfigurationError(OpenAIProviderError):
    pass


class OpenAIRateLimitError(OpenAIProviderError):
    def __init__(self, message: str, retry_after: str | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class OpenAIQuotaError(OpenAIProviderError):
    pass


class OpenAIResponseError(OpenAIProviderError):
    pass


class OpenAIServiceError(OpenAIProviderError):
    pass


class OpenAILLM:
    def __init__(self, client: AsyncOpenAI | None = None):
        if client is None and not settings.llm_api_key:
            raise OpenAIConfigurationError(
                "Set OPENAI_API_KEY to use the OpenAI provider."
            )
        self.client = client or AsyncOpenAI(
            api_key=settings.llm_api_key,
            base_url=settings.llm_base_url,
            timeout=settings.openai_timeout_seconds,
            max_retries=settings.openai_max_retries,
        )

    async def generate_structured(
        self,
        *,
        instructions: str,
        input_text: str,
        output_model: type[T],
    ) -> T:
        logger.info(
            "OpenAI structured request started; model=%s schema=%s",
            settings.llm_model,
            output_model.__name__,
        )
        try:
            response = await self.client.responses.parse(
                model=settings.llm_model,
                instructions=instructions,
                input=input_text,
                text_format=output_model,
                store=False,
            )
        except RateLimitError as exc:
            error_code = get_openai_error_code(exc)
            request_id = getattr(exc, "request_id", None)
            if error_code in _QUOTA_ERROR_CODES:
                logger.warning(
                    "OpenAI project quota unavailable; error_code=%s request_id=%s",
                    error_code,
                    request_id,
                )
                raise OpenAIQuotaError(
                    "OpenAI API quota is exhausted. Check the project's billing and usage limits."
                ) from exc
            retry_after = exc.response.headers.get("retry-after")
            logger.warning(
                "OpenAI request rate limited; error_code=%s retry_after=%s request_id=%s",
                error_code,
                retry_after,
                request_id,
            )
            raise OpenAIRateLimitError(
                "The OpenAI provider is temporarily rate limited.",
                retry_after=retry_after,
            ) from exc
        except (APITimeoutError, APIConnectionError, APIStatusError) as exc:
            self._log_failure(exc)
            raise OpenAIServiceError(
                "The OpenAI provider could not complete the request."
            ) from exc
        except (OpenAIError, ValidationError) as exc:
            self._log_failure(exc)
            raise OpenAIResponseError(
                "The OpenAI provider returned an invalid structured response."
            ) from exc

        parsed = response.output_parsed
        if not isinstance(parsed, output_model):
            logger.warning(
                "OpenAI structured response contained no parsed output; schema=%s",
                output_model.__name__,
            )
            raise OpenAIResponseError(
                "The OpenAI provider returned no valid structured output."
            )
        return cast(T, parsed)

    @staticmethod
    def _log_failure(error: Exception) -> None:
        logger.warning(
            "OpenAI request failed; error_type=%s request_id=%s",
            type(error).__name__,
            getattr(error, "request_id", None),
        )
