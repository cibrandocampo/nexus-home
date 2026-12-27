"""The link with which people set their own password: nobody else ever knows it.

A signed token, void after three days and as soon as the password or the email changes, or the
person signs in. It travels after the `#`, which browsers do not send, so no server writes it in
its logs.
"""

import logging

import aiosmtplib
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import sessions
from app.auth.models import FailedLogin
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import (
    hash_password_async,
    hash_token,
    read_signed,
    sign,
    validate_password,
)
from app.emails import settings as email_settings
from app.emails.sender import send_email
from app.users.models import AccountState, AuthMethod, User

log = logging.getLogger(__name__)

PURPOSE = "password-link"
VALID_SECONDS = 3 * 86400

INVALID_LINK = AppError.define(400, "invalid_link", "This link is not valid any more")
NO_SITE_URL = AppError.define(409, "no_site_url", "SITE_URL is not set: a link would lead nowhere")


def can_use_link(user: User) -> bool:
    return user.auth_method is AuthMethod.password and user.state in (
        AccountState.active,
        AccountState.unfinished,
    )


def _fingerprint(user: User) -> str:
    """Changes when the link has to stop working."""
    last_login = user.last_login_at.timestamp() if user.last_login_at else None
    return hash_token(f"{user.password_hash}\n{user.email}\n{last_login}")


def link_path(user: User) -> str:
    claims = {"sub": str(user.id), "fingerprint": _fingerprint(user)}
    return f"/activate#{sign(PURPOSE, claims, VALID_SECONDS)}"


def link_for(user: User) -> str:
    return get_settings().site_url.rstrip("/") + link_path(user)


async def require_can_send(db: AsyncSession) -> None:
    """Refuse before anything is saved if the link could not be sent, or would lead nowhere."""
    settings = get_settings()
    if (
        settings.env == "production"
        and settings.site_url == Settings.model_fields["site_url"].default
    ):
        raise NO_SITE_URL
    await email_settings.require_ready(db)


async def send_link(db: AsyncSession, user: User) -> bool:
    """Email the link. False if it could not be sent: the account is saved already."""
    context = {
        "link": link_for(user),
        "activation": user.state is AccountState.unfinished,
        "first_name": user.first_name,
    }
    try:
        await send_email(db, user.email, "set_password", user.language.value, context)
    except (aiosmtplib.SMTPException, OSError, AppError) as exc:
        log.warning("Password link not sent (user %s): %s", user.id, type(exc).__name__)
        return False
    return True


async def set_password(db: AsyncSession, token: str, password: str) -> User:
    """Set the password, finish the account and end its sessions. The caller commits."""
    claims = read_signed(PURPOSE, token)
    user = await sessions.lock_user(db, int(claims["sub"])) if claims else None
    if user is None or not can_use_link(user) or claims["fingerprint"] != _fingerprint(user):
        await db.rollback()
        raise INVALID_LINK
    validate_password(password, user.email)
    user.password_hash = await hash_password_async(password)
    user.is_active, user.signup_pending, user.setup_pending = True, False, False
    await db.execute(delete(FailedLogin).where(FailedLogin.user_id == user.id))
    await sessions.revoke_all(db, user.id, commit=False)
    return user
