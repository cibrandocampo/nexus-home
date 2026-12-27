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
    SetPasswordByLink,
    SetPin,
    Setup,
)
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import AppError
from app.core.security import hash_password_async, validate_password, verify_password_async
from app.emails import settings as email_settings
from app.emails.sender import LANGUAGES, send_email
from app.users import accounts
from app.users.models import (
    AccountState,
    AuthMethod,
    Language,
    Level,
    PinState,
    User,
    normalise_email,
)
from app.users.password_link import set_password
from app.users.schemas import OwnUserOut, ProfileUpdate

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["auth"])

Db = Annotated[AsyncSession, Depends(get_session)]
RefreshCookie = Annotated[str | None, Cookie(alias=sessions.REFRESH_COOKIE)]

INVALID_CREDENTIALS = AppError.define(400, "invalid_credentials", "Wrong email, code or password")
USES_PASSWORD = AppError.define(400, "method_mismatch", "This account signs in with a password")
USES_CODE = AppError.define(400, "method_mismatch", "This account signs in with a code")
USER_NOT_FOUND = AppError.define(404, "user_not_found", "No account with this email")
APPROVAL_PENDING = AppError.define(
    403, "approval_pending", "An administrator has to approve this account"
)
METHOD_OFF = AppError.define(403, "method_off", "This way to sign in is off")
NOT_ACTIVATED = AppError.define(403, "not_activated", "This account has no password yet")
SETUP_REQUIRED = AppError.define(403, "setup_required", "Set up the first administrator to go on")
EMAIL_TAKEN = AppError.define(409, "email_taken", "Another account has this email")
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


async def _send_code(
    db: AsyncSession, user: User, template: str, limit: ratelimit.RateLimit = ratelimit.LOGIN_EMAIL
) -> None:
    await email_settings.require_ready(db)
    limit.hit(user.email)
    code = await otp.issue_code(db, user)
    context = {"code": code, "minutes": get_settings().otp_minutes, "first_name": user.first_name}
    await send_email(db, user.email, template, user.language.value, context)


def _session_body(response: Response, session: sessions.Session, **extra) -> dict:
    sessions.set_refresh_cookie(response, session.refresh_token)
    return {"access_token": session.access_token, "user": session.user, **extra}


@router.get("/config")
async def config(db: Db) -> AuthConfig:
    levels = await accounts.sign_in_levels(db)
    return AuthConfig(
        email_form=any(accounts.is_on(levels, m) for m in (AuthMethod.otp, AuthMethod.password)),
        allow_self_signup=accounts.takes_new_people(levels, AuthMethod.otp),
        sso_name=None,
    )


@router.post("/login/start")
async def login_start(body: LoginStart, request: Request, db: Db) -> LoginStartResult:
    """How does the account of this email sign in? With a code, it is already on its way. An email
    without an account registers one, if the administrators let codes take new people."""
    ratelimit.LOGIN_START_IP.hit(ratelimit.client_ip(request))
    found = await _user_by_email(db, body.email)
    if found is None:
        if not accounts.takes_new_people(await accounts.sign_in_levels(db), AuthMethod.otp):
            raise USER_NOT_FOUND
        if is_disposable(body.email):
            raise AppError(400, "disposable_email", "Disposable email addresses are not accepted")
        await email_settings.require_ready(db)  # no account that could never receive its code
        language = preferred_language(request.headers.get("accept-language"))
        found = await accounts.register_by_code(db, body.email, language)
        if found is None:  # created by a parallel request (double click): continue as existing
            found = await _user_by_email(db, body.email)
    # Locked while the code is stored: an account deleted meanwhile answers 404, not a failure.
    user = await sessions.lock_user(db, found.id) if found else None
    refusal = _start_refusal(user, await accounts.sign_in_levels(db))
    if refusal:
        await db.rollback()
        raise refusal
    if user.auth_method is AuthMethod.password:
        await db.rollback()
        return LoginStartResult(method="password")
    template = "login_code" if user.state is AccountState.active else "welcome_signup"
    await _send_code(db, user, template)
    return LoginStartResult(method="otp")


def _start_refusal(user: User | None, levels: dict[str, Level]) -> AppError | None:
    """Why this account cannot start to sign in, if it cannot."""
    if user is None or user.state is AccountState.deactivated:
        return USER_NOT_FOUND()
    if user.state is AccountState.waiting:
        return APPROVAL_PENDING()
    if user.state is AccountState.unfinished and user.auth_method is AuthMethod.otp:
        # It proved nothing yet: the same as an email without an account.
        return None if accounts.takes_new_people(levels, AuthMethod.otp) else USER_NOT_FOUND()
    if not accounts.is_on(levels, user.auth_method):
        return METHOD_OFF()
    return NOT_ACTIVATED() if user.state is AccountState.unfinished else None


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
    if user is None or user.state in (AccountState.waiting, AccountState.deactivated):
        await db.rollback()
        raise INVALID_CREDENTIALS
    if user.auth_method is not (AuthMethod.password if body.code is None else AuthMethod.otp):
        raise USES_CODE if body.code is None else USES_PASSWORD
    levels = await accounts.sign_in_levels(db)
    if not accounts.is_on(levels, user.auth_method):
        raise METHOD_OFF
    if body.code is not None:
        await _enter_code(db, user, body.code, levels)
    else:
        await _check_password(db, user, body.password or "", ip)
        if user.setup_pending:  # the password of ADMIN_PASSWORD only opens the setup
            await db.commit()
            raise SETUP_REQUIRED
    return await _sign_in(db, user, response)


async def _sign_in(db: AsyncSession, user: User, response: Response) -> LoginResult:
    """The answer of every way in. Commits what the caller changed, with the session."""
    user.last_login_at = _now()
    session = await sessions.issue(db, user)
    is_new = not user.first_name and not user.last_name
    return LoginResult(**_session_body(response, session, is_new=is_new))


async def _enter_code(db: AsyncSession, user: User, code: str, levels: dict[str, Level]) -> None:
    """Check a code and, if it is the first one of a registration, finish it."""
    if not await otp.verify_code(db, user, code):
        raise INVALID_CREDENTIALS
    if user.state is AccountState.active:
        return
    if not accounts.takes_new_people(levels, AuthMethod.otp):  # closed since the code was sent
        await db.rollback()
        raise INVALID_CREDENTIALS
    await accounts.finish_registration(db, user)
    if user.state is AccountState.waiting:
        await db.commit()
        raise APPROVAL_PENDING


async def _check_password(db: AsyncSession, user: User, password: str, ip: str) -> None:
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


@router.post("/password-link")
async def password_link(
    body: SetPasswordByLink, request: Request, response: Response, db: Db
) -> LoginResult:
    """From the link sent by email: sets the password and signs in."""
    ratelimit.PASSWORD_LINK_IP.hit(ratelimit.client_ip(request))
    if not accounts.is_on(await accounts.sign_in_levels(db), AuthMethod.password):
        raise METHOD_OFF
    user = await set_password(db, body.token, body.password)
    return await _sign_in(db, user, response)


@router.post("/setup")
async def setup(body: Setup, request: Request, response: Response, db: Db) -> LoginResult:
    """The first administrator: the email and password of the environment, their details and a
    password of their own. Works once."""
    ip = ratelimit.client_ip(request)
    ratelimit.LOGIN_VERIFY_IP.hit(ip)
    found = await _user_by_email(db, body.email)
    user = await sessions.lock_user(db, found.id) if found else None
    if user is None or not user.setup_pending:
        await db.rollback()
        raise INVALID_CREDENTIALS
    if not accounts.is_on(await accounts.sign_in_levels(db), AuthMethod.password):
        raise METHOD_OFF
    await _check_password(db, user, body.password, ip)
    if body.new_password == body.password:
        raise AppError(400, "same_password", "Choose a password other than the current one")
    validate_password(body.new_password, body.new_email)
    user.password_hash = await hash_password_async(body.new_password)
    user.first_name, user.last_name = body.first_name, body.last_name
    user.language = preferred_language(request.headers.get("accept-language"))
    user.setup_pending = False
    await sessions.revoke_all(db, user.id, commit=False)
    await _change_email(db, user, body.new_email)
    return await _sign_in(db, user, response)


async def _change_email(db: AsyncSession, user: User, email: str) -> None:
    """409 email_taken if another account has it; a registration nobody proved does not count."""
    if normalise_email(email) == user.email:
        return
    await accounts.release_email(db, email)
    user.email = email
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise EMAIL_TAKEN from exc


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
    if user.auth_method is not AuthMethod.password:
        raise USES_CODE
    if not await verify_password_async(body.current_password or "", user.password_hash):
        raise AppError(400, "invalid_credentials", "Current password is wrong")
    validate_password(body.new_password, user.email)
    user.password_hash = await hash_password_async(body.new_password)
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
