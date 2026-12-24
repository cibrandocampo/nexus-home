"""device boot_id

Revision ID: b3d5f1a7c920
Revises: e7a90c35b1d4
Create Date: 2026-12-24 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3d5f1a7c920"
down_revision: str | None = "e7a90c35b1d4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("devices", sa.Column("boot_id", sa.String(length=8), nullable=True))


def downgrade() -> None:
    op.drop_column("devices", "boot_id")
