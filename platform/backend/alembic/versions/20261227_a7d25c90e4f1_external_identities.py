"""SSO accounts and their identities

Revision ID: a7d25c90e4f1
Revises: c3f8a15e2d94
Create Date: 2026-12-27 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7d25c90e4f1"
down_revision: str | None = "c3f8a15e2d94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _methods(allowed: str) -> None:
    # By hand: Alembic does not see changes in check constraints.
    op.drop_constraint(op.f("ck_users_authmethod"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_authmethod"), "users", f"auth_method IN ({allowed})")


def upgrade() -> None:
    op.create_table(
        "external_identities",
        sa.Column("user_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("issuer", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_external_identities_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_external_identities")),
        sa.UniqueConstraint("issuer", "subject", name=op.f("uq_external_identities_issuer")),
    )
    _methods("'otp', 'password', 'sso'")


def downgrade() -> None:
    # They have no password: the code proves that the email is theirs.
    op.execute("UPDATE users SET auth_method = 'otp' WHERE auth_method = 'sso'")
    op.execute("DELETE FROM sign_in_methods WHERE method = 'sso'")
    _methods("'otp', 'password'")
    op.drop_table("external_identities")
