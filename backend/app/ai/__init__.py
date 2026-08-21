"""The AI failure-analysis layer.

Responsibility split, enforced by the module boundaries here:

* the **model** interprets evidence and declares structured findings -
  a classification, an explanation, which artifacts support it, what was
  missing, and what contradicts what;
* the **application** owns every number, every allowed value, and every
  decision that has consequences - confidence, validation, persistence,
  state.

Nothing in this package computes flakiness, creates a Jira draft, or decides
what a user may do (docs/07 sections 42, 60; docs/16 sections 14, 15, 16).

Reference: docs/07_AI_ARCHITECTURE.md
"""

from app.ai.confidence import (
    RUBRIC_VERSION,
    ConfidenceResult,
    EvidenceTier,
    classify_level,
    derive_confidence,
    validate_confidence,
)
from app.ai.contracts import AnalysisContext, ModelFindings
from app.ai.errors import (
    AIError,
    AINotConfiguredError,
    InvalidModelOutputError,
    ProviderError,
    ProviderTimeoutError,
)
from app.ai.prompts import PROMPT_VERSION
from app.ai.schema import parse_model_output

__all__ = [
    "AIError",
    "AINotConfiguredError",
    "AnalysisContext",
    "ConfidenceResult",
    "EvidenceTier",
    "InvalidModelOutputError",
    "ModelFindings",
    "PROMPT_VERSION",
    "ProviderError",
    "ProviderTimeoutError",
    "RUBRIC_VERSION",
    "classify_level",
    "derive_confidence",
    "parse_model_output",
    "validate_confidence",
]
