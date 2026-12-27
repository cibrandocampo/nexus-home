"""What every way to sign in shares: codes by email, the lockout of passwords, the session."""

from datetime import UTC, datetime, timedelta

from fastapi import Response
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import otp, sessions
from app.auth.models import FailedLogin
from app.auth.schemas import LoginResult
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import verify_password_async
from app.emails import settings as email_settings
from app.emails.sender import LANGUAGES, send_email
from app.users.models import AccountState, Language, User

INVALID_CREDENTIALS = AppError.define(400, "invalid_credentials", "Wrong email, code or password")
METHOD_MISMATCH = AppError.define(400, "method_mismatch", "This account signs in another way")
METHOD_OFF = AppError.define(403, "method_off", "This way to sign in is off")


def _now() -> datetime:
    return datetime.now(UTC)


def preferred_language(accept_language: str | None) -> Language:
    """First supported language of an Accept-Language header, by quality; English otherwise."""
    choices = []
    for index, part in enumerate((accept_language or "").split(",")):
        tag, _, params = part.strip().partition(";")
        quality = 1.0
        if params.strip().startswith("q="):
            try:
                quality = float(params.strip()[2:])
            except ValueError:
                quality = 0.0
        choices.append((-quality, index, tag.split("-")[0].lower()))
    for _, _, lang in sorted(choices):
        if lang in LANGUAGES:
            return Language(lang)
    return Language.en


async def send_code(
    db: AsyncSession, user: User, template: str, limit: ratelimit.RateLimit = ratelimit.LOGIN_EMAIL
) -> None:
    await email_settings.require_ready(db)
    limit.hit(user.email)
    code = await otp.issue_code(db, user)
    context = {"code": code, "minutes": get_settings().otp_minutes, "first_name": user.first_name}
    await send_email(db, user.email, template, user.language.value, context)


async def open_session(db: AsyncSession, user: User) -> sessions.Session:
    """Commits what the caller changed, with the session."""
    user.last_login_at = _now()
    return await sessions.issue(db, user)


async def sign_in(db: AsyncSession, user: User, response: Response) -> LoginResult:
    """The answer of every way in. Commits what the caller changed, with the session."""
    session = await open_session(db, user)
    sessions.set_refresh_cookie(response, session.refresh_token)
    is_new = not user.first_name and not user.last_name
    return LoginResult(access_token=session.access_token, user=session.user, is_new=is_new)


async def check_password(db: AsyncSession, user: User, password: str, ip: str) -> None:
    """Check a password under the lockout. The caller holds the user's row lock, so concurrent
    attempts on one account are handled one at a time and cannot exceed the limit."""
    if user.state is not AccountState.active:  # its password was never set
        await db.rollback()
        raise INVALID_CREDENTIALS
    settings = get_settings()
    since = _now() - timedelta(minutes=settings.lockout_minutes)
    failures = await db.scalar(
        select(func.count())
        .select_from(FailedLogin)
        .where(FailedLogin.user_id == user.id, FailedLogin.created_at > since)
    )
    if failures >= settings.lockout_attempts:
        await db.rollback()
        raise AppError(429, "locked", "Too many failed attempts, try again later")
    if not await verify_password_async(password, user.password_hash):
        db.add(FailedLogin(user_id=user.id, ip=ip))
        await db.commit()
        raise INVALID_CREDENTIALS
    await db.execute(delete(FailedLogin).where(FailedLogin.user_id == user.id))
