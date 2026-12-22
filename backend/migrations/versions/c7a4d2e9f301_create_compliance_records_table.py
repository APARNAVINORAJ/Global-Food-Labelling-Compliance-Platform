"""create compliance records table

Revision ID: c7a4d2e9f301
Revises: 8d2f5c1a7b9e
Create Date: 2026-09-14
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7a4d2e9f301"
down_revision: Union[str, None] = "8d2f5c1a7b9e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "compliance_records",
        sa.Column(
            "id",
            sa.String(length=36),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.String(length=36),
            nullable=False,
        ),
        sa.Column(
            "country_code",
            sa.String(length=10),
            nullable=False,
        ),
        sa.Column(
            "label_text",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "compliance_status",
            sa.String(length=30),
            nullable=False,
        ),
        sa.Column(
            "summary",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "issues_json",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "sources_json",
            sa.Text(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index(
        op.f("ix_compliance_records_user_id"),
        "compliance_records",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_compliance_records_user_id"),
        table_name="compliance_records",
    )

    op.drop_table("compliance_records")