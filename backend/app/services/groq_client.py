import re
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

import groq
from groq import AsyncGroq
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings

TModel = TypeVar("TModel", bound=BaseModel)

_DISALLOWED_FALLBACK_TERMS = (
    "quota",
    "billing",
    "credit",
    "insufficient",
    "budget",
    "limit exceeded",
    "tokens per day",
    "tpd",
    "provider",
    "outage",
    "maintenance",
    "unauthorized",
    "forbidden",
    "api key",
    "invalid_api_key",
)

_SECRET_PATTERN = re.compile(
    r"(tvly-[A-Za-z0-9_-]+|gsk_[A-Za-z0-9_-]+|Bearer\s+[A-Za-z0-9._-]+)"
)


# Structured agent calls use gpt-oss reasoning models. Reasoning tokens are
# billed against max_completion_tokens, so default (medium) effort can exhaust
# the budget before the JSON document is finished. "low" keeps it bounded.
STRUCTURED_REASONING_EFFORT = "low"
_REASONING_EFFORT_MODEL_PREFIX = "openai/gpt-oss"

# One bounded retry for the specific "output truncated" 400, on the primary
# model only. The retry limit is doubled but never exceeds this ceiling.
TRUNCATION_RETRY_TOKEN_CAP = 4096
_TRUNCATION_MARKER = "max completion tokens reached"


def _sanitize_error_text(text: str) -> str:
    cleaned = _SECRET_PATTERN.sub("[REDACTED]", text)
    return cleaned.strip()[:400]


def _extract_error_text(exc: Exception) -> str:
    parts = [str(exc)]
    body = getattr(exc, "body", None)
    if body is not None:
        parts.append(str(body))
    return _sanitize_error_text(" ".join(parts))


def is_output_truncation_error(exc: Exception) -> bool:
    """True for Groq's HTTP 400 raised when generation hit max_completion_tokens
    before a complete schema-valid document existed."""
    if not isinstance(exc, groq.APIStatusError):
        return False
    if getattr(exc, "status_code", None) != 400:
        return False
    haystack = f"{exc} {getattr(exc, 'body', None) or ''}".lower()
    return _TRUNCATION_MARKER in haystack


def _supports_reasoning_effort(model: str) -> bool:
    return model.startswith(_REASONING_EFFORT_MODEL_PREFIX)


def is_fallback_eligible(exc: Exception) -> bool:
    """Allow fallback only for timeouts or transient model-specific 5xx errors."""
    if is_output_truncation_error(exc):
        # A different model will not fix a token-budget problem.
        return False
    if isinstance(exc, (groq.APITimeoutError, TimeoutError)):
        return True

    if isinstance(
        exc,
        (
            groq.APIConnectionError,
            groq.AuthenticationError,
            groq.PermissionDeniedError,
            groq.RateLimitError,
        ),
    ):
        return False

    if isinstance(exc, groq.APIStatusError):
        status_code = getattr(exc, "status_code", None)
        if status_code not in (500, 502, 503, 504):
            return False
        lowered = _extract_error_text(exc).lower()
        return not any(term in lowered for term in _DISALLOWED_FALLBACK_TERMS)

    return False


class ModelExecutionError(Exception):
    def __init__(
        self,
        *,
        error_code: str,
        message: str,
        http_status: int = 502,
        model_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.message = _sanitize_error_text(message)
        self.http_status = http_status
        self.model_id = model_id


@dataclass(frozen=True)
class StructuredCompletionResult(Generic[TModel]):
    parsed: TModel
    raw_content: str
    model_id: str
    prompt_tokens: int | None
    completion_tokens: int | None
    cached_tokens: int | None
    used_fallback: bool


class GroqService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._client: AsyncGroq | None = None

    def _get_client(self) -> AsyncGroq:
        if not self.settings.groq_api_key:
            raise RuntimeError(
                "GROQ_API_KEY is missing. Add it to backend/.env."
            )

        if self._client is None:
            self._client = AsyncGroq(
                api_key=self.settings.groq_api_key,
                timeout=60.0,
                max_retries=0,
            )

        return self._client

    async def complete_structured(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict[str, Any],
        max_completion_tokens: int,
    ):
        client = self._get_client()

        extra: dict[str, Any] = {}
        if _supports_reasoning_effort(model):
            extra["reasoning_effort"] = STRUCTURED_REASONING_EFFORT

        return await client.chat.completions.create(
            model=model,
            messages=messages,
            max_completion_tokens=max_completion_tokens,
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            },
            **extra,
        )

    async def _complete_primary_with_truncation_retry(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        schema_name: str,
        schema: dict[str, Any],
        max_completion_tokens: int,
    ):
        try:
            return await self.complete_structured(
                model=model,
                messages=messages,
                schema_name=schema_name,
                schema=schema,
                max_completion_tokens=max_completion_tokens,
            )
        except Exception as exc:
            retry_tokens = min(max_completion_tokens * 2, TRUNCATION_RETRY_TOKEN_CAP)
            if not is_output_truncation_error(exc) or retry_tokens <= max_completion_tokens:
                raise
        # Exactly one retry; a second failure propagates to the caller.
        return await self.complete_structured(
            model=model,
            messages=messages,
            schema_name=schema_name,
            schema=schema,
            max_completion_tokens=retry_tokens,
        )

    async def run_structured(
        self,
        *,
        messages: list[dict[str, str]],
        response_model: type[TModel],
        schema_name: str,
        max_completion_tokens: int = 1600,
    ) -> StructuredCompletionResult[TModel]:
        primary_model = self.settings.primary_model
        fallback_model = self.settings.fallback_model
        schema = response_model.model_json_schema()

        used_fallback = False
        attempted_model = primary_model

        try:
            response = await self._complete_primary_with_truncation_retry(
                model=primary_model,
                messages=messages,
                schema_name=schema_name,
                schema=schema,
                max_completion_tokens=max_completion_tokens,
            )
        except Exception as exc:
            if (
                fallback_model
                and fallback_model != primary_model
                and is_fallback_eligible(exc)
            ):
                used_fallback = True
                attempted_model = fallback_model
                try:
                    response = await self.complete_structured(
                        model=fallback_model,
                        messages=messages,
                        schema_name=schema_name,
                        schema=schema,
                        max_completion_tokens=max_completion_tokens,
                    )
                except Exception as fallback_exc:
                    raise self._translate_exception(
                        fallback_exc, attempted_model
                    ) from fallback_exc
            else:
                raise self._translate_exception(exc, attempted_model) from exc

        return self._parse_response(
            response=response,
            response_model=response_model,
            attempted_model=attempted_model,
            used_fallback=used_fallback,
        )

    def _parse_response(
        self,
        *,
        response: Any,
        response_model: type[TModel],
        attempted_model: str,
        used_fallback: bool,
    ) -> StructuredCompletionResult[TModel]:
        actual_model = getattr(response, "model", None) or attempted_model
        choices = getattr(response, "choices", None) or []
        if not choices:
            raise ModelExecutionError(
                error_code="EMPTY_MODEL_RESPONSE",
                message="Model returned no completion choices.",
                http_status=502,
                model_id=actual_model,
            )

        message = getattr(choices[0], "message", None)
        raw_content = getattr(message, "content", None)
        if not raw_content or not isinstance(raw_content, str):
            refusal = getattr(message, "refusal", None)
            detail = (
                f"Model refused structured output: {refusal}"
                if refusal
                else "Model returned empty structured output."
            )
            raise ModelExecutionError(
                error_code="EMPTY_MODEL_RESPONSE",
                message=detail,
                http_status=502,
                model_id=actual_model,
            )

        try:
            parsed = response_model.model_validate_json(raw_content)
        except (ValidationError, ValueError) as exc:
            raise ModelExecutionError(
                error_code="INVALID_STRUCTURED_OUTPUT",
                message=f"Model output failed {response_model.__name__} validation.",
                http_status=502,
                model_id=actual_model,
            ) from exc

        usage = getattr(response, "usage", None)
        prompt_tokens = getattr(usage, "prompt_tokens", None) if usage else None
        completion_tokens = (
            getattr(usage, "completion_tokens", None) if usage else None
        )
        prompt_details = (
            getattr(usage, "prompt_tokens_details", None) if usage else None
        )
        cached_tokens = (
            getattr(prompt_details, "cached_tokens", None)
            if prompt_details
            else None
        )

        return StructuredCompletionResult(
            parsed=parsed,
            raw_content=raw_content,
            model_id=actual_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
            used_fallback=used_fallback,
        )

    def _translate_exception(
        self, exc: Exception, model_id: str | None
    ) -> ModelExecutionError:
        if isinstance(exc, ModelExecutionError):
            return exc
        if isinstance(exc, RuntimeError):
            return ModelExecutionError(
                error_code="MODEL_CONFIGURATION_ERROR",
                message=_sanitize_error_text(str(exc)),
                http_status=503,
                model_id=None,
            )
        if isinstance(exc, (groq.APITimeoutError, TimeoutError)):
            return ModelExecutionError(
                error_code="MODEL_TIMEOUT",
                message="Model request timed out.",
                http_status=504,
                model_id=model_id,
            )
        if isinstance(exc, groq.RateLimitError):
            return ModelExecutionError(
                error_code="MODEL_RATE_LIMIT_OR_QUOTA",
                message="Model rate limit or quota exhausted.",
                http_status=429,
                model_id=model_id,
            )
        if isinstance(
            exc, (groq.AuthenticationError, groq.PermissionDeniedError)
        ):
            return ModelExecutionError(
                error_code="MODEL_AUTH_ERROR",
                message="Model provider authentication or permission failed.",
                http_status=502,
                model_id=model_id,
            )
        if isinstance(exc, groq.APIConnectionError):
            return ModelExecutionError(
                error_code="PROVIDER_CONNECTION_ERROR",
                message="Could not reach the model provider.",
                http_status=503,
                model_id=model_id,
            )
        if is_output_truncation_error(exc):
            # Fixed message: the provider body carries the partial generation.
            return ModelExecutionError(
                error_code="MODEL_OUTPUT_TRUNCATED",
                message=(
                    "Model output was cut off at the completion token limit "
                    "before a complete response was produced."
                ),
                http_status=502,
                model_id=model_id,
            )
        if isinstance(exc, groq.APIStatusError):
            status_code = getattr(exc, "status_code", 502)
            mapped_status = 400 if status_code in (400, 422) else 502
            return ModelExecutionError(
                error_code=f"MODEL_API_ERROR_{status_code}",
                message=f"Model provider returned status {status_code}: {_extract_error_text(exc)}",
                http_status=mapped_status,
                model_id=model_id,
            )
        return ModelExecutionError(
            error_code="MODEL_UNEXPECTED_ERROR",
            message=_sanitize_error_text(f"Unexpected model error: {exc}"),
            http_status=502,
            model_id=model_id,
        )

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None