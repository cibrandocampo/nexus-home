"""The PIN asked before opening a door: a speed bump against slips, not a credential.

`PUT /api/auth/pin` (auth/router.py) creates and changes it; `check` is called for every command
that needs one (devices/commands.py). Five wrong ones in a row block it until its owner changes it.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import sessions
from app.core.errors import AppError
from app.core.security import verify_password_async
from app.users.models import PIN_ATTEMPTS, PinState, Role

NOT_SET = AppError.define(409, "pin_not_set", "Create your PIN first")
BLOCKED = AppError.define(409, "pin_blocked", "Too many wrong PINs: change it to go on")
REQUIRED = AppError.define(422, "pin_required", "This command needs your PIN")


async def check(db: AsyncSession, user_id: int, pin: str | None) -> AppError | None:
    """None when `pin` is the user's; otherwise the refusal, for the caller to record, commit and
    raise. Commits when it is right: the row's lock ends before the board is called. The lock makes
    guesses sent at once count one by one."""
    user = await sessions.lock_user(db, user_id)
    if user is None or not user.is_active:
        await db.rollback()
        raise AppError(401, "unauthorized", sessions.GONE)
    if not user.has_role(Role.user):
        await db.rollback()
        raise AppError(403, "forbidden", "You do not have permission for this action")
    if user.pin is PinState.none:
        return NOT_SET()
    if user.pin is PinState.blocked:
        return BLOCKED()
    if pin is None:
        return REQUIRED()
    if not await verify_password_async(pin, user.pin_hash):
        user.pin_failures += 1
        if user.pin is PinState.blocked:
            return BLOCKED()
        left = PIN_ATTEMPTS - user.pin_failures
        return AppError(403, "pin_wrong", "Wrong PIN", extra={"attempts_left": left})
    user.pin_failures = 0
    await db.commit()
    return None
