"""Google Gemini adapter.

docs/07_AI_ARCHITECTURE.md section 6 names Claude and OpenAI as the initial
direction and states plainly that "additional providers may be added later
through the same abstraction". This is that: a third provider behind the same
:class:`~app.ai.providers.base.AIProvider` boundary, selected by
``AI_PROVIDER=gemini``, changing nothing above the adapter layer.

WHY THIS IS A SUBCLASS AND NOT A NEW CLIENT
-------------------------------------------
Google publishes an endpoint for Gemini that speaks the OpenAI Chat
Completions protocol. Against that endpoint the request shape, the response
shape and the SDK's exception taxonomy are all identical to OpenAI's, so a
separate implementation would be the same code with a different base URL -
and would drift out of step the first time the shared logic changed.

What actually differs is four values: the endpoint, the default model, the
key variable and the display name. Those are class attributes on
:class:`~app.ai.providers.openai_provider.OpenAIProvider`, so they are all
this file needs to state.

The consequence worth knowing: every error mapping, the JSON response format
and the timeout handling are inherited, so a Gemini timeout produces the same
``ProviderTimeoutError`` the service already knows how to record, and a
malformed Gemini response is rejected by the same schema gate that rejects a
malformed OpenAI one. Confidence is still derived by the application; this
adapter, like the others, only calls, returns text and translates errors.

Reference: docs/07_AI_ARCHITECTURE.md sections 5, 6, 44, 45
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 8, 9, 10
"""

from __future__ import annotations

from app.ai.providers.openai_provider import OpenAIProvider

#: Google's OpenAI-compatible endpoint for the Gemini API. The trailing
#: slash matters: the SDK joins paths onto it.
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

#: Used when AI_MODEL is not set. Overridable in configuration exactly like
#: the other providers - the model name is never hard-coded into the
#: application logic (docs/14 section 9).
DEFAULT_MODEL = "gemini-3.8-flash"


class GeminiProvider(OpenAIProvider):
    """Calls the Gemini API through its OpenAI-compatible endpoint."""

    name = "gemini"

    DEFAULT_MODEL = DEFAULT_MODEL
    KEY_VARIABLE = "GEMINI_API_KEY"
    BASE_URL = GEMINI_BASE_URL
    DISPLAY_NAME = "Gemini"
    REASONING_EFFORT = "low"
