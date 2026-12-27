"""/api/auth/oidc: sign in with the configured identity provider (OpenID Connect), the NAS.

`oidc_core` speaks the protocol; here is what a proven identity may do: enter the SSO account it
belongs to or, the first time, register one. When a code or password account has its email, whoever
proves that it is theirs moves it to SSO.
"""

import asyncio
import logging
from dataclasses import asdict, replace
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import otp, sessions
from app.auth.schemas import LinkProof, LinkStarted, LoginResult
from app.auth.service import (
    INVALID_CREDENTIALS,
    METHOD_OFF,
    check_password,
    open_session,
    preferred_language,
    send_code,
    sign_in,
)
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import AppError
from app.core.security import read_signed, sign
from app.oidc_core import (
    Flow,
    Identity,
    InvalidResponse,
    OIDCClient,
    OIDCConfig,
    ProviderUnavailable,
)
from app.users import accounts
from app.users.models import AccountState, AuthMethod, ExternalIdentity, User, normalise_email

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth/oidc", tags=["auth"])

Db = Annotated[AsyncSession, Depends(get_session)]

# One cookie for the trip to the provider and then for the account that waits to be linked; the
# purpose tells them apart. Lax: the way back is a navigation from another site, which leaves out
# Strict cookies.
COOKIE = "nexus_oidc"
COOKIE_PATH = "/api/auth/oidc"
COOKIE_SECONDS = 600
FLOW = "oidc_flow"
LINK = "oidc_link"

EXPIRED = AppError.define(400, "expired", "Start again from the sign-in screen")

_EMAIL = TypeAdapter(EmailStr)
EMAIL_MAX = User.__table__.c.email.type.length


@lru_cache(maxsize=1)
def _client(config: OIDCConfig) -> OIDCClient:
    return OIDCClient(config)


def client() -> OIDCClient:
    settings = get_settings()
    if not settings.oidc_enabled:
        raise AppError(404, "not_found", "Not found")
    return _client(
        OIDCConfig(
            discovery_url=settings.oidc_discovery_url,
            client_id=settings.oidc_client_id,
            client_secret=settings.oidc_client_secret,
            # From the settings, not the request: behind a proxy its scheme is not the public one.
            redirect_uri=f"{settings.site_url.rstrip('/')}{COOKIE_PATH}/callback",
            allow_http=settings.oidc_allow_http or settings.env == "development",
        )
    )


Provider = Annotated[OIDCClient, Depends(client)]


# ---- the cookie ----


def _set_cookie(response: Response, value: dict, purpose: str) -> None:
    response.set_cookie(
        COOKIE,
        sign(purpose, value, COOKIE_SECONDS),
        max_age=COOKIE_SECONDS,
        path=COOKIE_PATH,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(
        COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        secure=get_settings().cookie_secure,
        samesite="lax",
    )


def _read_cookie(request: Request, purpose: str) -> dict | None:
    """None if it was altered, has expired, is absent or is of the other use."""
    return read_signed(purpose, request.cookies.get(COOKIE, ""))


# ---- the trip ----


def _to_login(result: str, user: User | None = None) -> RedirectResponse:
    """Back to the sign-in screen, which explains `result`. The cookie is spent unless the caller
    sets it again."""
    log.info("SSO sign-in: %s (user %s)", result, user.id if user else None)
    response = RedirectResponse(f"/login?sso={result}", 302, {"Cache-Control": "no-store"})
    _clear_cookie(response)
    return response


async def _refusal(request: Request, db: AsyncSession) -> RedirectResponse | None:
    """These are page loads: a refusal goes to the sign-in screen, never as JSON."""
    levels = await accounts.sign_in_levels(db)
    await db.rollback()  # no transaction stays open while the provider answers
    if not accounts.is_on(levels, AuthMethod.sso):
        return _to_login("off")
    try:
        ratelimit.OIDC_IP.hit(ratelimit.client_ip(request))
    except AppError:
        return _to_login("limited")
    return None


@router.get("/start")
async def start(request: Request, provider: Provider, db: Db) -> RedirectResponse:
    """Send the browser to the provider."""
    refusal = await _refusal(request, db)
    if refusal:
        return refusal
    try:
        url, flow = await asyncio.to_thread(provider.begin)
    except ProviderUnavailable as exc:
        log.warning("SSO provider unavailable: %s", exc)
        return _to_login("unavailable")
    response = RedirectResponse(url, 302, {"Cache-Control": "no-store"})
    _set_cookie(response, asdict(flow), FLOW)
    return response


@router.get("/callback")
async def callback(request: Request, provider: Provider, db: Db) -> RedirectResponse:
    """The browser is back from the provider. Always ends on the sign-in screen."""
    refusal = await _refusal(request, db)
    if refusal:
        return refusal
    claims = _read_cookie(request, FLOW)
    query = request.query_params
    if claims is None or "error" in query:
        return _to_login("failed")
    flow = Flow(claims["state"], claims["nonce"], claims["verifier"])
    try:
        identity = await asyncio.to_thread(
            provider.complete, flow, query.get("code", ""), query.get("state", "")
        )
    except ProviderUnavailable as exc:
        log.warning("SSO provider unavailable: %s", exc)
        return _to_login("unavailable")
    except InvalidResponse as exc:
        log.warning("SSO answer refused: %s", exc)
        return _to_login("failed")
    email = _usable_email(identity.email)
    if email is None:
        return _to_login("no_email")
    return await _admit(request, db, replace(identity, email=email))


def _usable_email(email: str | None) -> str | None:
    """As the platform writes it when somebody types it; None if no account could have it."""
    try:
        usable = normalise_email(_EMAIL.validate_python(email))
    except ValidationError:
        return None
    return usable if len(usable) <= EMAIL_MAX else None


async def _admit(request: Request, db: AsyncSession, identity: Identity) -> RedirectResponse:
    """What a proven identity gets: a session, or a reason not to."""
    user = await _find(db, identity)
    if user is None:
        return await _register(request, db, identity)
    if user.auth_method is not AuthMethod.sso:
        return _email_taken(user, identity)
    # A provider may use the username as `sub` and give it to somebody else later: the email tells
    # them apart, and an administrator can change it here too.
    if user.email != identity.email:
        return _to_login("email_changed", user)
    if user.state is AccountState.waiting:
        return _to_login("pending", user)
    if user.state is not AccountState.active:
        return _to_login("denied", user)
    return await _signed_in(db, user)


async def _find(db: AsyncSession, identity: Identity) -> User | None:
    """The account of an identity, locked until the session is stored: one that an administrator
    deletes or deactivates meanwhile is seen here."""
    return await db.scalar(
        select(User)
        .join(ExternalIdentity, ExternalIdentity.user_id == User.id)
        .where(
            ExternalIdentity.issuer == identity.issuer, ExternalIdentity.subject == identity.subject
        )
        .with_for_update(of=User, key_share=True)
        .execution_options(populate_existing=True)
    )


async def _register(request: Request, db: AsyncSession, identity: Identity) -> RedirectResponse:
    unproven = accounts.unproven(identity.email).with_only_columns(User.id)
    holder = await db.scalar(
        select(User).where(User.email == identity.email, User.id.not_in(unproven))
    )
    if holder:
        if await _find(db, identity):  # it was this person, in another tab, a moment ago
            return await _admit(request, db, identity)
        return _email_taken(holder, identity)
    if not accounts.takes_new_people(await accounts.sign_in_levels(db), AuthMethod.sso):
        return _to_login("no_account")
    language = preferred_language(request.headers.get("accept-language"))
    user = await accounts.register_by_sso(db, identity, language)
    if user is None:
        # The same person at the same time in another tab, or somebody with that email: look again.
        return await _admit(request, db, identity)
    if user.state is AccountState.waiting:
        await db.commit()
        return _to_login("pending", user)
    return await _signed_in(db, user)


def _email_taken(user: User, identity: Identity) -> RedirectResponse:
    """The provider does not vouch for the email: the person has to prove that the account is
    theirs, with what it uses until now."""
    if not accounts.can_move_to_sso(user, identity.email):
        return _to_login("email_taken", user)
    response = _to_login("link", user)
    known = replace(identity, username=identity.username[:100])  # browsers drop a cookie over 4 KiB
    _set_cookie(response, {"user": user.id, "identity": asdict(known)}, LINK)
    return response


async def _signed_in(db: AsyncSession, user: User) -> RedirectResponse:
    session = await open_session(db, user)
    response = _to_login("done", user)
    sessions.set_refresh_cookie(response, session.refresh_token)
    return response


# ---- linking an account that exists ----


async def _to_link(request: Request, db: AsyncSession) -> tuple[User, Identity]:
    """The account that the cookie wants to link, locked, and with what identity."""
    pending = _read_cookie(request, LINK)
    identity = Identity(**pending["identity"]) if pending else None
    user = await sessions.lock_user(db, pending["user"]) if pending else None
    # Read under the lock: `accounts.set_levels` takes the one of every administrator, and turning
    # SSO off meanwhile could leave none able to sign in.
    if not accounts.is_on(await accounts.sign_in_levels(db), AuthMethod.sso):
        await db.rollback()
        raise METHOD_OFF
    if user is None or not accounts.can_move_to_sso(user, identity.email):
        await db.rollback()
        raise EXPIRED
    return user, identity


@router.post("/link/start")
async def link_start(request: Request, db: Db) -> LinkStarted:
    """The account that would be linked, with the code already on its way if it uses one. Whether
    its method is on does not matter: it is the last time the account uses it."""
    ratelimit.LOGIN_START_IP.hit(ratelimit.client_ip(request))
    user, _ = await _to_link(request, db)
    if user.auth_method is AuthMethod.otp:
        await send_code(db, user, "login_code")
    return LinkStarted(email=user.email, method=user.auth_method.value)


@router.post("/link")
async def link(body: LinkProof, request: Request, response: Response, db: Db) -> LoginResult:
    """With the proof the account uses: moves it to SSO and signs in. The identity comes from the
    cookie, never from the body."""
    ip = ratelimit.client_ip(request)
    ratelimit.LOGIN_VERIFY_IP.hit(ip)
    if (body.code is None) == (body.password is None):
        raise AppError(400, "invalid_request", "Send either a code or a password")
    user, identity = await _to_link(request, db)
    if user.auth_method is not (AuthMethod.password if body.code is None else AuthMethod.otp):
        raise INVALID_CREDENTIALS
    if body.code is None:
        await check_password(db, user, body.password, ip)
    elif not await otp.verify_code(db, user, body.code):
        raise INVALID_CREDENTIALS
    if not await accounts.move_to_sso(db, user, identity):
        raise EXPIRED
    result = await sign_in(db, user, response)
    log.info("SSO linked (user %s)", user.id)
    _clear_cookie(response)
    return result
