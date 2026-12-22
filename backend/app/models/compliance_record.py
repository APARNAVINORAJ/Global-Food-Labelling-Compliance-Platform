import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.database import Base


class ComplianceRecord(Base):
    __tablename__ = "compliance_records"

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )

    user_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    country_code: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )

    label_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    compliance_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    summary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    issues_json: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="[]",
    )

    sources_json: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="[]",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    def get_issues(self) -> list:
        return json.loads(self.issues_json)

    def get_sources(self) -> list:
        return json.loads(self.sources_json)