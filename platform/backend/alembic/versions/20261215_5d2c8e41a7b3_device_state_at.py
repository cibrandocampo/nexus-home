"""device state_at

Revision ID: 5d2c8e41a7b3
Revises: 1804c5f3d8b8
Create Date: 2026-12-15 10:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5d2c8e41a7b3"
down_revision: str | None = "1804c5f3d8b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("devices", sa.Column("state_at", sa.DateTime(timezone=True), nullable=True))
    # Until now every stored state was read at the last answer: the best estimate there is.
    op.execute("UPDATE devices SET state_at = last_seen_at WHERE state IS NOT NULL")


def downgrade() -> None:
    op.drop_column("devices", "state_at")
