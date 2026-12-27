"""What administrators do with the accounts. The rules shared with signing in are in `accounts`."""

import logging

import aiosmtplib
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import sessions
from app.core.errors import AppError
from app.emails.sender import send_email
from app.users import accounts, password_link
from app.users.models import (
    ROLE_LEVEL,
    AccountState,
    AuthMethod,
    ExternalIdentity,
    Role,
    User,
)
from app.users.schemas import UserCreate, UserUpdate

log = logging.getLogger(__name__)

USER_NOT_FOUND = AppError.define(404, "user_not_found", "User not found")
METHOD_OFF = AppError.define(409, "method_off", "This way to sign in is off")
METHOD_FIXED = AppError.define(
    409, "method_fixed", "Only the person of an account can move it to SSO, and nobody back"
)

_NOT_ACTIVE = User.is_active.is_(False)
_WAITS = User.approval_requested_at.is_not(None)
# `User.state`, for the database.
IN_STATE: dict[AccountState, ColumnElement[bool]] = {
    AccountState.active: User.is_active.is_(True),
    AccountState.waiting: and_(_NOT_ACTIVE, _WAITS),
    AccountState.unfinished: and_(_NOT_ACTIVE, ~_WAITS, User.signup_pending.is_(True)),
    AccountState.deactivated: and_(_NOT_ACTIVE, ~_WAITS, User.signup_pending.is_(False)),
}


async def list_users(
    db: AsyncSession,
    *,
    q: str | None,
    role: Role | None,
    states: list[AccountState] | None,
    page: int,
    size: int,
) -> tuple[list[User], int]:
    query = select(User)
    if q and q.strip():
        # autoescape: % and _ typed by the admin are literal characters, not wildcards
        term = q.strip()
        full_name = func.concat(User.first_name, " ", User.last_name)
        query = query.where(
            or_(
                User.email.icontains(term, autoescape=True),
                full_name.icontains(term, autoescape=True),
            )
        )
    if role is not None:
        query = query.where(User.role == role)
    if states:
        query = query.where(or_(*(IN_STATE[state] for state in states)))
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    # The people waiting: who asked first, first.
    waiting = states is not None and set(states) == {AccountState.waiting}
    order = (User.approval_requested_at, User.id) if waiting else (User.email,)
    rows = await db.scalars(query.order_by(*order).offset((page - 1) * size).limit(size))
    return list(rows), total or 0


async def get_user(db: AsyncSession, user_id: int) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise USER_NOT_FOUND
    return user


async def external_usernames(db: AsyncSession, users: list[User]) -> dict[int, str]:
    """What the SSO accounts among these are called in the identity provider, by id."""
    query = select(ExternalIdentity.user_id, ExternalIdentity.username)
    rows = await db.execute(query.where(ExternalIdentity.user_id.in_([user.id for user in users])))
    return {user_id: username for user_id, username in rows}


async def create_user(db: AsyncSession, body: UserCreate) -> tuple[User, bool | None]:
    """An account made by an administrator, and whether the link to set its password was sent (None
    if it needs none). With a code it works at once: the code proves the email. With a password it
    is unfinished until the person sets it."""
    if body.auth_method is AuthMethod.sso:
        raise METHOD_FIXED
    if not accounts.is_on(await accounts.sign_in_levels(db), body.auth_method):
        raise METHOD_OFF
    unfinished = body.auth_method is AuthMethod.password
    if unfinished:
        await password_link.require_can_send(db)
    await accounts.release_email(db, body.email)
    user = User(**body.model_dump(), is_active=not unfinished, signup_pending=unfinished)
    db.add(user)
    await accounts.save_email(db)
    await db.commit()
    return user, await password_link.send_link(db, user) if unfinished else None


async def _lock_user(db: AsyncSession, user_id: int) -> User:
    """Lock the target user's row until commit and read it fresh; 404 when it no longer exists
    (deleted by a concurrent request). Always inside `accounts.keeping_an_administrator`, so every
    transaction locks rows in the same order."""
    user = await db.scalar(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None:
        raise USER_NOT_FOUND
    return user


async def _lock_waiting(db: AsyncSession, user_id: int) -> User:
    user = await _lock_user(db, user_id)
    if user.state is not AccountState.waiting:  # another administrator settled it
        raise USER_NOT_FOUND
    return user


async def update_user(
    db: AsyncSession, user_id: int, body: UserUpdate, acting_id: int
) -> tuple[User, bool | None]:
    """All the changes, or none if one is refused. Second: whether a link to set the password was
    sent, None if none was due."""
    changes = body.model_dump(exclude_unset=True)
    if any(value is None for value in changes.values()):
        raise AppError(400, "invalid_request", "Fields cannot be null")
    async with accounts.keeping_an_administrator(db, acting_id):
        user = await _lock_user(db, user_id)
        before = (user.auth_method, user.state, user.email)
        await _apply(db, user, changes)
        link_due = await _link_due(db, user, before)
    await db.commit()
    return user, await _tell(db, user, before[1], link_due)


async def approve(db: AsyncSession, user_id: int, acting_id: int) -> tuple[User, bool | None]:
    """Let a waiting account in; 404 if it does not wait (any more)."""
    async with accounts.keeping_an_administrator(db, acting_id):
        user = await _lock_waiting(db, user_id)
        before = (user.auth_method, user.state, user.email)
        accounts.let_in(user)
        link_due = await _link_due(db, user, before)
    await db.commit()
    return user, await _tell(db, user, before[1], link_due)


async def reject(db: AsyncSession, user_id: int, acting_id: int) -> None:
    async with accounts.keeping_an_administrator(db, acting_id):
        await db.delete(await _lock_waiting(db, user_id))
    await db.commit()


async def _apply(db: AsyncSession, user: User, changes: dict) -> None:
    for name in ("first_name", "last_name", "language"):
        setattr(user, name, changes.get(name, getattr(user, name)))
    if "email" in changes:
        await accounts.change_email(db, user, changes["email"])
    ends_sessions = changes.get("is_active") is False
    if changes.get("auth_method", user.auth_method) is not user.auth_method:
        await _set_method(db, user, changes["auth_method"])
        ends_sessions = True
    if "role" in changes:
        ends_sessions |= ROLE_LEVEL[changes["role"]] < ROLE_LEVEL[user.role]
        user.role = changes["role"]
    if changes.get("is_active") is False:
        user.is_active, user.signup_pending, user.approval_requested_at = False, False, None
    elif changes.get("is_active") and not user.is_active:
        accounts.let_in(user)
    if ends_sessions:  # in the same transaction: a refresh waiting on the row then sees it
        await sessions.revoke_all(db, user.id, commit=False)


async def _set_method(db: AsyncSession, user: User, method: AuthMethod) -> None:
    if AuthMethod.sso in (method, user.auth_method):
        raise METHOD_FIXED
    if not accounts.is_on(await accounts.sign_in_levels(db), method):
        raise METHOD_OFF
    user.auth_method = method
    user.password_hash = None
    user.setup_pending = False
    if user.state in (AccountState.active, AccountState.unfinished):
        accounts.let_in(user)


async def _link_due(db: AsyncSession, user: User, before: tuple) -> bool:
    """Whether the change leaves the account waiting for a password it was not waiting for, or at
    another address. Refused now, with nothing saved, if the link could not be sent."""
    due = (
        user.auth_method is AuthMethod.password
        and user.state is AccountState.unfinished
        and before != (user.auth_method, user.state, user.email)
    )
    if due:
        await password_link.require_can_send(db)
    return due


async def _tell(
    db: AsyncSession, user: User, state_before: AccountState, link_due: bool
) -> bool | None:
    """The emails of a change already saved: a mail server that fails does not undo it."""
    if link_due:
        return await password_link.send_link(db, user)
    if state_before is AccountState.waiting and user.state is AccountState.active:
        context = {"first_name": user.first_name}
        try:
            await send_email(db, user.email, "account_approved", user.language.value, context)
        except (aiosmtplib.SMTPException, OSError, AppError) as exc:
            log.warning("Approval not emailed (user %s): %s", user.id, type(exc).__name__)
    return None


async def send_link(db: AsyncSession, user_id: int) -> None:
    user = await get_user(db, user_id)
    if not accounts.is_on(await accounts.sign_in_levels(db), AuthMethod.password):
        raise METHOD_OFF
    if not password_link.can_use_link(user):
        raise AppError(409, "no_link", "This account does not use a password, or is closed")
    await password_link.require_can_send(db)
    if not await password_link.send_link(db, user):
        raise AppError(503, "email_failed", "The email could not be sent")


async def delete_user(db: AsyncSession, user_id: int, acting_id: int) -> None:
    if user_id == acting_id:
        raise AppError(409, "cannot_delete_self", "You cannot delete your own account")
    async with accounts.keeping_an_administrator(db, acting_id):
        # Sessions, codes and failed logins go with it (ON DELETE CASCADE).
        await db.delete(await _lock_user(db, user_id))
    await db.commit()
