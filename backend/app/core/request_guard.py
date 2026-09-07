"""Request-boundary guards.

Checks that belong to every endpoint, applied once rather than repeated on
each route signature. A guard here is for input that no endpoint could ever
accept, so putting it on individual routes would only create places to forget
it.

THE NUL BYTE
------------
PostgreSQL text columns cannot hold U+0000. A query parameter carrying one
therefore reached psycopg and raised a DataError, which the database-error
handler correctly turned into 503 "the database is currently unavailable" -
correct for what it saw, and wrong for the user, who was told the service was
down when the only thing wrong was their input. Every search endpoint behaved
that way, and each one logged a full stack trace for a client error.

It is rejected rather than stripped: silently removing a character from a
search term would return results for a query the user did not type.

Reference: docs/10_API_SPECIFICATION.md sections 53, 57
           docs/13_TESTING_AND_ACCEPTANCE.md sections 53, 69
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.core.errors import error_response

NUL = chr(0)


class RejectNulBytesMiddleware(BaseHTTPMiddleware):
    """Refuse a request whose query string contains a NUL byte.

    Only the query string is inspected here. Request bodies are covered by
    ``app.schemas.common.RequestModel``, which names the offending field;
    uploaded files are binary by nature and are deliberately not searched for
    NUL, since a report is stored as an artifact rather than as text.
    """

    async def dispatch(self, request: Request, call_next) -> Response:
        # The decoded values, not request.url.query. A NUL arrives on the wire
        # percent-encoded as %00, so the raw query string never contains one
        # and checking it would let every real request through.
        if any(NUL in value for value in request.query_params.values()):
            return error_response(
                422,
                "VALIDATION_ERROR",
                "The request contains invalid data.",
                {
                    "fields": {
                        "query": "must not contain a NUL (0x00) character",
                    }
                },
            )
        return await call_next(request)
