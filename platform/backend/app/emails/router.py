"""/api/settings/email: the mail server, for admins. Read, save, and try it before saving.

The stored password only goes to the server it was stored for: a body without a password is refused
(422 password_required) when the host, port, security or user is another one.
"""

import asyncio
import logging
import ssl
from typing import Annotated

import aiosmtplib
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireAdmin
from app.core import ratelimit
from app.core.db import get_session
from app.core.errors import AppError
from app.emails import sender
from app.emails import settings as email_settings
from app.emails.models import EmailSettings
from app.emails.schemas import EmailSettingsIn, EmailSettingsOut, EmailTestIn

log = logging.getLogger(__name__)

router = APIRouter(prefix="/settings/email", tags=["settings"])

Db = Annotated[AsyncSession, Depends(get_session)]

TEST_MAX_S = 20  # the whole test: aiosmtplib's own timeout is per step
PASSWORD_REQUIRED = AppError.define(
    422, "password_required", "Type the password again for a different server or user"
)


class Tested(BaseModel):
    ok: bool = True


def _out(row: EmailSettings | None) -> EmailSettingsOut:
    if row is None:
        return EmailSettingsOut()
    return EmailSettingsOut(
        host=row.host,
        port=row.port,
        security=row.security,
        username=row.username or "",
        sender=row.sender,
        subject_prefix=row.subject_prefix,
        password_set=row.password_encrypted is not None,
        password_unreadable=email_settings.to_config(row).password_unreadable,
        updated_at=row.updated_at,
    )


def _check_password_goes_home(body: EmailSettingsIn, row: EmailSettings | None) -> None:
    if body.password is not None or not body.host or row is None or not row.password_encrypted:
        return
    stored = (row.host, row.port, row.security, row.username or "")
    if (body.host, body.port, body.security, body.username or "") != stored:
        raise PASSWORD_REQUIRED


@router.get("")
async def read(_: RequireAdmin, db: Db) -> EmailSettingsOut:
    return _out(await email_settings.get_row(db))


@router.put("")
async def save(body: EmailSettingsIn, admin: RequireAdmin, db: Db) -> EmailSettingsOut:
    admin_id = admin.id
    # Under the lock until saved: otherwise a password saved meanwhile would go to this server.
    _check_password_goes_home(body, await email_settings.lock_row(db))
    values = body.model_dump(exclude={"password"})
    row = await email_settings.save(
        db,
        **values,
        password=email_settings.KEEP if body.password is None else body.password,
        user_id=admin_id,
    )
    log.info("Email settings saved by user %s", admin_id)
    return _out(row)


@router.post("/test")
async def test(body: EmailTestIn, admin: RequireAdmin, db: Db) -> Tested:
    """Send a short email to the admin's own address with these values, saving nothing."""
    ratelimit.EMAIL_TEST_USER.hit(str(admin.id))
    row = await email_settings.get_row(db)
    _check_password_goes_home(body, row)
    password = body.password
    if password is None and row is not None:
        stored = email_settings.to_config(row)
        if stored.password_unreadable:
            raise PASSWORD_REQUIRED
        password = stored.password
    values = body.model_dump(exclude={"password"})
    config = email_settings.EmailConfig(**values, password=password)
    message = sender.build_message(
        admin.email, "email_test", admin.language, {}, config.sender, config.subject_prefix
    )
    await db.rollback()  # gives the database connection back: the mail server may take long
    try:
        async with asyncio.timeout(TEST_MAX_S):
            await sender.deliver(message, config, "email_test")
    except (aiosmtplib.SMTPException, OSError, ValueError) as exc:
        raise _failed(exc) from None
    return Tested()


def _failed(exc: Exception) -> AppError:
    """400 email_test_failed with a reason; never the exception's text, it can quote addresses."""
    reason, code = _reason(exc), getattr(exc, "code", None)
    if isinstance(exc, aiosmtplib.SMTPRecipientsRefused) and exc.recipients:
        code = exc.recipients[0].code
    extra: dict[str, object] = {"reason": reason}
    if isinstance(code, int) and code > 0:
        extra["smtp_code"] = code
    return AppError(400, "email_test_failed", "The test email could not be sent", extra=extra)


def _reason(exc: BaseException) -> str:
    cause: BaseException | None = exc
    while cause is not None:  # a failed handshake arrives as a connection error caused by it
        if isinstance(cause, ssl.SSLError):
            return "tls"
        cause = cause.__cause__
    match exc:
        case aiosmtplib.SMTPAuthenticationError():
            return "auth"
        case aiosmtplib.SMTPSenderRefused():
            return "sender_refused"
        case aiosmtplib.SMTPRecipientsRefused():
            return "recipient_refused"
        case OSError():  # aiosmtplib's connection errors and timeouts are OSError too
            return "connect"
    # aiosmtplib has no type of its own for a server without AUTH or STARTTLS, only the message (and
    # the one about AUTH may advise STARTTLS).
    if "AUTH extension" in str(exc):
        return "auth"
    return "tls" if "STARTTLS" in str(exc) else "other"
