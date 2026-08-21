"""Standard API error envelope and secret redaction in logs."""

from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
    ValidationFailedError,
    register_exception_handlers,
)
from app.core.logging import REDACTED, SecretRedactingFilter


def _assert_envelope(payload: dict) -> dict:
    assert set(payload) == {"error"}
    error = payload["error"]
    assert set(error) == {"code", "message", "details"}
    assert isinstance(error["code"], str) and error["code"]
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["details"], dict)
    return error


def _app(*, debug: bool = False) -> FastAPI:
    app = FastAPI()
    register_exception_handlers(app, debug=debug)

    @app.get("/not-found")
    def _not_found():
        raise NotFoundError("The requested failure does not exist.", code="FAILURE_NOT_FOUND")

    @app.get("/conflict")
    def _conflict():
        raise ConflictError()

    @app.get("/invalid")
    def _invalid():
        raise ValidationFailedError(details={"field": "classification"})

    @app.get("/unavailable")
    def _unavailable():
        raise ServiceUnavailableError("PostgreSQL is not reachable.")

    @app.get("/boom")
    def _boom():
        raise RuntimeError("password=hunter2 leaked from an internal call")

    @app.get("/items/{item_id}")
    def _typed(item_id: int):
        return {"item_id": item_id}

    return app


class TestErrorEnvelope:
    @pytest.mark.parametrize(
        ("path", "status_code", "code"),
        [
            ("/not-found", 404, "FAILURE_NOT_FOUND"),
            ("/conflict", 409, "CONFLICT"),
            ("/invalid", 422, "VALIDATION_ERROR"),
            ("/unavailable", 503, "SERVICE_UNAVAILABLE"),
        ],
    )
    def test_app_errors_use_the_standard_shape(
        self, path: str, status_code: int, code: str
    ) -> None:
        client = TestClient(_app(), raise_server_exceptions=False)
        response = client.get(path)
        assert response.status_code == status_code
        assert _assert_envelope(response.json())["code"] == code

    def test_unknown_route_uses_the_standard_shape(self) -> None:
        client = TestClient(_app(), raise_server_exceptions=False)
        response = client.get("/no-such-route")
        assert response.status_code == 404
        assert _assert_envelope(response.json())["code"] == "NOT_FOUND"

    def test_request_validation_returns_field_details(self) -> None:
        client = TestClient(_app(), raise_server_exceptions=False)
        response = client.get("/items/not-an-integer")
        assert response.status_code == 422
        error = _assert_envelope(response.json())
        assert error["code"] == "VALIDATION_ERROR"
        assert error["details"]["fields"]
        assert "item_id" in str(error["details"]["fields"])

    def test_custom_details_are_preserved(self) -> None:
        client = TestClient(_app(), raise_server_exceptions=False)
        error = _assert_envelope(client.get("/invalid").json())
        assert error["details"] == {"field": "classification"}


class TestUnexpectedErrors:
    def test_internal_detail_is_hidden_when_debug_is_off(self) -> None:
        client = TestClient(_app(debug=False), raise_server_exceptions=False)
        response = client.get("/boom")
        assert response.status_code == 500
        error = _assert_envelope(response.json())
        assert error["code"] == "INTERNAL_ERROR"
        assert error["details"] == {}
        # The internal message must not reach the caller.
        assert "hunter2" not in response.text

    def test_detail_is_included_when_debug_is_on(self) -> None:
        client = TestClient(_app(debug=True), raise_server_exceptions=False)
        error = _assert_envelope(client.get("/boom").json())
        assert error["details"]["exception"] == "RuntimeError"


class TestAppErrorDefaults:
    def test_subclass_defaults_are_used(self) -> None:
        error = NotFoundError()
        assert error.status_code == 404
        assert error.code == "NOT_FOUND"
        assert error.details == {}

    def test_base_error_defaults_to_internal(self) -> None:
        error = AppError()
        assert error.status_code == 500
        assert error.code == "INTERNAL_ERROR"


class TestSecretRedaction:
    def test_known_secret_values_are_replaced(self) -> None:
        redactor = SecretRedactingFilter(["super-secret-key-value"])
        assert "super-secret-key-value" not in redactor.redact(
            "calling provider with super-secret-key-value"
        )

    def test_database_url_credentials_are_replaced(self) -> None:
        redactor = SecretRedactingFilter([])
        result = redactor.redact(
            "connecting to postgresql+psycopg://admin:hunter2@localhost:5432/db"
        )
        assert "hunter2" not in result
        assert REDACTED in result

    @pytest.mark.parametrize(
        "message",
        [
            "api_key=abcdef123456",
            "token: abcdef123456",
            'Authorization="abcdef123456"',
            "password=abcdef123456",
        ],
    )
    def test_sensitive_key_patterns_are_replaced(self, message: str) -> None:
        assert "abcdef123456" not in SecretRedactingFilter([]).redact(message)

    def test_filter_redacts_formatted_log_arguments(self) -> None:
        redactor = SecretRedactingFilter(["super-secret-key-value"])
        record = logging.LogRecord(
            name="test", level=logging.INFO, pathname=__file__, lineno=1,
            msg="using key %s", args=("super-secret-key-value",), exc_info=None,
        )
        assert redactor.filter(record) is True
        assert "super-secret-key-value" not in record.getMessage()
        assert REDACTED in record.getMessage()

    def test_ordinary_messages_are_untouched(self) -> None:
        message = "Ingested test run 104 with 20 failures"
        assert SecretRedactingFilter([]).redact(message) == message
