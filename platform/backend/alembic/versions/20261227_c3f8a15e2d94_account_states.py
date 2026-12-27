"""account states and what each sign-in method allows; role none goes away

Revision ID: c3f8a15e2d94
Revises: b8d3e61f0a47
Create Date: 2026-12-27 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c3f8a15e2d94"
down_revision: str | None = "b8d3e61f0a47"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "sign_in_methods",
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        # `sso` is accepted already: nothing writes it until signing in with a provider exists.
        sa.CheckConstraint(
            "method IN ('sso', 'otp', 'password')", name=op.f("ck_sign_in_methods_method")
        ),
        sa.CheckConstraint(
            "level IN ('off', 'login', 'signup', 'signup_access')",
            name=op.f("ck_sign_in_methods_level"),
        ),
        sa.CheckConstraint(
            "method <> 'password' OR level IN ('off', 'login')",
            name=op.f("ck_sign_in_methods_no_registration_with_password"),
        ),
        sa.PrimaryKeyConstraint("method", name=op.f("pk_sign_in_methods")),
    )
    for column in ("signup_pending", "setup_pending"):
        op.add_column(
            "users", sa.Column(column, sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    op.add_column("users", sa.Column("approval_requested_at", sa.DateTime(timezone=True)))

    # An old session must not come back when the account is approved.
    op.execute(
        "UPDATE refresh_tokens SET revoked_at = now() WHERE revoked_at IS NULL"
        " AND user_id IN (SELECT id FROM users WHERE role = 'none')"
    )
    op.execute(
        "UPDATE users SET signup_pending = true, is_active = false WHERE role = 'none'"
        " AND is_active AND email_verified_at IS NULL AND auth_method = 'otp'"
    )
    op.execute(
        "UPDATE users SET approval_requested_at = created_at, is_active = false"
        " WHERE role = 'none' AND is_active"
    )
    op.execute("UPDATE users SET role = 'user' WHERE role = 'none'")
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_role"), "users", "role IN ('user', 'admin')")
    op.drop_column("users", "email_verified_at")


def downgrade() -> None:
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True)))
    # Version 1.5.0 deletes the old accounts without permissions whose email was never verified:
    # only the registrations nobody confirmed, not the people waiting.
    op.execute(
        "UPDATE users SET email_verified_at = created_at"
        " WHERE is_active OR NOT signup_pending OR auth_method <> 'otp'"
    )
    op.drop_constraint(op.f("ck_users_role"), "users", type_="check")
    op.create_check_constraint(op.f("ck_users_role"), "users", "role IN ('none', 'user', 'admin')")
    op.execute(
        "UPDATE users SET role = 'none', is_active = true WHERE NOT is_active"
        " AND (signup_pending OR approval_requested_at IS NOT NULL)"
    )
    op.drop_column("users", "approval_requested_at")
    op.drop_column("users", "setup_pending")
    op.drop_column("users", "signup_pending")
    op.drop_table("sign_in_methods")
