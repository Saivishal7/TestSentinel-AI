"""External integration configuration and verified state.

The status column records what has actually been verified. CONNECTED may only
be written after a real connection check succeeded - the presence of
configuration alone means NOT_CONFIGURED or DISCONNECTED, never CONNECTED
(docs/06_DATA_MODEL.md section 31; docs/12_JIRA INTEGRATION.md section 6).

No secrets are stored here. Credentials come from secure configuration, and
`configuration_metadata` is for non-sensitive settings only, such as a project
key or default issue type (docs/06_DATA_MODEL.md section 30.2).

Reference: docs/06_DATA_MODEL.md sections 30, 31
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    DateTime,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.models.base import DemoDataMixin, TimestampMixin, UUIDPrimaryKeyMixin
from app.db.models.enums import IntegrationStatus, IntegrationType
from app.db.session import Base


class Integration(UUIDPrimaryKeyMixin, TimestampMixin, DemoDataMixin, Base):
    """Configuration and last-verified state of one external system."""

    __tablename__ = "integrations"

    integration_type: Mapped[IntegrationType] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[IntegrationStatus] = mapped_column(
        nullable=False, default=IntegrationStatus.NOT_CONFIGURED
    )

    # Non-secret settings only. Never an API token, password or private key.
    configuration_metadata: Mapped[dict[str, Any] | None] = mapped_column(JSONB)

    last_connection_test_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    last_connection_error: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        UniqueConstraint(
            "integration_type", "name", name="uq_integrations_type_name"
        ),
        Index("ix_integrations_status", "status"),
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Integration {self.integration_type} {self.status}>"
