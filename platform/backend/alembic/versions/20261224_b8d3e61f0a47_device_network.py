"""device_network: the networks to scan and the address for the boards, edited in Settings

Revision ID: b8d3e61f0a47
Revises: d2b7f04e9c61
Create Date: 2026-12-24 16:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8d3e61f0a47"
down_revision: str | None = "d2b7f04e9c61"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "device_network",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("scan_ranges", sa.Text(), nullable=False),
        sa.Column("device_base_url", sa.String(length=48), nullable=False),
        sa.Column("address_revision", sa.BigInteger(), server_default="0", nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("updated_by", sa.Integer(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_device_network_single_row")),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name=op.f("fk_device_network_updated_by_users"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_network")),
    )
    for column in ("hub_evaluated", "hub_confirmed"):
        op.add_column(
            "devices", sa.Column(column, sa.BigInteger(), server_default="0", nullable=False)
        )


def downgrade() -> None:
    op.drop_column("devices", "hub_confirmed")
    op.drop_column("devices", "hub_evaluated")
    op.drop_table("device_network")
