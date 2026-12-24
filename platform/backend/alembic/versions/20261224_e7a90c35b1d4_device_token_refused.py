"""device token_refused

Revision ID: e7a90c35b1d4
Revises: c41f6a8d2e57
Create Date: 2026-12-24 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e7a90c35b1d4"
down_revision: str | None = "c41f6a8d2e57"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "devices",
        sa.Column("token_refused", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("devices", "token_refused")
