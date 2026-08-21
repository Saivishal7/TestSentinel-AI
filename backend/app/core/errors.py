"""Standard API error representation and exception handlers.

Every error response uses one consistent envelope:

    {"error": {"code": "...", "message": "...", "details": {...}}}

Internal detail (stack traces, database errors) is never returned to callers
in production-like environments; it goes to the server log instead.

Reference: docs/10_API_SPECIFICATION.md sections 6, 7, 61
           docs/14_DEPLOYMENT_AND_CONFIGURATION.md section 20
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger

logger = get_logger(__name__)


class AppError(Exception):
    """Base class for errors that map onto the standard error envelope."""

    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "INTERNAL_ERROR"
    message: str = "An unexpected error occurred."

    def __init__(
        self,
        message: str | None = None,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message or self.message
        self.code = code or self.code
        self.status_code = status_code or self.status_code
        self.details: dict[str, Any] = details or {}
        super().__init__(self.message)


class ValidationFailedError(AppError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    code = "VALIDATION_ERROR"
    message = "The request contains invalid data."


class NotFoundError(AppError):
    status_code = status.HTTP_404_NOT_FOUND
    code = "NOT_FOUND"
    message = "The requested resource does not exist."


class ConflictError(AppError):
    status_code = status.HTTP_409_CONFLICT
    code = "CONFLICT"
    message = "The request conflicts with the current state of the resource."


class ServiceUnavailableError(AppError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "SERVICE_UNAVAILABLE"
    message = "A required dependency is unavailable."


class DatabaseError(AppError):
    """PostgreSQL was unreachable or rejected the request.

    Reported as 503 rather than 500: the request may well succeed on retry,
    and the client should be able to tell a dependency outage apart from a
    defect in the application (docs/05_SYSTEM_ARCHITECTURE.md section 33).
    """

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "DATABASE_ERROR"
    message = "The database is currently unavailable. Please retry."


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    """Build a response using the standard error envelope."""
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details or {}}},
    )


# Status codes that carry no useful application-specific code of their own.
_STATUS_CODE_NAMES = {
    status.HTTP_400_BAD_REQUEST: "BAD_REQUEST",
    status.HTTP_401_UNAUTHORIZED: "UNAUTHORIZED",
    status.HTTP_403_FORBIDDEN: "FORBIDDEN",
    status.HTTP_404_NOT_FOUND: "NOT_FOUND",
    status.HTTP_405_METHOD_NOT_ALLOWED: "METHOD_NOT_ALLOWED",
    status.HTTP_409_CONFLICT: "CONFLICT",
    status.HTTP_422_UNPROCESSABLE_CONTENT: "VALIDATION_ERROR",
    status.HTTP_500_INTERNAL_SERVER_ERROR: "INTERNAL_ERROR",
    status.HTTP_503_SERVICE_UNAVAILABLE: "SERVICE_UNAVAILABLE",
}


def register_exception_handlers(app: FastAPI, *, debug: bool) -> None:
    """Attach handlers so every error path returns the standard envelope."""

    @app.exception_handler(AppError)
    async def _handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "Application error: %s", exc.message,
            extra={"error_code": exc.code, "status_code": exc.status_code},
        )
        return error_response(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(StarletteHTTPException)
    async def _handle_http_exception(
        _: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = _STATUS_CODE_NAMES.get(exc.status_code, "HTTP_ERROR")
        message = exc.detail if isinstance(exc.detail, str) else code
        return error_response(exc.status_code, code, message)

    @app.exception_handler(RequestValidationError)
    async def _handle_request_validation(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Field-level problems are safe to return: they describe the caller's
        # own request, not internal state.
        fields = [
            {
                "location": list(err.get("loc", [])),
                "message": err.get("msg", ""),
                "type": err.get("type", ""),
            }
            for err in exc.errors()
        ]
        return error_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "VALIDATION_ERROR",
            "The request contains invalid data.",
            {"fields": fields},
        )

    @app.exception_handler(SQLAlchemyError)
    async def _handle_database_error(
        request: Request, exc: SQLAlchemyError
    ) -> JSONResponse:
        # The driver message can name hosts, users and internal SQL, so it is
        # logged server-side and never returned unless DEBUG is on.
        logger.exception(
            "Database error while processing %s %s", request.method, request.url.path
        )
        details = {"exception": type(exc).__name__} if debug else {}
        return error_response(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            DatabaseError.code,
            DatabaseError.message,
            details,
        )

    @app.exception_handler(Exception)
    async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        # Logged in full server-side; only a generic message goes to the client
        # unless DEBUG is explicitly enabled.
        logger.exception(
            "Unhandled error while processing %s %s", request.method, request.url.path
        )
        details = {"exception": type(exc).__name__, "message": str(exc)} if debug else {}
        return error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "INTERNAL_ERROR",
            "An unexpected error occurred.",
            details,
        )
