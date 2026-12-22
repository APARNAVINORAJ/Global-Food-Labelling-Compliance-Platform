"""increase free query allowance to 100

Revision ID: e3b7c9d2a4f6
Revises: d1e4f7a9b2c3
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e3b7c9d2a4f6"
down_revision: Union[str, None] = "d1e4f7a9b2c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


OLD_ALLOWANCE = 5
NEW_ALLOWANCE = 100


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE user_usage "
            "SET query_allowance = :new_allowance "
            "WHERE query_allowance = :old_allowance"
        ).bindparams(
            new_allowance=NEW_ALLOWANCE,
            old_allowance=OLD_ALLOWANCE,
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE user_usage "
            "SET query_allowance = :old_allowance "
            "WHERE query_allowance = :new_allowance"
        ).bindparams(
            old_allowance=OLD_ALLOWANCE,
            new_allowance=NEW_ALLOWANCE,
        )
    )
