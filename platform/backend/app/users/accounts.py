"""Who may sign in, who may register and how an account comes to be.

Each account has one sign-in method and uses only that one. Which methods are on, and which of them
take new people, is in `SignInMethod`, for the administrators to change.
"""

from datetime import UTC, datetime

from sqlalchemy import Select, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import sessions
from app.users.models import AuthMethod, Language, Level, Role, SignInMethod, User, normalise_email

# For a method nobody has set yet. Signing in with an identity provider does not exist yet.
DEFAULT_LEVELS = {"sso": Level.off, AuthMethod.otp: Level.login, AuthMethod.password: Level.login}


async def sign_in_levels(db: AsyncSession) -> dict[str, Level]:
    """What each method allows now."""
    rows = await db.execute(select(SignInMethod.method, SignInMethod.level))
    return DEFAULT_LEVELS | {method: level for method, level in rows}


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
    let_in(user)
    await sessions.revoke_all(db, user.id, commit=False)
    await db.commit()
    return user
