"""Typed application configuration.

Configuration comes from environment variables (or a local .env file) and is
validated once at startup. Invalid or missing required configuration fails
loudly rather than falling back to an unsafe default.

Reference: docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 5, 7, 23, 24, 57, 58
"""

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

AppEnv = Literal["development", "testing", "demo", "production"]

# Only PostgreSQL is supported. docs/06_DATA_MODEL.md section 53 names
# PostgreSQL as the persistence system; substituting SQLite would silently
# change documented product behaviour.
_SUPPORTED_DB_SCHEMES = ("postgresql://", "postgresql+psycopg://")


class ConfigurationError(RuntimeError):
    """Raised when configuration is missing or invalid at startup."""


class Settings(BaseSettings):
    """Validated application settings."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # -- Application ------------------------------------------------------
    app_name: str = "TestSentinel AI"
    api_v1_prefix: str = "/api/v1"
    app_env: AppEnv = "development"
    debug: bool = False
    demo_mode: bool = False
    log_level: str = "INFO"

    # -- Database (required) ----------------------------------------------
    database_url: str = Field(
        default="",
        description="PostgreSQL connection URL. Required; no fallback engine.",
    )
    # An external dependency must never block indefinitely
    # (docs/14_DEPLOYMENT_AND_CONFIGURATION.md section 39).
    database_connect_timeout_seconds: int = Field(default=5, ge=1, le=60)

    # -- Ingestion / artifact storage --------------------------------------
    # Uploads are bounded so a single request cannot exhaust memory or disk
    # (docs/09_INGESTION_AND_PARSING.md section 7).
    max_upload_size_bytes: int = Field(default=25 * 1024 * 1024, ge=1024)
    # Root for stored source artifacts. Files are written under a generated
    # id, never under a caller-supplied name
    # (docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 36, 37).
    artifact_storage_dir: str = "storage"

    # -- Historical intelligence -------------------------------------------
    # The recent-history window. docs/08_FLAKINESS_ENGINE.md sections 14 and 35
    # set it at the latest 10 valid executions and say the size may be
    # configured; the default here is that documented number.
    history_recent_window: int = Field(default=10, ge=1, le=1000)
    # Minimum valid executions before a stability assessment is meaningful
    # (docs/08_FLAKINESS_ENGINE.md section 5, "should be configurable").
    # Phase 5 only reports whether the threshold is met; the flakiness engine
    # in Phase 6 is what acts on it.
    history_minimum_valid_executions: int = Field(default=5, ge=1, le=1000)
    # Upper bound on historical failures returned in one historical view, so a
    # test with a long failure history cannot produce an unbounded response.
    # The complete list stays available through the paginated failures
    # endpoint (docs/10_API_SPECIFICATION.md section 48).
    history_max_related_failures: int = Field(default=20, ge=1, le=100)

    # -- Flakiness engine ---------------------------------------------------
    # Lower bounds of the MODERATE, HIGH and CRITICAL score bands. The
    # documented defaults are 20 / 40 / 60, and section 10 requires them to be
    # configurable without changing the data model
    # (docs/08_FLAKINESS_ENGINE.md section 10).
    #
    # The minimum-history and recent-window sizes are NOT repeated here: the
    # engine reads history_minimum_valid_executions and history_recent_window
    # above, so the window it scores can never differ from the window
    # historical intelligence displays.
    flakiness_moderate_threshold: Decimal = Field(
        default=Decimal("20"), gt=0, le=100
    )
    flakiness_high_threshold: Decimal = Field(default=Decimal("40"), gt=0, le=100)
    flakiness_critical_threshold: Decimal = Field(
        default=Decimal("60"), gt=0, le=100
    )

    # -- Server / CORS -----------------------------------------------------
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    cors_allowed_origins: str = "http://localhost:5173"

    # -- AI provider (optional) ---------------------------------------------
    ai_provider: str | None = None
    ai_model: str | None = None
    # Every provider key is a SecretStr: it is excluded from repr and from
    # model_dump, and is registered for log redaction in secret_values below.
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    # An external call must never block indefinitely, and must produce an
    # explicit failure state when it exceeds its budget
    # (docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 38, 39).
    #
    # 90 seconds: a model that reasons before answering can legitimately take
    # longer than a minute on a failure with rich evidence. It stays below
    # the frontend's 120-second wait for this request, so the backend always
    # records the outcome before the browser gives up on it.
    ai_request_timeout_seconds: float = Field(default=90.0, gt=0, le=600)
    # The ceiling on everything the model generates for one analysis. Current
    # Claude models think before answering and that thinking is counted
    # against this same limit, so it must cover reasoning plus the JSON
    # answer; 4096 truncated real responses mid-document. 16000 is the
    # documented ceiling for a non-streaming request.
    ai_max_output_tokens: int = Field(default=16000, ge=256, le=32000)
    # Bounds on how much of a failure's history reaches the model. Context is
    # controlled rather than maximal (docs/07_AI_ARCHITECTURE.md section 64).
    ai_max_evidence_items: int = Field(default=12, ge=1, le=100)
    ai_max_historical_failures: int = Field(default=5, ge=0, le=50)

    # -- Jira (optional) ---------------------------------------------------
    # docs/12_JIRA INTEGRATION.md section 8 leaves the authentication
    # mechanism to the deployment, and docs/14 section 7 names a single
    # JIRA_AUTHENTICATION_CONFIGURATION without fixing its shape. These two
    # settings are that configuration for Jira Cloud, whose documented REST
    # mechanism is HTTP Basic with an account email and an API token. The
    # token is a SecretStr and is registered for log redaction below.
    jira_base_url: str | None = None
    jira_project_key: str | None = None
    jira_user_email: str | None = None
    jira_api_token: SecretStr | None = None
    # docs/12 section 11 names Bug as the default issue type while allowing
    # the configured project to require another.
    jira_issue_type: str = "Bug"
    # An external call must never block indefinitely
    # (docs/14 sections 38, 39).
    jira_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    # -- Validators --------------------------------------------------------
    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        normalized = value.strip().upper()
        if normalized not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {sorted(allowed)}")
        return normalized

    @field_validator("ai_provider")
    @classmethod
    def _validate_ai_provider(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = value.strip().lower()
        # Kept in step with SUPPORTED_PROVIDERS in app.ai.providers, which a
        # test asserts. Not imported from there: config must not depend on the
        # AI package, which imports config.
        if normalized not in {"anthropic", "openai", "gemini"}:
            raise ValueError(
                "AI_PROVIDER must be one of 'anthropic', 'openai' or "
                "'gemini' when set"
            )
        return normalized

    @field_validator(
        "ai_model", "jira_base_url", "jira_project_key", "jira_user_email"
    )
    @classmethod
    def _blank_to_none(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip()

    @field_validator("jira_issue_type")
    @classmethod
    def _default_issue_type(cls, value: str) -> str:
        """A blank setting falls back to the documented default rather than
        submitting an empty issue type (docs/12 section 11)."""
        return value.strip() or "Bug"

    # -- Derived helpers ---------------------------------------------------
    @property
    def cors_origins(self) -> list[str]:
        """CORS origins as a list, parsed from the comma-separated setting."""
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def is_production_like(self) -> bool:
        return self.app_env == "production"

    @property
    def ai_configured(self) -> bool:
        """True only when a provider, a model, and its matching key are set.

        This reports configuration presence. It is NOT a connectivity check
        and must never be presented as a verified connection.
        """
        # Derived from the same check that explains a gap, so the status
        # and its explanation can never disagree. A key that is present but
        # blank ("ANTHROPIC_API_KEY=" copied from .env.example) is a missing
        # key: the provider refuses to start with it, so readiness must not
        # report it as configured.
        return self.ai_configuration_gap() is None

    def ai_configuration_gap(self) -> str | None:
        """What is missing for AI to count as configured, in operator terms.

        None when :attr:`ai_configured` is true. Names variables only, never
        a value, so it is safe to show in status responses
        (docs/14 sections 10, 70).
        """
        if self.ai_provider is None:
            return (
                "AI_PROVIDER is not set. Set it to anthropic, openai or "
                "gemini, together with that provider's API key."
            )
        key_variable = {
            "anthropic": "ANTHROPIC_API_KEY",
            "openai": "OPENAI_API_KEY",
            "gemini": "GEMINI_API_KEY",
        }[self.ai_provider]
        key = getattr(self, key_variable.lower())
        if key is None or not key.get_secret_value().strip():
            return (
                f"AI_PROVIDER is {self.ai_provider} but {key_variable} is not "
                "set."
            )
        if self.ai_model is None:
            return "AI_MODEL is not set."
        return None

    def jira_configuration_gap(self) -> str | None:
        """What is missing or invalid for Jira, naming variables only.

        None when :attr:`jira_configured` is true. The token and email are
        reported as present or absent, never echoed.
        """
        required = {
            "JIRA_BASE_URL": self.jira_base_url,
            "JIRA_PROJECT_KEY": self.jira_project_key,
            "JIRA_USER_EMAIL": self.jira_user_email,
            "JIRA_API_TOKEN": (
                self.jira_api_token.get_secret_value().strip() or None
                if self.jira_api_token is not None
                else None
            ),
        }
        missing = [name for name, value in required.items() if value is None]
        if missing:
            return "Not set: " + ", ".join(missing) + "."
        problem = _jira_url_problem(self.jira_base_url)
        if problem:
            return problem
        return None

    @property
    def jira_configured(self) -> bool:
        """True when every setting a Jira call needs is present.

        Configuration presence only — never a verified connection. A
        configured integration is reported as configured, and only an actual
        successful check may report it as connected
        (docs/12_JIRA INTEGRATION.md section 6).
        """
        # An invalid base URL counts as not configured: a request to it
        # could only fail, and that failure would otherwise be reported as
        # "Jira could not be reached", which sends the operator looking for
        # an outage instead of a typo (docs/13 section 50, "Invalid URL").
        return self.jira_configuration_gap() is None

    def secret_values(self) -> list[str]:
        """Concrete secret strings, for log redaction."""
        secrets: list[str] = []
        for candidate in (
            self.anthropic_api_key,
            self.openai_api_key,
            self.gemini_api_key,
            self.jira_api_token,
        ):
            if candidate is not None:
                value = candidate.get_secret_value()
                if value:
                    secrets.append(value)
        # The database URL embeds a password; redact the whole URL.
        if self.database_url:
            secrets.append(self.database_url)
        return secrets


def _jira_url_problem(url: str | None) -> str | None:
    """Why a Jira base URL cannot be used, or None if it can.

    Only the shape is checked - an absolute http(s) URL with a host. Whether
    anything answers there is for the connection test to establish.
    """
    from urllib.parse import urlsplit

    if url is None:
        return None
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        return (
            "JIRA_BASE_URL must be an absolute URL such as "
            "https://your-domain.atlassian.net."
        )
    if parts.path.rstrip("/") not in {"", "/"} and "/rest/" in parts.path:
        return (
            "JIRA_BASE_URL must be the site address only (for example "
            "https://your-domain.atlassian.net), without a /rest/ API path."
        )
    return None


def validate_settings(settings: Settings) -> None:
    """Validate cross-field startup requirements.

    Raises ConfigurationError with an actionable message. The application must
    not start pretending to be fully operational when required configuration
    is absent.
    """
    problems: list[str] = []

    if not settings.database_url.strip():
        problems.append(
            "DATABASE_URL is not set. TestSentinel AI requires PostgreSQL and "
            "has no fallback database. Copy .env.example to .env and set "
            "DATABASE_URL."
        )
    elif not settings.database_url.startswith(_SUPPORTED_DB_SCHEMES):
        problems.append(
            "DATABASE_URL must be a PostgreSQL URL "
            "(postgresql:// or postgresql+psycopg://). Other database engines "
            "are not supported."
        )

    # Caught at startup rather than on the first flakiness request, so a
    # misconfigured deployment fails loudly instead of serving one bad score.
    if not (
        0
        < settings.flakiness_moderate_threshold
        < settings.flakiness_high_threshold
        < settings.flakiness_critical_threshold
        <= 100
    ):
        problems.append(
            "Flakiness level thresholds must increase strictly and stay "
            "within (0, 100]: FLAKINESS_MODERATE_THRESHOLD < "
            "FLAKINESS_HIGH_THRESHOLD < FLAKINESS_CRITICAL_THRESHOLD. Got "
            f"{settings.flakiness_moderate_threshold}, "
            f"{settings.flakiness_high_threshold}, "
            f"{settings.flakiness_critical_threshold}."
        )

    if settings.is_production_like:
        if settings.debug:
            problems.append("DEBUG must be false when APP_ENV=production.")
        if "*" in settings.cors_origins:
            problems.append(
                "CORS_ALLOWED_ORIGINS must list explicit origins when "
                "APP_ENV=production; wildcard access is not permitted."
            )
        if settings.demo_mode:
            problems.append(
                "DEMO_MODE must be false when APP_ENV=production so demo data "
                "cannot leak into a real environment."
            )

    if problems:
        raise ConfigurationError(
            "Invalid TestSentinel AI configuration:\n  - "
            + "\n  - ".join(problems)
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings instance."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear the settings cache. Used by tests that alter the environment."""
    get_settings.cache_clear()
