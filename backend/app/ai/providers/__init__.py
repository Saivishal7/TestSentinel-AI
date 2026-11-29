"""Provider selection, driven entirely by configuration.

The single place that knows which vendors exist. Services ask for "the
configured provider" and never name one, so switching vendors is a settings
change rather than a code change (docs/07 sections 5, 6; docs/14 section 8).

If nothing is configured this raises :class:`AINotConfiguredError` rather
than falling back to anything. A canned classification standing in for a real
one would be exactly the fake functionality docs/16 section 9 forbids.

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 8, 9, 10, 11
"""

from __future__ import annotations

from app.ai.errors import AINotConfiguredError
from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.providers.base import AIProvider
from app.ai.providers.gemini_provider import GeminiProvider
from app.ai.providers.openai_provider import OpenAIProvider
from app.core.config import Settings

#: Provider identifiers accepted in AI_PROVIDER.
#:
#: docs/07 section 6 names Claude and OpenAI as the initial direction and
#: allows further providers through the same abstraction; gemini is one.
#: This tuple and the AI_PROVIDER validator in app.core.config must agree, and
#: a test asserts that they do - a value accepted by one and refused by the
#: other would mean either a provider nobody can select or a startup that
#: succeeds and then fails at the first analysis.
SUPPORTED_PROVIDERS = ("anthropic", "openai", "gemini")


def get_provider(settings: Settings) -> AIProvider:
    """Build the configured provider.

    Raises AINotConfiguredError when AI is unconfigured or misconfigured, so
    the caller can report honestly that analysis is unavailable.
    """
    provider = (settings.ai_provider or "").strip().lower()

    if not provider:
        raise AINotConfiguredError(
            "No AI provider is configured. Set AI_PROVIDER to one of: "
            f"{', '.join(SUPPORTED_PROVIDERS)}."
        )

    if provider == "anthropic":
        key = settings.anthropic_api_key
        return AnthropicProvider(
            api_key=key.get_secret_value() if key else "",
            model=settings.ai_model,
        )

    if provider == "openai":
        key = settings.openai_api_key
        return OpenAIProvider(
            api_key=key.get_secret_value() if key else "",
            model=settings.ai_model,
        )

    if provider == "gemini":
        key = settings.gemini_api_key
        return GeminiProvider(
            api_key=key.get_secret_value() if key else "",
            model=settings.ai_model,
        )

    raise AINotConfiguredError(
        f"AI_PROVIDER is set to an unsupported value: {provider!r}.",
        detail=f"supported: {', '.join(SUPPORTED_PROVIDERS)}",
    )


def is_configured(settings: Settings) -> bool:
    """Whether an analysis could run right now.

    Used by readiness reporting, which must never claim an integration is
    available without having checked (docs/16 section 51).
    """
    try:
        get_provider(settings)
    except AINotConfiguredError:
        return False
    return True


__all__ = [
    "AIProvider",
    "AnthropicProvider",
    "GeminiProvider",
    "OpenAIProvider",
    "SUPPORTED_PROVIDERS",
    "get_provider",
    "is_configured",
]
