"""One account of each kind from 1.5.0 to this version and back."""

import asyncio

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.core.db import get_engine

V1_5_0 = "b8d3e61f0a47"
# name: role, active, method, email verified, ever signed in
ACCOUNTS = {
    "admin": ("admin", True, "password", True, True),
    "user": ("user", True, "otp", True, True),
    "confirmed": ("none", True, "otp", True, True),
    "with-password": ("none", True, "password", False, False),
    "never-confirmed": ("none", True, "otp", False, False),
    "disabled": ("none", False, "otp", True, True),
}
# What the clean-up of 1.5.0 deletes (`core/scheduler.py` there), without the age.
CLEANED_BY_1_5_0 = (
    "SELECT email FROM users WHERE role = 'none' AND email_verified_at IS NULL"
    " AND last_login_at IS NULL AND auth_method = 'otp' AND is_active"
)


async def _run(statement: str, **params):
    async with get_engine().begin() as conn:
        result = await conn.execute(text(statement), params)
        return result.all() if result.returns_rows else None


async def test_accounts_survive_the_upgrade_and_going_back():
    config = Config("alembic.ini")
    await asyncio.to_thread(command.downgrade, config, V1_5_0)
    try:
        for name, (role, active, method, verified, signed_in) in ACCOUNTS.items():
            await _run(
                "INSERT INTO users (email, first_name, last_name, role, is_active, auth_method,"
                " password_hash, language, theme, created_at, email_verified_at, last_login_at)"
                " VALUES (:email, '', '', :role, :active, :method, :hash, 'en', 'system',"
                " '2026-12-01T10:00:00Z', CASE WHEN :verified THEN now() END,"
                " CASE WHEN :signed_in THEN now() END)",
                email=name,
                role=role,
                active=active,
                method=method,
                hash="a hash" if method == "password" else None,
                verified=verified,
                signed_in=signed_in,
            )
            await _run(
                "INSERT INTO refresh_tokens (user_id, family_id, token_hash, expires_at)"
                " SELECT id, gen_random_uuid(), email, now() + interval '1 day' FROM users"
                " WHERE email = :email",
                email=name,
            )

        await asyncio.to_thread(command.upgrade, config, "head")

        rows = await _run(
            "SELECT u.email, role, is_active, signup_pending,"
            " approval_requested_at = u.created_at, setup_pending, password_hash,"
            " t.revoked_at IS NULL FROM users u JOIN refresh_tokens t ON t.user_id = u.id"
        )
        assert {row[0]: tuple(row[1:]) for row in rows} == {
            "admin": ("admin", True, False, None, False, "a hash", True),
            "user": ("user", True, False, None, False, None, True),
            "confirmed": ("user", False, False, True, False, None, False),
            "with-password": ("user", False, False, True, False, "a hash", False),
            "never-confirmed": ("user", False, True, None, False, None, False),
            "disabled": ("user", False, False, None, False, None, False),
        }
        # Registered with this version, and waiting: never had a session.
        await _run(
            "INSERT INTO users (email, first_name, last_name, role, is_active, auth_method,"
            " language, theme, approval_requested_at)"
            " VALUES ('waiting', '', '', 'user', false, 'otp', 'en', 'system', now())"
        )

        await asyncio.to_thread(command.downgrade, config, V1_5_0)

        assert {
            row[0]: tuple(row[1:]) for row in await _run("SELECT email, role, is_active FROM users")
        } == {
            "admin": ("admin", True),
            "user": ("user", True),
            "confirmed": ("none", True),
            "with-password": ("none", True),
            "never-confirmed": ("none", True),
            "waiting": ("none", True),
            "disabled": ("user", False),
        }
        assert await _run(CLEANED_BY_1_5_0) == [("never-confirmed",)]
    finally:
        await asyncio.to_thread(command.upgrade, config, "head")
