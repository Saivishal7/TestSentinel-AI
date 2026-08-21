"""Shared API dependencies.

Pagination is declared once here rather than repeated per endpoint, so every
collection endpoint validates ``page`` and ``page_size`` identically and the
maximum page size cannot be forgotten on a new route
(docs/10_API_SPECIFICATION.md section 48).

Reference: docs/10_API_SPECIFICATION.md sections 48, 53
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.common import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE

#: A request-scoped database session.
DbSession = Annotated[Session, Depends(get_db)]


@dataclass(frozen=True)
class PaginationParams:
    """Validated pagination inputs."""

    page: int
    page_size: int


def pagination_params(
    page: Annotated[int, Query(ge=1, description="1-based page number.")] = 1,
    page_size: Annotated[
        int,
        Query(
            ge=1,
            le=MAX_PAGE_SIZE,
            description=(
                f"Items per page (max {MAX_PAGE_SIZE}). A request above the "
                "maximum is rejected rather than silently truncated."
            ),
        ),
    ] = DEFAULT_PAGE_SIZE,
) -> PaginationParams:
    return PaginationParams(page=page, page_size=page_size)


Pagination = Annotated[PaginationParams, Depends(pagination_params)]
