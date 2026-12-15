"""device push_target

Revision ID: c41f6a8d2e57
Revises: 9b7e3f02c6d1
Create Date: 2026-12-16 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c41f6a8d2e57"
down_revision: str | None = "9b7e3f02c6d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "devices",
        sa.Column("push_target", sa.String(length=16), server_default="none", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("devices", "push_target")
