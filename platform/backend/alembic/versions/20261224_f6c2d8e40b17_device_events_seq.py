"""device events seq

Revision ID: f6c2d8e40b17
Revises: b3d5f1a7c920
Create Date: 2026-12-24 15:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f6c2d8e40b17"
down_revision: str | None = "b3d5f1a7c920"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("device_boots", sa.Column("board_boot_id", sa.String(length=8), nullable=True))
    op.add_column(
        "device_boots",
        sa.Column("last_seq", sa.BigInteger(), server_default="0", nullable=False),
    )
    op.alter_column("device_boots", "started_at", nullable=True)
    op.drop_column("device_boots", "last_uptime_s")
    op.drop_column("device_boots", "last_read_at")
    op.create_index(
        "ix_device_boots_device_pk_board", "device_boots", ["device_pk", "board_boot_id"]
    )
    op.add_column("device_events", sa.Column("seq", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("device_events", "seq")
    op.drop_index("ix_device_boots_device_pk_board", table_name="device_boots")
    # An uptime no board reaches: platform 1.2 takes the next read for a restart, and opens a boot
    # of its own instead of comparing its log with entries stored by other rules.
    op.add_column(
        "device_boots",
        sa.Column("last_uptime_s", sa.Integer(), server_default="2147483647", nullable=False),
    )
    op.add_column(
        "device_boots",
        sa.Column(
            "last_read_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.alter_column("device_boots", "last_uptime_s", server_default=None)
    op.alter_column("device_boots", "last_read_at", server_default=None)
    op.execute("UPDATE device_boots SET started_at = now() WHERE started_at IS NULL")
    op.alter_column("device_boots", "started_at", nullable=False)
    op.drop_column("device_boots", "last_seq")
    op.drop_column("device_boots", "board_boot_id")
