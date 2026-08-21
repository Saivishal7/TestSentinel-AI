"""The provider boundary.

Everything above this interface is provider-agnostic. Adapters translate one
:class:`ProviderRequest` into one provider call and map that provider's
exceptions onto the shared taxonomy in ``app.ai.errors`` - so a rate limit
looks the same to the service whichever vendor produced it
(docs/07 sections 5, 6; docs/05 section 4.7).

Adapters do exactly three things: call, return text, translate errors. They
build no prompts, parse no JSON, and derive no confidence.

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6, 44, 45
           docs/16_CLAUDE_DEVELOPMENT_RULES.md section 50
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.ai.contracts import ProviderRequest, ProviderResponse


class AIProvider(ABC):
    """One configured large-language-model backend."""

    #: Stable identifier recorded on every analysis this provider produces.
    name: str

    @property
    @abstractmethod
    def model(self) -> str:
        """The model identifier this adapter will call."""

    @abstractmethod
    def complete(self, request: ProviderRequest) -> ProviderResponse:
        """Run one completion and return its raw text.

        Must raise a subclass of ``app.ai.errors.ProviderError`` for every
        transport or provider-side failure. It must never return a fabricated
        or partial response to make a failure look like a success
        (docs/07 section 44).
        """
