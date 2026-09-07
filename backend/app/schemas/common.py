"""Shared response envelopes and pagination.

Every endpoint answers with one of two shapes, so the frontend never has to
special-case a resource (docs/10_API_SPECIFICATION.md section 5):

    single      {"data": {...}}
    collection  {"data": [...], "pagination": {"page", "page_size", "total"}}

An empty collection is a valid result, not an error (section 65).

Reference: docs/10_API_SPECIFICATION.md sections 5, 48, 65
"""

from __future__ import annotations

from typing import Generic, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

T = TypeVar("T")

#: Default and maximum collection page sizes. The maximum exists so a client
#: can never ask for an unbounded result set
#: (docs/10_API_SPECIFICATION.md section 48).
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class ApiModel(BaseModel):
    """Base for API schemas.

    ``from_attributes`` lets a schema read an ORM object, but only the fields
    declared on the schema are ever serialised. That is what keeps database
    internals out of API responses (docs/10_API_SPECIFICATION.md section 57).
    """

    model_config = ConfigDict(from_attributes=True)


class RequestModel(ApiModel):
    """Base for schemas that carry a request body.

    THE NUL BYTE
    ------------
    PostgreSQL text columns cannot hold U+0000, so a string containing one
    reaches the driver and raises a DataError. Without this validator that
    surfaced as 503 "the database is currently unavailable" - the API telling
    a user the service was down when the only thing wrong was their input,
    and logging a full stack trace for a client error every time.

    Rejecting it here makes it what it always was: a 422 naming the field.
    Nothing legitimate in a test report, a review note or a Jira draft
    contains a NUL byte, and the alternative - silently stripping it - would
    quietly alter text a reviewer typed.

    This lives on the request base only. Responses are built from rows that
    already came out of PostgreSQL, so they cannot contain one.
    """

    @field_validator("*", mode="before")
    @classmethod
    def _reject_nul_bytes(cls, value):
        if isinstance(value, str) and chr(0) in value:
            raise ValueError("must not contain a NUL (0x00) character")
        return value


class PaginationMeta(BaseModel):
    """Where the caller is in a collection, and how large it is."""

    page: int = Field(ge=1, description="1-based page number.")
    page_size: int = Field(ge=1, description="Items requested per page.")
    total: int = Field(ge=0, description="Total items matching the query.")


class DataResponse(BaseModel, Generic[T]):
    """A single resource."""

    data: T


class PaginatedResponse(BaseModel, Generic[T]):
    """A page of resources plus its pagination metadata."""

    data: list[T]
    pagination: PaginationMeta


class Page(BaseModel, Generic[T]):
    """Internal result of a paginated query, before it becomes a response.

    Keeps repositories free of any knowledge of the HTTP envelope.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    items: list[T]
    total: int
    page: int
    page_size: int


def paginated(page: Page) -> dict:
    """Convert an internal Page into the documented collection envelope."""
    return {
        "data": page.items,
        "pagination": {
            "page": page.page,
            "page_size": page.page_size,
            "total": page.total,
        },
    }
