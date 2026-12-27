"""/api/settings/access: what each sign-in method allows, for administrators. A PATCH changes only
the methods it carries. Open sessions go on when a method is turned off."""

import logging
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireAdmin
from app.core.config import get_settings
from app.core.db import get_session
from app.core.errors import AppError
from app.users import accounts
from app.users.models import AccountState, Level, User
from app.users.service import IN_STATE

log = logging.getLogger(__name__)

router = APIRouter(prefix="/settings/access", tags=["settings"])

Db = Annotated[AsyncSession, Depends(get_session)]


class AccessIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sso: Level | None = None
    otp: Level | None = None
    password: Literal[Level.off, Level.login] | None = None  # nobody registers with one

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.sso is None and self.otp is None and self.password is None:
            raise ValueError("Nothing to change")
        return self


class AccessOut(BaseModel):
    levels: dict[str, Level]
    accounts: dict[str, int]  # how many use each method, the deactivated ones left out
    sso_configured: bool


async def _out(db: AsyncSession) -> AccessOut:
    levels = await accounts.sign_in_levels(db)
    rows = await db.execute(
        select(User.auth_method, func.count())
        .where(~IN_STATE[AccountState.deactivated])
        .group_by(User.auth_method)
    )
    return AccessOut(
        levels=levels,
        accounts=dict.fromkeys(levels, 0) | {method.value: count for method, count in rows},
        sso_configured=get_settings().oidc_enabled,
    )


@router.get("")
async def read(_: RequireAdmin, db: Db) -> AccessOut:
    return await _out(db)


@router.patch("")
async def change(body: AccessIn, admin: RequireAdmin, db: Db) -> AccessOut:
    if body.sso is not None and not get_settings().oidc_enabled:
        raise AppError(422, "sso_not_configured", "The connection data of the NAS is missing")
    admin_id = admin.id
    await accounts.set_levels(db, body.model_dump(exclude_none=True), admin_id)
    log.info("Sign-in methods changed by user %s", admin_id)
    return await _out(db)
