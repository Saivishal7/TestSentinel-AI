"""OpenAI adapter.

Present because the documented technology direction allows either provider
and requires the choice to be configuration-driven
(docs/07 section 6; docs/14 section 11). Structurally identical to the
Anthropic adapter: call, return text, translate errors.

The SDK import is lazy for the same reason - the application must run with no
AI configured at all.

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6, 44, 45
"""

from __future__ import annotations

from app.ai.contracts import ProviderRequest, ProviderResponse
from app.ai.errors import (
    AINotConfiguredError,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.ai.providers.base import AIProvider

#: Overridable via AI_MODEL configuration.
DEFAULT_MODEL = "gpt-4o"


class OpenAIProvider(AIProvider):
    """Calls the OpenAI Chat Completions API."""

    name = "openai"

    def __init__(self, *, api_key: str, model: str | None = None) -> None:
        if not api_key:
            raise AINotConfiguredError(
                "The OpenAI provider is selected but OPENAI_API_KEY is not "
                "set."
            )
        self._api_key = api_key
        self._model = model or DEFAULT_MODEL

    @property
    def model(self) -> str:
        return self._model

    def _client(self, timeout_seconds: float):
        try:
            import openai
        except ImportError as exc:  # pragma: no cover - environment-specific
            raise AINotConfiguredError(
                "The OpenAI provider is configured but the 'openai' package "
                "is not installed.",
                detail="pip install openai",
            ) from exc

        return openai.OpenAI(
            api_key=self._api_key, timeout=timeout_seconds, max_retries=0
        )

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        import openai

        client = self._client(request.timeout_seconds)

        try:
            completion = client.chat.completions.create(
                model=self._model,
                max_tokens=request.max_output_tokens,
                messages=[
                    {"role": "system", "content": request.system_prompt},
                    {"role": "user", "content": request.user_content},
                ],
                response_format={"type": "json_object"},
            )
        except openai.APITimeoutError as exc:
            raise ProviderTimeoutError(
                "The AI provider did not respond within the configured "
                "timeout.",
                detail=type(exc).__name__,
            ) from exc
        except openai.AuthenticationError as exc:
            raise ProviderAuthError(
                "The AI provider rejected the configured credentials.",
                detail=type(exc).__name__,
            ) from exc
        except openai.PermissionDeniedError as exc:
            raise ProviderAuthError(
                "The configured AI credentials lack permission for this "
                "model.",
                detail=type(exc).__name__,
            ) from exc
        except openai.RateLimitError as exc:
            raise ProviderRateLimitError(
                "The AI provider rate-limited the request.",
                detail=type(exc).__name__,
            ) from exc
        except openai.APIConnectionError as exc:
            raise ProviderUnavailableError(
                "The AI provider could not be reached.",
                detail=type(exc).__name__,
            ) from exc
        except openai.APIStatusError as exc:
            status = getattr(exc, "status_code", None)
            if status is not None and status >= 500:
                raise ProviderUnavailableError(
                    "The AI provider returned a server error.",
                    detail=f"status {status}",
                ) from exc
            raise ProviderError(
                "The AI provider rejected the request.",
                detail=f"status {status}",
            ) from exc

        return ProviderResponse(
            text=_extract_text(completion),
            provider=self.name,
            model=self._model,
        )


def _extract_text(completion) -> str:
    """Read the first choice's message content."""
    choices = getattr(completion, "choices", None) or []
    if not choices:
        return ""
    content = getattr(getattr(choices[0], "message", None), "content", None)
    return (content or "").strip()
