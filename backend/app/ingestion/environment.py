"""Deterministic environment identity.

The problem this solves: without an identity rule, every ingested report
creates a fresh Environment row, so a suite run nightly for a month produces
thirty indistinguishable "QA / Chrome / Windows" rows and the documented
environment-correlation views become useless
(docs/08_FLAKINESS_ENGINE.md sections 24, 56).

The rule
--------
``environment_key`` is a SHA-256 hash over **all nine** documented Environment
attributes (docs/06_DATA_MODEL.md section 12.2), each normalized and joined
with a separator that cannot occur in the values themselves:

    name, environment_type, browser, browser_version, os, os_version,
    application_version, build_version, configuration_metadata

Two environments share a row if and only if every one of those attributes
matches exactly. This is authorised by docs/06_DATA_MODEL.md section 38, which
permits "a deterministic combination of source metadata" where the source
provides no stable identifier.

Why every field, including configuration_metadata
-------------------------------------------------
The instruction is to avoid near-duplicates *without incorrectly merging
genuinely different environments*. Those two risks are not symmetric: an
extra row is untidy, whereas merging Chrome 140 with Chrome 141 would corrupt
the environment correlation the flakiness engine depends on. Including every
attribute makes an incorrect merge impossible, and the documentation already
treats browser and build versions as meaningful discriminators
(docs/08_FLAKINESS_ENGINE.md sections 24, 26).

configuration_metadata is serialised canonically - sorted keys, no
insertion-order dependence - so the same metadata always yields the same key.
The one accepted cost is that a report embedding volatile values (a session id,
a timestamp) in its properties will produce a new environment per run. Phase 4
only ever populates that field from report properties, so the risk is bounded
and visible rather than hidden.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Environment
from app.ingestion.normalized import NormalizedEnvironment

#: Separator between fields in the hashed payload. A control character, so it
#: cannot appear in a browser name or version and let two different
#: environments collide by shifting a value across a boundary.
_FIELD_SEPARATOR = "\x1f"

#: The attributes that constitute environment identity, in a fixed order.
_IDENTITY_FIELDS = (
    "name",
    "environment_type",
    "browser",
    "browser_version",
    "os",
    "os_version",
    "application_version",
    "build_version",
)


def _normalize(value: str | None) -> str:
    """Trim surrounding whitespace; treat blank and absent as identical."""
    return value.strip() if value and value.strip() else ""


def compute_environment_key(environment: NormalizedEnvironment) -> str:
    """Derive the deterministic identity for a normalized environment."""
    parts = [_normalize(getattr(environment, field)) for field in _IDENTITY_FIELDS]

    # Canonical JSON: sorted keys and fixed separators, so two dicts with the
    # same content always hash identically regardless of construction order.
    metadata = environment.configuration_metadata
    parts.append(
        json.dumps(metadata, sort_keys=True, separators=(",", ":"), default=str)
        if metadata
        else ""
    )

    payload = _FIELD_SEPARATOR.join(parts)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def resolve_environment(
    session: Session, normalized: NormalizedEnvironment | None
) -> Environment | None:
    """Return the Environment for this report, reusing an existing row.

    Returns None when the report described no environment - an absent
    environment stays absent and is never invented
    (docs/09_INGESTION_AND_PARSING.md section 22).
    """
    if normalized is None or normalized.is_empty():
        return None

    key = compute_environment_key(normalized)
    existing = session.execute(
        select(Environment).where(Environment.environment_key == key)
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    environment = Environment(
        environment_key=key,
        # `name` is NOT NULL on the model. When the report described the
        # environment only through, say, a browser, fall back to the most
        # specific stated attribute rather than inventing a label.
        name=_normalize(normalized.name)
        or _normalize(normalized.environment_type)
        or _normalize(normalized.browser)
        or _normalize(normalized.os)
        or "Unspecified",
        environment_type=normalized.environment_type,
        browser=normalized.browser,
        browser_version=normalized.browser_version,
        os=normalized.os,
        os_version=normalized.os_version,
        application_version=normalized.application_version,
        build_version=normalized.build_version,
        configuration_metadata=normalized.configuration_metadata,
    )
    session.add(environment)
    session.flush()
    return environment
