"""/api/auth: login with a one-time code or a password, sessions, own profile."""

import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import otp, sessions
from app.auth.deps import CurrentUser, RequireUser
from app.auth.disposable import is_disposable
from app.auth.models import FailedLogin
from app.auth.schemas import (
    AuthConfig,
    ChangePassword,
    LoginResult,
    LoginStart,
    LoginStartResult,
    LoginVerify,
    SessionOut,
    SetPin,
)
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import AppError
from app.core.security import hash_password_async, validate_password, verify_password_async
from app.emails import settings as email_settings
from app.emails.sender import LANGUAGES, send_email
from app.users.models import AuthMethod, Language, PinState, Role, User, normalise_email
from app.users.schemas import OwnUserOut, ProfileUpdate

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

Db = Annotated[AsyncSession, Depends(get_session)]
RefreshCookie = Annotated[str | None, Cookie(alias=sessions.REFRESH_COOKIE)]

INVALID_CREDENTIALS = AppError.define(400, "invalid_credentials", "Wrong email, code or password")
USES_PASSWORD = AppError.define(400, "method_mismatch", "This account signs in with a password")
USES_CODE = AppError.define(400, "method_mismatch", "This account signs in with a code")
PROOF_REQUIRED = AppError.define(
    403, "proof_required", "Changing the PIN needs the password or an emailed code"
)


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


async def _user_by_email(db: AsyncSession, email: str) -> User | None:
    return await db.scalar(select(User).where(User.email == normalise_email(email)))


async def _require_email(db: AsyncSession) -> None:
    """503 email_not_configured when no code can be sent: checked before anything is spent (the
    address's emails per hour, a stored code, a new account)."""
    if get_settings().email_backend != "memory":
        await email_settings.require(db)


async def _send_code(
    db: AsyncSession, user: User, template: str, limit: ratelimit.RateLimit = ratelimit.LOGIN_EMAIL
) -> None:
    await _require_email(db)
    limit.hit(user.email)
    code = await otp.issue_code(db, user)
    context = {"code": code, "minutes": get_settings().otp_minutes, "first_name": user.first_name}
    await send_email(db, user.email, template, user.language.value, context)


def _session_body(response: Response, session: sessions.Session, **extra) -> dict:
    sessions.set_refresh_cookie(response, session.refresh_token)
    return {"access_token": session.access_token, "user": session.user, **extra}


@router.get("/config")
async def config() -> AuthConfig:
    return AuthConfig(allow_self_signup=get_settings().allow_self_signup)


@router.post("/login/start")
async def login_start(body: LoginStart, request: Request, db: Db) -> LoginStartResult:
    ratelimit.LOGIN_START_IP.hit(ratelimit.client_ip(request))
    settings = get_settings()
    found = await _user_by_email(db, body.email)
    if found is None:
        if not settings.allow_self_signup:
            raise AppError(404, "user_not_found", "No account with this email")
        if is_disposable(body.email):
            raise AppError(400, "disposable_email", "Disposable email addresses are not accepted")
        await _require_email(db)  # no account that could never receive its code
        found = await _sign_up(db, body.email, request)
        if found is None:  # created by a parallel request (double click): continue as existing
            found = await _user_by_email(db, body.email)
    # Locked while the code is stored: an account deleted meanwhile answers 404, not a failure.
    user = await sessions.lock_user(db, found.id) if found else None
    if user is None:
        await db.rollback()
        raise AppError(404, "user_not_found", "No account with this email")
    if not user.is_active:
        await db.rollback()
        raise AppError(403, "account_disabled", "This account is disabled")
    if user.auth_method is AuthMethod.password:
        await db.rollback()
        return LoginStartResult(method="password")
    template = "login_code" if user.email_verified_at else "welcome_signup"
    await _send_code(db, user, template)
    return LoginStartResult(method="otp")


async def _sign_up(db: AsyncSession, email: str, request: Request) -> User | None:
    """Create a sign-up account; None when the address was taken by a concurrent request."""
    user = User(
        email=email,
        auth_method=AuthMethod.otp,
        role=Role.none,
        is_active=True,
        language=preferred_language(request.headers.get("accept-language")),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return None
    return user


@router.post("/login/verify")
async def login_verify(
    body: LoginVerify, request: Request, response: Response, db: Db
) -> LoginResult:
    ip = ratelimit.client_ip(request)
    ratelimit.LOGIN_VERIFY_IP.hit(ip)
    if (body.code is None) == (body.password is None):
        raise AppError(400, "invalid_request", "Send either a code or a password")
    found = await _user_by_email(db, body.email)
    # Locked until the session is stored: the lockout counts attempts one at a time, and an admin
    # deleting or disabling the account meanwhile is seen here instead of failing later.
    user = await sessions.lock_user(db, found.id) if found else None
    if user is None:
        await db.rollback()
        raise INVALID_CREDENTIALS
    if not user.is_active:
        await db.rollback()
        raise AppError(403, "account_disabled", "This account is disabled")
    if body.code is not None:
        if user.auth_method is not AuthMethod.otp:
            raise USES_PASSWORD
        if not await otp.verify_code(db, user, body.code):
            raise INVALID_CREDENTIALS
    else:
        if user.auth_method is not AuthMethod.password:
            raise USES_CODE
        await _check_password(db, user, body.password or "", ip)
    user.last_login_at = _now()
    user.email_verified_at = user.email_verified_at or user.last_login_at
    session = await sessions.issue(db, user)  # commits the login, the consumed code and the session
    is_new = not user.first_name and not user.last_name
    return LoginResult(**_session_body(response, session, is_new=is_new))


async def _check_password(db: AsyncSession, user: User, password: str, ip: str) -> None:
    """Check a password under the lockout. The caller holds the user's row lock, so concurrent
    attempts on one account are handled one at a time and cannot exceed the limit."""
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


@router.post("/refresh")
async def refresh(
    request: Request, response: Response, db: Db, refresh_token: RefreshCookie = None
) -> SessionOut:
    ratelimit.REFRESH_IP.hit(ratelimit.client_ip(request))
    try:
        session = await sessions.rotate(db, refresh_token)
    except AppError as error:
        # The session ended: drop the cookie. A refresh refused because another tab just rotated
        # the token keeps it (that tab's response already replaced it).
        if error.code != sessions.REFRESH_IN_PROGRESS:
            cleared = Response()
            sessions.clear_refresh_cookie(cleared)
            error.headers["set-cookie"] = cleared.headers["set-cookie"]
        raise
    return SessionOut(**_session_body(response, session))


@router.post("/logout", status_code=204)
async def logout(db: Db, refresh_token: RefreshCookie = None) -> Response:
    await sessions.revoke(db, refresh_token)
    response = Response(status_code=204)
    sessions.clear_refresh_cookie(response)
    return response


@router.get("/me")
async def me(user: CurrentUser) -> OwnUserOut:
    return OwnUserOut.model_validate(user)


@router.patch("/me")
async def update_me(body: ProfileUpdate, user: CurrentUser, db: Db) -> OwnUserOut:
    changes = body.model_dump(exclude_unset=True)
    if any(value is None for value in changes.values()):
        raise AppError(400, "invalid_request", "Fields cannot be null")
    user = await _lock_self(db, user)
    for field, value in changes.items():
        setattr(user, field, value)
    await db.commit()
    return OwnUserOut.model_validate(user)


async def _lock_self(db: AsyncSession, user: User) -> User:
    """Lock the logged-in user's row for this request; 401 if an admin deleted it meanwhile."""
    locked = await sessions.lock_user(db, user.id)
    if locked is None or not locked.is_active:
        await db.rollback()
        raise AppError(401, "unauthorized", sessions.GONE)
    return locked


@router.post("/change-password")
async def change_password(
    body: ChangePassword, user: CurrentUser, response: Response, db: Db
) -> SessionOut:
    ratelimit.CHANGE_PASSWORD_USER.hit(str(user.id))
    user = await _lock_self(db, user)
    if user.password_hash is not None and not await verify_password_async(
        body.current_password or "", user.password_hash
    ):
        raise AppError(400, "invalid_credentials", "Current password is wrong")
    validate_password(body.new_password, user.email)
    user.password_hash = await hash_password_async(body.new_password)
    user.auth_method = AuthMethod.password
    # Every other session ends; this one continues with a new token. One transaction.
    await sessions.revoke_all(db, user.id, commit=False)
    session = await sessions.issue(db, user)
    return SessionOut(**_session_body(response, session))


@router.post("/pin/code", status_code=204)
async def send_pin_code(user: RequireUser, db: Db) -> None:
    """Email the user a code to change their PIN with. A limit of its own: anybody who knows the
    address can use up the sign-in one."""
    user = await _lock_self(db, user)
    if user.auth_method is not AuthMethod.otp:
        raise USES_PASSWORD
    await _send_code(db, user, "pin_code", ratelimit.PIN_CODE_USER)


@router.put("/pin")
async def set_pin(body: SetPin, user: RequireUser, db: Db, request: Request) -> OwnUserOut:
    """Create the user's PIN, or change it with the proof their account signs in with."""
    if body.password is not None and body.code is not None:
        raise AppError(400, "invalid_request", "Send either a code or a password")
    user = await _lock_self(db, user)
    if user.pin is not PinState.none:
        await _check_proof(db, user, body, ratelimit.client_ip(request))
    user.pin_hash = await hash_password_async(body.pin)
    user.pin_failures = 0
    await db.commit()  # with the consumed code, if there was one
    return OwnUserOut.model_validate(user)


async def _check_proof(db: AsyncSession, user: User, body: SetPin, ip: str) -> None:
    if body.password is None and body.code is None:
        raise PROOF_REQUIRED
    if user.auth_method is AuthMethod.password:
        if body.password is None:
            raise USES_PASSWORD
        await _check_password(db, user, body.password, ip)
    else:
        if body.code is None:
            raise USES_CODE
        if not await otp.verify_code(db, user, body.code):
            raise INVALID_CREDENTIALS
