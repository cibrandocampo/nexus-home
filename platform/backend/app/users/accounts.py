"""Who may sign in, who may register and how an account comes to be.

Each account has one sign-in method and uses only that one. Which methods are on, and which of them
take new people, is in `SignInMethod`, for the administrators to change.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from sqlalchemy import Select, delete, exists, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import sessions
from app.auth.models import LoginCode
from app.core.config import get_settings
from app.core.errors import AppError
from app.oidc_core import Identity
from app.users.models import (
    AccountState,
    AuthMethod,
    ExternalIdentity,
    Language,
    Level,
    Role,
    SignInMethod,
    User,
    normalise_email,
)

# For a method nobody has set yet.
DEFAULT_LEVELS = {
    AuthMethod.sso: Level.signup,
    AuthMethod.otp: Level.login,
    AuthMethod.password: Level.login,
}

EMAIL_TAKEN = AppError.define(409, "email_taken", "Another account has this email")
LAST_ADMIN = AppError.define(409, "last_admin", "No administrator would be able to sign in")


async def sign_in_levels(db: AsyncSession) -> dict[str, Level]:
    """What each method allows now."""
    rows = await db.execute(select(SignInMethod.method, SignInMethod.level))
    levels = DEFAULT_LEVELS | {AuthMethod(method): level for method, level in rows}
    if not get_settings().oidc_enabled:
        levels[AuthMethod.sso] = Level.off
    return levels


def is_on(levels: dict[str, Level], method: str) -> bool:
    return levels[method] is not Level.off


def takes_new_people(levels: dict[str, Level], method: str) -> bool:
    return levels[method] in (Level.signup, Level.signup_access)


async def register_by_code(db: AsyncSession, email: str, language: Language) -> User | None:
    """A new account that waits for its first code (committed); None when a request at the same time
    took the address."""
    user = User(email=email, auth_method=AuthMethod.otp, language=language, signup_pending=True)
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        return None
    return user


def unproven(email: str) -> Select[tuple[User]]:
    """The registration for that email whose first code was never entered. Anybody can start one
    with an email that is not theirs, so it does not hold it."""
    return select(User).where(
        User.email == normalise_email(email),
        User.auth_method == AuthMethod.otp,
        User.is_active.is_(False),
        User.signup_pending.is_(True),
    )


async def release_email(db: AsyncSession, email: str) -> None:
    """Delete the registration that nobody proved, if there is one. The caller commits."""
    # Locked first, and only then deleted: the state is checked again once a code that is being
    # entered at the same time has been settled.
    locked = unproven(email).with_for_update().execution_options(populate_existing=True)
    replaced = await db.scalar(locked)
    if replaced:
        await db.delete(replaced)
        await db.flush()


async def change_email(db: AsyncSession, user: User, email: str) -> None:
    """409 email_taken if another account has it. The caller holds its lock, and commits."""
    if normalise_email(email) == user.email:
        return
    await release_email(db, email)
    # The codes went to the other address.
    await db.execute(delete(LoginCode).where(LoginCode.user_id == user.id))
    user.email = email
    await save_email(db)


async def save_email(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise EMAIL_TAKEN from exc


async def new_account_state(db: AsyncSession, method: str) -> dict:
    """How the account of somebody who has just proved who they are starts."""
    if (await sign_in_levels(db))[method] is Level.signup_access:
        return {"is_active": True}
    return {"is_active": False, "approval_requested_at": datetime.now(UTC)}


async def finish_registration(db: AsyncSession, user: User) -> None:
    """The person entered the first code: open the account they were registering, or leave it
    waiting for an administrator. The caller holds the account's lock, and commits."""
    user.signup_pending = False
    for name, value in (await new_account_state(db, user.auth_method)).items():
        setattr(user, name, value)


async def register_by_sso(db: AsyncSession, identity: Identity, language: Language) -> User | None:
    """A new account for somebody the provider vouches for, active or waiting for an administrator.
    None (rolled back) when a request at the same time took the identity or the email. The caller
    commits."""
    await release_email(db, identity.email)
    user = User(
        email=identity.email,
        auth_method=AuthMethod.sso,
        language=language,
        **await new_account_state(db, AuthMethod.sso),
    )
    db.add(user)
    try:
        await db.flush()
        db.add(_external(user, identity))
        await db.flush()
    except IntegrityError:
        await db.rollback()
        return None
    return user


def _external(user: User, identity: Identity) -> ExternalIdentity:
    return ExternalIdentity(
        user_id=user.id,
        issuer=identity.issuer,
        subject=identity.subject,
        username=identity.username[:255],
    )


def can_move_to_sso(user: User, email: str) -> bool:
    """Whether the person of a code or password account can link it to an identity with that email,
    by proving that the account is theirs."""
    return (
        user.auth_method is not AuthMethod.sso
        and user.state is AccountState.active
        and not user.setup_pending  # its password is the one of `.env`
        and user.email == normalise_email(email)
    )


async def move_to_sso(db: AsyncSession, user: User, identity: Identity) -> bool:
    """From now on the account signs in with that identity and nothing else. False (rolled back) if
    the identity is of another account. The caller holds the account's lock, has checked
    `can_move_to_sso` and that SSO is on under it, and commits."""
    await db.merge(_external(user, identity))
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        return False
    user.auth_method = AuthMethod.sso
    user.password_hash = None
    await db.execute(delete(LoginCode).where(LoginCode.user_id == user.id))
    await sessions.revoke_all(db, user.id, commit=False)
    return True


def let_in(user: User) -> None:
    """Active, or unfinished while an account that uses a password has none."""
    user.approval_requested_at = None
    user.signup_pending = user.auth_method is AuthMethod.password and user.password_hash is None
    user.is_active = not user.signup_pending


async def restore_administrator(db: AsyncSession, email: str) -> User | None:
    """From the server, for one who cannot sign in: an account with a password, and signing in with
    one turned on. A password it already had keeps working. Commits."""
    query = select(User.id).where(User.email == normalise_email(email), User.role == Role.admin)
    user_id = await db.scalar(query)
    user = await sessions.lock_user(db, user_id) if user_id else None
    if user is None:
        return None
    if not is_on(await sign_in_levels(db), AuthMethod.password):
        await db.merge(SignInMethod(method=AuthMethod.password, level=Level.login))
    if user.auth_method is not AuthMethod.password:
        user.auth_method = AuthMethod.password
        user.password_hash = None
        await db.execute(delete(ExternalIdentity).where(ExternalIdentity.user_id == user.id))
    let_in(user)
    await sessions.revoke_all(db, user.id, commit=False)
    await db.commit()
    return user


# ---- what could leave nobody in charge ----


async def _an_administrator_can_sign_in(db: AsyncSession) -> bool:
    levels = await sign_in_levels(db)
    known = exists().where(ExternalIdentity.user_id == User.id)
    query = select(User.id).where(
        User.role == Role.admin,
        User.is_active.is_(True),
        User.auth_method.in_([method for method in AuthMethod if is_on(levels, method)]),
        or_(User.auth_method != AuthMethod.password, User.password_hash.is_not(None)),
        or_(User.auth_method != AuthMethod.sso, known),
    )
    return await db.scalar(query.limit(1)) is not None


@asynccontextmanager
async def keeping_an_administrator(db: AsyncSession, acting_id: int) -> AsyncIterator[None]:
    """Around every change an administrator makes that could leave none able to sign in. Undoes it
    all if it does (409 last_admin), or if anything in it is refused. The caller commits.

    It locks every administrator, always before any other account: such changes go one at a time,
    each sees what the others left, and two administrators removing each other cannot leave none."""
    admins = await db.execute(
        select(User.id, User.is_active)
        .where(User.role == Role.admin)
        .order_by(User.id)
        .with_for_update()
    )
    try:
        if (acting_id, True) not in {tuple(row) for row in admins}:  # changed while it waited
            raise AppError(403, "forbidden", "You do not have permission for this action")
        had_one = await _an_administrator_can_sign_in(db)
        yield
        await db.flush()
        if had_one and not await _an_administrator_can_sign_in(db):
            raise LAST_ADMIN
    except AppError:
        await db.rollback()
        raise


async def set_levels(db: AsyncSession, levels: dict[str, Level], acting_id: int) -> None:
    async with keeping_an_administrator(db, acting_id):
        for method, level in levels.items():
            await db.merge(SignInMethod(method=method, level=level))
    await db.commit()
