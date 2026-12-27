"""/api/users: account management for administrators."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireAdmin
from app.core import ratelimit
from app.core.db import get_session
from app.core.types import NO_NUL, IdPath
from app.users import service
from app.users.models import AccountState, Role, User
from app.users.schemas import ManagedUserOut, UserCreate, UserPage, UserSaved, UserUpdate

router = APIRouter(prefix="/users", tags=["users"])

Db = Annotated[AsyncSession, Depends(get_session)]


@router.get("")
async def list_users(
    admin: RequireAdmin,
    db: Db,
    q: Annotated[str | None, Query(max_length=100, pattern=NO_NUL)] = None,
    role: Role | None = None,
    state: Annotated[list[AccountState] | None, Query()] = None,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> UserPage:
    users, total = await service.list_users(db, q=q, role=role, states=state, page=page, size=size)
    names = await service.external_usernames(db, users)
    items = [
        ManagedUserOut.model_validate(u).model_copy(update={"external_username": names.get(u.id)})
        for u in users
    ]
    return UserPage(items=items, total=total, page=page, size=size)


async def _saved(db: AsyncSession, user: User, link_sent: bool | None) -> UserSaved:
    names = await service.external_usernames(db, [user])
    extra = {"external_username": names.get(user.id), "link_sent": link_sent}
    return UserSaved.model_validate(user).model_copy(update=extra)


@router.post("", status_code=201)
async def create_user(body: UserCreate, admin: RequireAdmin, db: Db) -> UserSaved:
    return await _saved(db, *await service.create_user(db, body))


@router.get("/{user_id}")
async def get_user(user_id: IdPath, admin: RequireAdmin, db: Db) -> ManagedUserOut:
    user = await service.get_user(db, user_id)
    names = await service.external_usernames(db, [user])
    return ManagedUserOut.model_validate(user).model_copy(
        update={"external_username": names.get(user_id)}
    )


@router.patch("/{user_id}")
async def update_user(user_id: IdPath, body: UserUpdate, admin: RequireAdmin, db: Db) -> UserSaved:
    return await _saved(db, *await service.update_user(db, user_id, body, admin.id))


@router.post("/{user_id}/approve")
async def approve(user_id: IdPath, admin: RequireAdmin, db: Db) -> UserSaved:
    return await _saved(db, *await service.approve(db, user_id, admin.id))


@router.post("/{user_id}/reject", status_code=204)
async def reject(user_id: IdPath, admin: RequireAdmin, db: Db) -> None:
    """Deletes a waiting account; the person may ask again. Not one that another administrator has
    just let in, which is why it is not a plain DELETE."""
    await service.reject(db, user_id, admin.id)


@router.post("/{user_id}/send-link", status_code=204)
async def send_link(user_id: IdPath, admin: RequireAdmin, db: Db) -> None:
    """Email the person a link to choose a password: the first one, or a new one."""
    ratelimit.SEND_LINK_USER.hit(str(admin.id))
    await service.send_link(db, user_id)


@router.delete("/{user_id}", status_code=204)
async def delete_user(user_id: IdPath, admin: RequireAdmin, db: Db) -> None:
    await service.delete_user(db, user_id, admin.id)
