"""Anthropic (Claude) adapter.

Uses the official ``anthropic`` SDK. The import is deliberately lazy: AI is
optional configuration, and the application must start and serve every other
endpoint when no provider is installed or configured
(docs/14 sections 8, 10; docs/16 section 51).

WHAT THIS ADAPTER DOES BEYOND "CALL AND RETURN TEXT"
----------------------------------------------------
Still only three jobs - call, return text, translate errors - but each has a
Claude-specific detail that decides whether an analysis completes:

* **Structured output.** When the request carries a response schema it is
  sent as ``output_config.format``, so the reply is guaranteed to be one JSON
  document of that shape instead of prose that may or may not contain one.
  The application still validates every field afterwards; the schema only
  removes "not JSON" as a failure mode (docs/07 section 43).
* **Stop reasons.** A reply that stopped at ``max_tokens`` is a truncated
  document, and one that stopped at ``refusal`` is not an analysis at all.
  Both are reported as what they are instead of reaching the parser as a
  confusing "not valid JSON". Current Claude models think before answering
  and that thinking counts against ``max_tokens``, so the truncation case is
  real, not theoretical.
* **Actionable errors.** A rejected key, an unknown model name and an
  exhausted credit balance each fail differently and each needs a different
  fix, so each maps to its own error with a message that names the setting
  to change. None of them is retryable, and none is presented as if it were.

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6, 43, 44, 45
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 9, 10, 70
"""

from __future__ import annotations

from app.ai.contracts import ProviderRequest, ProviderResponse
from app.ai.errors import (
    AINotConfiguredError,
    ModelOutputTruncatedError,
    ProviderAuthError,
    ProviderModelNotFoundError,
    ProviderRateLimitError,
    ProviderRefusalError,
    ProviderRequestRejectedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.ai.providers.base import AIProvider

#: Used when no AI_MODEL is configured. Named here rather than inline so the
#: default is visible in one place; it is always overridable by configuration
#: (docs/14 section 9).
DEFAULT_MODEL = "claude-opus-5-5"

#: Longest provider error text carried into a stored error reason. Anthropic
#: error messages describe the request ("model: x not found", "credit balance
#: is too low"), never the credential, but they are bounded anyway so an
#: unexpected body cannot be relayed wholesale.
MAX_PROVIDER_MESSAGE_CHARS = 300


class AnthropicProvider(AIProvider):
    """Calls the Anthropic Messages API."""

    name = "anthropic"

    def __init__(self, *, api_key: str, model: str | None = None) -> None:
        if not api_key:
            raise AINotConfiguredError(
                "The Anthropic provider is selected but ANTHROPIC_API_KEY is "
                "not set. Create an API key in the Anthropic Console and set "
                "ANTHROPIC_API_KEY in the backend environment."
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

        arguments: dict = {
            "model": self._model,
            "max_tokens": request.max_output_tokens,
            "system": request.system_prompt,
            "messages": [{"role": "user", "content": request.user_content}],
        }
        if request.response_schema is not None:
            arguments["output_config"] = {
                "format": {
                    "type": "json_schema",
                    "schema": request.response_schema,
                }
            }

        try:
            message = client.messages.create(**arguments)
        # Most specific first: APITimeoutError is an APIConnectionError, and
        # every status error below is an APIStatusError.
        except anthropic.APITimeoutError as exc:
            raise ProviderTimeoutError(
                "The AI provider did not respond within the configured "
                "timeout (AI_REQUEST_TIMEOUT_SECONDS). The failure and its "
                "evidence are preserved; retry the analysis.",
                detail=type(exc).__name__,
            ) from exc
        except anthropic.AuthenticationError as exc:
            raise ProviderAuthError(
                "Anthropic rejected ANTHROPIC_API_KEY. Check that the key is "
                "correct, has not been revoked, and belongs to an Anthropic "
                "API (Console) account. A Claude.ai or Claude Pro "
                "subscription does not provide an API key.",
                detail=_describe(exc),
            ) from exc
        except anthropic.PermissionDeniedError as exc:
            raise ProviderAuthError(
                f"The configured Anthropic API key is not permitted to use "
                f"the model {self._model!r}. Check the key's workspace "
                "permissions or choose another model with AI_MODEL.",
                detail=_describe(exc),
            ) from exc
        except anthropic.NotFoundError as exc:
            raise ProviderModelNotFoundError(
                f"Anthropic does not recognise the model {self._model!r}. "
                "Set AI_MODEL to a current model identifier, for example "
                f"{DEFAULT_MODEL!r}.",
                detail=_describe(exc),
            ) from exc
        except anthropic.RateLimitError as exc:
            raise ProviderRateLimitError(
                "The AI provider rate-limited the request. Wait a moment and "
                "retry the analysis.",
                detail=_describe(exc),
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailableError(
                "The AI provider could not be reached. Check network access "
                "from the backend and retry the analysis.",
                detail=type(exc).__name__,
            ) from exc
        except anthropic.APIStatusError as exc:
            # Server-side faults are retryable; client-side ones are not, and
            # the distinction is what tells an operator whether to retry.
            status = getattr(exc, "status_code", None)
            if status is not None and status >= 500:
                raise ProviderUnavailableError(
                    "The AI provider is temporarily unavailable. The failure "
                    "and its evidence are preserved; retry the analysis.",
                    detail=f"status {status}",
                ) from exc
            # 400 covers both a malformed request and account-level
            # refusals such as an exhausted credit balance; the provider's
            # own message is what tells them apart, so it is carried along.
            raise ProviderRequestRejectedError(
                "Anthropic rejected the analysis request"
                + (f": {_provider_message(exc)}" if _provider_message(exc) else ".")
                + " Retrying will not help until the cause is fixed.",
                detail=f"status {status}",
            ) from exc

        stop_reason = getattr(message, "stop_reason", None)
        if stop_reason == "max_tokens":
            raise ModelOutputTruncatedError(
                "The model's response was cut off at the output limit "
                f"({request.max_output_tokens} tokens), so it is incomplete. "
                "Raise AI_MAX_OUTPUT_TOKENS; current Claude models spend part "
                "of that budget thinking before they answer.",
                detail="stop_reason max_tokens",
            )
        if stop_reason == "refusal":
            raise ProviderRefusalError(
                "The AI provider declined to analyse this failure. No "
                "classification was recorded; review the failure manually.",
                detail=_refusal_detail(message),
            )

        return ProviderResponse(
            text=_extract_text(message),
            provider=self.name,
            model=self._model,
        )


def _extract_text(message) -> str:
    """Concatenate the text blocks of a Messages API response.

    A response carries typed content blocks; only text blocks are of interest
    here (thinking blocks are the model's working, not its answer). An empty
    result is returned as-is so schema validation, not this adapter, decides
    that the response was unusable.
    """
    chunks: list[str] = []
    for block in getattr(message, "content", []) or []:
        if getattr(block, "type", None) == "text":
            chunks.append(getattr(block, "text", "") or "")
    return "".join(chunks).strip()


def _provider_message(exc) -> str | None:
    """The provider's own one-line explanation of a refused request.

    Read from the SDK's parsed error body. Never contains the credential:
    Anthropic error messages describe the request, and the key is sent in a
    header the body does not echo.
    """
    body = getattr(exc, "body", None)
    message = None
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            message = error.get("message")
    if not isinstance(message, str) or not message.strip():
        return None
    return " ".join(message.split())[:MAX_PROVIDER_MESSAGE_CHARS]


def _describe(exc) -> str:
    """Exception type plus the provider's message, when there is one."""
    message = _provider_message(exc)
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


def _refusal_detail(message) -> str:
    details = getattr(message, "stop_details", None)
    category = getattr(details, "category", None) if details else None
    return f"stop_reason refusal ({category})" if category else "stop_reason refusal"


__all__ = ["AnthropicProvider", "DEFAULT_MODEL"]
