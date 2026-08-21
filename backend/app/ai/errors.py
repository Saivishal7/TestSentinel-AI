"""Failure modes of the AI layer, as distinct types.

The distinction that matters is between an analysis that *ran and produced
something unusable* and one that *never ran*:

* :class:`InvalidModelOutputError` -> ``INVALID_OUTPUT``. The provider replied;
  the reply could not be trusted (docs/07 sections 43, 67).
* :class:`ProviderError` and subclasses -> ``FAILED``. The provider never
  produced a usable reply (section 44).

Both are recorded, neither is papered over, and in neither case does a
classification get persisted. The underlying Failure and its evidence are
untouched either way (section 44; docs/16 section 43).

Reference: docs/07_AI_ARCHITECTURE.md sections 43, 44, 45, 67
"""

from __future__ import annotations


class AIError(Exception):
    """Base class for anything that stops an analysis completing."""

    #: Short, stable code recorded on the analysis and surfaced by the API.
    code = "AI_ERROR"

    def __init__(self, message: str, *, detail: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail


class AINotConfiguredError(AIError):
    """No AI provider is configured.

    Reported honestly rather than substituted with a canned classification:
    the product must never pretend an integration is available
    (docs/16 sections 9, 51).
    """

    code = "AI_NOT_CONFIGURED"


class InvalidModelOutputError(AIError):
    """The provider replied, but the reply failed validation.

    Covers malformed JSON, a classification outside the allowed set, missing
    required fields, and citations of evidence that does not exist. The
    analysis is stored as INVALID_OUTPUT with no classification.
    """

    code = "AI_INVALID_OUTPUT"


class ProviderError(AIError):
    """The provider could not be reached or returned an error."""

    code = "AI_PROVIDER_ERROR"


class ProviderTimeoutError(ProviderError):
    """The provider did not respond within the configured timeout."""

    code = "AI_PROVIDER_TIMEOUT"


class ProviderAuthError(ProviderError):
    """The provider rejected the configured credentials."""

    code = "AI_PROVIDER_AUTH_FAILED"


class ProviderRateLimitError(ProviderError):
    """The provider rate-limited the request."""

    code = "AI_PROVIDER_RATE_LIMITED"


class ProviderUnavailableError(ProviderError):
    """The provider is unreachable or returned a server error."""

    code = "AI_PROVIDER_UNAVAILABLE"
