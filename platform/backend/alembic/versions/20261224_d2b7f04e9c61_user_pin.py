"""user_pin

Revision ID: d2b7f04e9c61
Revises: e5a91c3d7b20
Create Date: 2026-12-24 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d2b7f04e9c61"
down_revision: str | None = "e5a91c3d7b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("pin_hash", sa.String(length=100), nullable=True))
    op.add_column(
        "users", sa.Column("pin_failures", sa.Integer(), server_default="0", nullable=False)
    )


def downgrade() -> None:
    op.drop_column("users", "pin_failures")
    op.drop_column("users", "pin_hash")
