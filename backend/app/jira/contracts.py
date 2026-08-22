"""Provider-agnostic types crossing the Jira boundary.

Frozen dataclasses, not ORM rows and not vendor payloads. The service layer
speaks only these, so swapping the concrete Jira client changes nothing above
this line (docs/12 section 43; docs/05 section 4.7).

``CreatedIssue`` exists to make one rule structural: it can only be built from
values a real Jira response supplied. Nothing in the application constructs
one speculatively, and the issue key is never derived locally
(docs/12 sections 29, 42, 61).

Reference: docs/12_JIRA INTEGRATION.md sections 29, 42, 43
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True, slots=True)
class IssueRequest:
    """One issue TestSentinel AI is asking Jira to create.

    Already validated and already human-approved by the time it reaches the
    client. The client's job is transport, not policy.
    """

    project_key: str
    issue_type: str
    summary: str
    description: str
    labels: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CreatedIssue:
    """An issue Jira confirmed it created.

    Every field here came from the external response. ``key`` is mandatory
    because a creation that did not return one is not a confirmed creation,
    and is rejected upstream rather than stored with a placeholder.
    """

    key: str
    issue_id: str | None = None
    url: str | None = None
    project_key: str | None = None
    status: str | None = None
    created_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class ConnectionResult:
    """The outcome of an actual connectivity check.

    ``verified`` is true only when Jira answered successfully. There is no
    path that sets it from configuration alone - that is the whole point of
    the type (docs/12 sections 6, 9).
    """

    verified: bool
    #: Short application-level code when verification failed.
    error_code: str | None = None
    #: Safe, non-secret explanation for the user.
    error_message: str | None = None
    #: Non-secret facts the check confirmed, e.g. the project name.
    details: dict[str, str] = field(default_factory=dict)


__all__ = ["ConnectionResult", "CreatedIssue", "IssueRequest"]
