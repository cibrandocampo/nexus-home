"""device push

Revision ID: 9b7e3f02c6d1
Revises: 5d2c8e41a7b3
Create Date: 2026-12-15 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9b7e3f02c6d1"
down_revision: str | None = "5d2c8e41a7b3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "devices",
        sa.Column("push_capable", sa.Boolean(), server_default="false", nullable=False),
    )
    op.add_column("devices", sa.Column("push_state", sa.String(length=16), nullable=True))
    op.add_column("devices", sa.Column("push_fails", sa.Integer(), nullable=True))
    op.create_table(
        "platform_instance",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("instance_id", sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_platform_instance")),
    )


def downgrade() -> None:
    op.drop_table("platform_instance")
    op.drop_column("devices", "push_fails")
    op.drop_column("devices", "push_state")
    op.drop_column("devices", "push_capable")
