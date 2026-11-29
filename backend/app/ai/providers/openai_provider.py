"""OpenAI adapter, and the base for any OpenAI-compatible provider.

Present because the documented technology direction allows either provider
and requires the choice to be configuration-driven
(docs/07 section 6; docs/14 section 11). Structurally identical to the
Anthropic adapter: call, return text, translate errors.

The SDK import is lazy for the same reason - the application must run with no
AI configured at all.

REUSED BY OTHER VENDORS
-----------------------
Several vendors publish an endpoint that speaks the OpenAI Chat Completions
protocol. For those, the request shape, the response shape and the SDK
exception taxonomy are all identical, so the only differences are the base
URL, the model name and which environment variable holds the key. Those four
things are class attributes rather than hard-coded values, which lets such a
provider be a small subclass instead of a copied file that would then have to
be kept in step with this one (docs/07 section 6: "Additional providers may
be added later through the same abstraction").

Nothing about the OpenAI provider's own behaviour changes: BASE_URL is None
for it, which is exactly what the SDK defaults to.

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6, 44, 45
"""

from __future__ import annotations

from app.ai.contracts import ProviderRequest, ProviderResponse
from app.ai.errors import (
    AINotConfiguredError,
    ModelOutputTruncatedError,
    ProviderAuthError,
    ProviderModelNotFoundError,
    ProviderRateLimitError,
    ProviderRequestRejectedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.ai.providers.base import AIProvider

#: Overridable via AI_MODEL configuration.
DEFAULT_MODEL = "gpt-4o"


class OpenAIProvider(AIProvider):
    """Calls the OpenAI Chat Completions API."""

    name = "openai"

    #: Model used when AI_MODEL is not set.
    DEFAULT_MODEL = DEFAULT_MODEL

    #: The environment variable this adapter's key comes from. Named here so
    #: a missing-credential error tells the operator which one to set.
    KEY_VARIABLE = "OPENAI_API_KEY"

    #: None means "the SDK's own default endpoint". An OpenAI-compatible
    #: vendor sets its own.
    BASE_URL: str | None = None

    #: How the provider is named in operator-facing messages.
    DISPLAY_NAME = "OpenAI"

    REASONING_EFFORT: str | None = None

    def __init__(self, *, api_key: str, model: str | None = None) -> None:
        if not api_key:
            raise AINotConfiguredError(
                f"The {self.DISPLAY_NAME} provider is selected but "
                f"{self.KEY_VARIABLE} is not set."
            )
        self._api_key = api_key
        self._model = model or self.DEFAULT_MODEL

    @property
    def model(self) -> str:
        return self._model

    def _client(self, timeout_seconds: float):
        try:
            import openai
        except ImportError as exc:  # pragma: no cover - environment-specific
            raise AINotConfiguredError(
                f"The {self.DISPLAY_NAME} provider is configured but the "
                "'openai' package is not installed.",
                detail="pip install openai",
            ) from exc

        kwargs = {
            "api_key": self._api_key,
            "timeout": timeout_seconds,
            "max_retries": 0,
        }
        if self.BASE_URL is not None:
            kwargs["base_url"] = self.BASE_URL
        return openai.OpenAI(**kwargs)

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
                **({"reasoning_effort": self.REASONING_EFFORT}
                if self.REASONING_EFFORT is not None else {}),
            )
        except openai.APITimeoutError as exc:
            raise ProviderTimeoutError(
                "The AI provider did not respond within the configured "
                "timeout.",
                detail=type(exc).__name__,
            ) from exc
        except openai.AuthenticationError as exc:
            raise ProviderAuthError(
                f"{self.DISPLAY_NAME} rejected {self.KEY_VARIABLE}. Check that "
                "the key is correct, active and has not been revoked, then "
                "retry. Retrying with the same key will fail the same way.",
                detail=type(exc).__name__,
            ) from exc
        except openai.PermissionDeniedError as exc:
            raise ProviderAuthError(
                f"The configured {self.DISPLAY_NAME} key is not permitted to "
                f"use the model {self._model!r}. Check the key's permissions "
                "or choose another model with AI_MODEL.",
                detail=type(exc).__name__,
            ) from exc
        except openai.NotFoundError as exc:
            raise ProviderModelNotFoundError(
                f"{self.DISPLAY_NAME} does not recognise the model "
                f"{self._model!r}. Set AI_MODEL to a model this provider "
                "serves.",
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
                # Worded as temporary because that is what a 5xx means, and
                # because this message is persisted on the failed AIAnalysis
                # and shown to the reviewer. docs/07 sections 44 and 67 both
                # require a provider failure to leave the user able to retry;
                # "returned a server error" told them it broke without
                # telling them that trying again is the right response.
                raise ProviderUnavailableError(
                    "The AI provider is temporarily unavailable. The failure "
                    "and its evidence are preserved; retry the analysis.",
                    detail=f"status {status}",
                ) from exc
            raise ProviderRequestRejectedError(
                f"{self.DISPLAY_NAME} rejected the analysis request. Check the "
                "configured model and the account's quota or billing; "
                "retrying will not help until the cause is fixed.",
                detail=f"status {status}",
            ) from exc

        if _finish_reason(completion) == "length":
            raise ModelOutputTruncatedError(
                "The model's response was cut off at the output limit "
                f"({request.max_output_tokens} tokens), so it is incomplete. "
                "Raise AI_MAX_OUTPUT_TOKENS.",
                detail="finish_reason length",
            )

        return ProviderResponse(
            text=_extract_text(completion),
            provider=self.name,
            model=self._model,
        )


def _finish_reason(completion) -> str | None:
    choices = getattr(completion, "choices", None) or []
    if not choices:
        return None
    return getattr(choices[0], "finish_reason", None)


def _extract_text(completion) -> str:
    """Read the first choice's message content."""
    choices = getattr(completion, "choices", None) or []
    if not choices:
        return ""
    content = getattr(getattr(choices[0], "message", None), "content", None)
    return (content or "").strip()
