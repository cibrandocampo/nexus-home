"""/api/firmware: the catalogue of firmware the platform can install (admins). The upload's body
is capped before it is parsed by firmware/limits.py."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireAdmin
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_session
from app.core.types import IdPath
from app.firmware import service
from app.firmware.schemas import DeviceType, FirmwareList, FirmwareOut, SyncOut, Version

router = APIRouter(prefix="/firmware", tags=["firmware"])

Db = Annotated[AsyncSession, Depends(get_session)]


@router.get("")
async def list_firmware(
    admin: RequireAdmin, db: Db, type: Annotated[DeviceType | None, Query()] = None
) -> FirmwareList:
    rows = await service.list_firmware(db, type)
    return FirmwareList(items=[FirmwareOut.of(f, uploader) for f, uploader in rows])


@router.post("/sync")
async def sync(admin: RequireAdmin, db: Db) -> SyncOut:
    ratelimit.FIRMWARE_USER.hit(str(admin.id))
    added = await service.run_sync(db)
    return SyncOut(added=[FirmwareOut.of(f, None) for f in added], checked_at=datetime.now(UTC))


@router.post("/upload", status_code=201)
async def upload(
    admin: RequireAdmin,
    db: Db,
    type: Annotated[DeviceType, Form()],
    version: Annotated[Version, Form()],
    file: Annotated[UploadFile, File()],
) -> FirmwareOut:
    ratelimit.FIRMWARE_USER.hit(str(admin.id))
    # Read one byte past the limit: enough to know it is too large without reading it all.
    data = await file.read(get_settings().firmware_max_bytes + 1)
    row = await service.upload(db, type, version, file.filename or "", data, admin)
    return FirmwareOut.of(row, admin)


@router.delete("/{file_id}", status_code=204)
async def remove(file_id: IdPath, admin: RequireAdmin, db: Db) -> None:
    await service.remove(db, file_id)
