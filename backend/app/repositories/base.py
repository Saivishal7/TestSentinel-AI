"""Shared persistence helpers.

Repositories own every SQLAlchemy query. Route handlers and services never
build SQL, which keeps query concerns in one place and lets later phases add
historical, flakiness and dashboard queries without touching the API layer
(docs/05_SYSTEM_ARCHITECTURE.md section 26).

Reference: docs/10_API_SPECIFICATION.md section 48
           docs/05_SYSTEM_ARCHITECTURE.md section 26
"""

from __future__ import annotations

from typing import Any, TypeVar

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from app.schemas.common import Page

T = TypeVar("T")

#: Characters that are wildcards inside a SQL LIKE/ILIKE pattern. User input
#: must never be able to smuggle them in, or a search for "50%" would silently
#: match everything.
_LIKE_ESCAPE_CHAR = "\\"
_LIKE_SPECIAL_CHARS = ("\\", "%", "_")


def like_pattern(term: str) -> str:
    """Build a safe case-insensitive contains-pattern from user input."""
    escaped = term
    for char in _LIKE_SPECIAL_CHARS:
        escaped = escaped.replace(char, _LIKE_ESCAPE_CHAR + char)
    return f"%{escaped}%"


def apply_search(
    statement: Select, term: str | None, columns: list[ColumnElement[Any]]
) -> Select:
    """Filter a statement to rows where any column contains ``term``."""
    if not term or not term.strip():
        return statement
    pattern = like_pattern(term.strip())
    from sqlalchemy import or_

    return statement.where(
        or_(*[column.ilike(pattern, escape=_LIKE_ESCAPE_CHAR) for column in columns])
    )


def paginate(
    session: Session, statement: Select, *, page: int, page_size: int
) -> Page:
    """Run a statement as one page, plus a total count of all matching rows.

    The count reuses the caller's filters but drops ordering and eager-loading,
    so it stays a cheap aggregate rather than materialising the full result.
    """
    count_statement = select(func.count()).select_from(
        statement.order_by(None).options().subquery()
    )
    total = session.execute(count_statement).scalar_one()

    offset = (page - 1) * page_size
    items = list(
        session.execute(statement.offset(offset).limit(page_size)).scalars().unique()
    )
    return Page(items=items, total=total, page=page, page_size=page_size)
