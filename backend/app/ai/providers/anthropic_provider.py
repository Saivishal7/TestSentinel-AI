"""Anthropic (Claude) adapter.

Uses the official ``anthropic`` SDK. The import is deliberately lazy: AI is
optional configuration, and the application must start and serve every other
endpoint when no provider is installed or configured
(docs/14 sections 8, 10; docs/16 section 51).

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

#: Used when no AI_MODEL is configured. Named here rather than inline so the
#: default is visible in one place; it is always overridable by configuration
#: (docs/14 section 9).
DEFAULT_MODEL = "claude-opus-5"


class AnthropicProvider(AIProvider):
    """Calls the Anthropic Messages API."""

    name = "anthropic"

    def __init__(self, *, api_key: str, model: str | None = None) -> None:
        if not api_key:
            raise AINotConfiguredError(
                "The Anthropic provider is selected but ANTHROPIC_API_KEY is "
                "not set."
            )
        self._api_key = api_key
        self._model = model or DEFAULT_MODEL

    @property
    def model(self) -> str:
        return self._model

    def _client(self, timeout_seconds: float):
        """Build an SDK client, or explain precisely what is missing."""
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - environment-specific
            raise AINotConfiguredError(
                "The Anthropic provider is configured but the 'anthropic' "
                "package is not installed.",
                detail="pip install anthropic",
            ) from exc

        # Retries are disabled here: the service owns retry policy, and the
        # SDK silently retrying inside our timeout would blur the distinction
        # between a slow provider and an unavailable one.
        return anthropic.Anthropic(
            api_key=self._api_key, timeout=timeout_seconds, max_retries=0
        )

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        import anthropic

        client = self._client(request.timeout_seconds)

        try:
            message = client.messages.create(
                model=self._model,
                max_tokens=request.max_output_tokens,
                system=request.system_prompt,
                messages=[{"role": "user", "content": request.user_content}],
            )
        except anthropic.APITimeoutError as exc:
            raise ProviderTimeoutError(
                "The AI provider did not respond within the configured "
                "timeout.",
                detail=type(exc).__name__,
            ) from exc
        except anthropic.AuthenticationError as exc:
            raise ProviderAuthError(
                "The AI provider rejected the configured credentials.",
                detail=type(exc).__name__,
            ) from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderAuthError(
                "The configured AI credentials lack permission for this "
                "model.",
                detail=type(exc).__name__,
            ) from exc
        except anthropic.RateLimitError as exc:
            raise ProviderRateLimitError(
                "The AI provider rate-limited the request.",
                detail=type(exc).__name__,
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailableError(
                "The AI provider could not be reached.",
                detail=type(exc).__name__,
            ) from exc
        except anthropic.APIStatusError as exc:
            # Server-side faults are retryable; client-side ones are not, and
            # the distinction is what tells an operator whether to retry.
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
            text=_extract_text(message),
            provider=self.name,
            model=self._model,
        )


def _extract_text(message) -> str:
    """Concatenate the text blocks of a Messages API response.

    A response carries typed content blocks; only text blocks are of interest
    here. An empty result is returned as-is so schema validation, not this
    adapter, decides that the response was unusable.
    """
    chunks: list[str] = []
    for block in getattr(message, "content", []) or []:
        if getattr(block, "type", None) == "text":
            chunks.append(getattr(block, "text", "") or "")
    return "".join(chunks).strip()
