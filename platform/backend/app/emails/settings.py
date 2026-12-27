"""The email server settings: stored in `email_settings`, edited by admins (Settings → Email).

The password is encrypted with DEVICE_TOKEN_KEY (`app/core/crypto.py`) and never leaves the
server. The old SMTP_* / EMAIL_FROM variables only seed an empty table (`import_from_env`, at
startup and from the recovery command):

    python -m app.emails.settings clear [--from-env]
"""

import argparse
import asyncio
import logging
from dataclasses import dataclass, field
from typing import Final

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import Unreadable, decrypt, encrypt
from app.core.errors import AppError
from app.emails.models import EmailSettings
from app.emails.validation import validate_sender

log = logging.getLogger(__name__)

EMAIL_NOT_CONFIGURED = AppError.define(
    503, "email_not_configured", "Email is not set up on this platform"
)
# The `.env.example` placeholder: never imported as a real server.
PLACEHOLDER_HOST: Final = "smtp.example.com"
_LOCK: Final = 0x656D61696C  # "email": the advisory lock of the one row


class _Keep:
    """`save(password=KEEP)`: leave the stored password as it is."""


KEEP: Final = _Keep()


@dataclass(frozen=True)
class EmailConfig:
    host: str
    port: int
    security: str  # none, starttls, ssl
    username: str | None
    password: str | None = field(repr=False)  # never in a log or a traceback
    sender: str
    subject_prefix: str = ""
    password_unreadable: bool = False


def usable(config: EmailConfig | None) -> bool:
    """Whether email can be sent: a server, and its password readable when it has a user."""
    if config is None or not config.host:
        return False
    return not (config.username and config.password_unreadable)


async def get_row(db: AsyncSession) -> EmailSettings | None:
    return await db.get(EmailSettings, 1)


async def lock_row(db: AsyncSession) -> EmailSettings | None:
    """The row as it is now, nobody else writing it until this transaction ends.

    An advisory lock, not a row lock: the first save has no row to lock yet.
    """
    await db.execute(select(func.pg_advisory_xact_lock(_LOCK)))
    return await db.get(EmailSettings, 1, populate_existing=True)


def to_config(row: EmailSettings) -> EmailConfig:
    password, unreadable = None, False
    if row.password_encrypted:
        try:
            password = decrypt(row.password_encrypted)
        except Unreadable:
            unreadable = True
            log.warning("The stored SMTP password cannot be decrypted (DEVICE_TOKEN_KEY changed)")
    return EmailConfig(
        host=row.host,
        port=row.port,
        security=row.security,
        username=row.username,
        password=password,
        sender=row.sender,
        subject_prefix=row.subject_prefix,
        password_unreadable=unreadable,
    )


async def load(db: AsyncSession) -> EmailConfig | None:
    """The stored settings, None when there are none."""
    row = await get_row(db)
    return to_config(row) if row else None


async def require(db: AsyncSession) -> EmailConfig:
    """The settings to send with, or 503 email_not_configured."""
    config = await load(db)
    if not usable(config):
        raise EMAIL_NOT_CONFIGURED
    return config


async def require_ready(db: AsyncSession) -> None:
    """503 email_not_configured when no email can be sent: checked before anything is spent or
    saved (the address's emails per hour, a stored code, a new account)."""
    if get_settings().email_backend != "memory":
        await require(db)


async def save(
    db: AsyncSession,
    *,
    host: str,
    port: int,
    security: str,
    username: str | None,
    password: str | _Keep | None,
    sender: str,
    subject_prefix: str = "",
    user_id: int | None,
) -> EmailSettings:
    """Write the one row (committed). `password`: KEEP, "" or None removes it, or a new one."""
    row = await lock_row(db)
    if row is None:
        row = EmailSettings(id=1)
        db.add(row)
    row.host = host
    row.port = port
    row.security = security
    row.username = username or None
    row.sender = sender
    row.subject_prefix = subject_prefix
    if not isinstance(password, _Keep):
        row.password_encrypted = encrypt(password) if password else None
    row.updated_by = user_id
    await db.commit()
    await db.refresh(row)
    return row


async def import_from_env(db: AsyncSession) -> bool:
    """Seed an empty table from SMTP_* / EMAIL_FROM (an upgrade, a fresh dev or e2e database)."""
    if await lock_row(db) is not None:
        return False
    settings = get_settings()
    host = (settings.smtp_host or "").strip()
    if not host or host == "localhost":
        return False
    if host == PLACEHOLDER_HOST:
        log.warning("SMTP_HOST is the example placeholder: email settings not imported")
        return False
    try:
        sender = validate_sender(settings.email_from)
    except ValueError:
        log.warning("EMAIL_FROM is not a valid sender: email settings not imported")
        return False
    await save(
        db,
        host=host,
        port=settings.smtp_port,
        security=settings.smtp_tls,
        username=settings.smtp_user,
        password=settings.smtp_password,
        sender=sender,
        user_id=None,
    )
    log.info("Email settings imported from the environment; manage them in Settings")
    return True


async def clear(db: AsyncSession, *, from_env: bool = False) -> str:
    await lock_row(db)
    await db.execute(delete(EmailSettings))
    await db.commit()
    if from_env:
        if await import_from_env(db):
            return "Email settings cleared and imported from the environment."
        return "Email settings cleared; nothing to import from the environment (email is off)."
    return "Email settings cleared: email is off until an admin sets it in Settings."


async def _main(from_env: bool) -> str:
    import app.models  # noqa: F401 - every table, for the foreign keys
    from app.core.db import get_engine, get_sessionmaker

    try:
        async with get_sessionmaker()() as db:
            return await clear(db, from_env=from_env)
    finally:
        await get_engine().dispose()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m app.emails.settings")
    commands = parser.add_subparsers(dest="command", required=True)
    clear_cmd = commands.add_parser("clear", help="remove the email settings (email off)")
    clear_cmd.add_argument(
        "--from-env", action="store_true", help="then import SMTP_* / EMAIL_FROM at once"
    )
    args = parser.parse_args(argv)
    print(asyncio.run(_main(args.from_env)))


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    main()
