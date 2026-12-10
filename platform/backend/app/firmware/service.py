"""The firmware catalogue: listing, uploads, removal, and the GitHub sync one at a time."""

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.devices.drivers import driver_for
from app.firmware import ota, store, sync
from app.firmware.models import FirmwareFile, FirmwareSync, Source
from app.users.models import User

log = logging.getLogger(__name__)

NOT_FOUND = AppError.define(404, "firmware_not_found", "No such firmware")
EXISTS = AppError.define(409, "firmware_exists", "This version is already uploaded")
TOO_LARGE = AppError.define(413, "file_too_large", "The file is too large for this device")
UNKNOWN_TYPE = AppError.define(422, "unknown_device_type", "No device type of that name")
RELEASE = AppError.define(403, "release_firmware", "A release is removed from GitHub, not here")
SYNC_RUNNING = AppError.define(409, "sync_in_progress", "GitHub is already being checked")

_syncing = False  # one sync at a time (one app instance, one event loop)


def _newest(rows):
    return sorted(rows, key=lambda r: store.version_key(r[0].version), reverse=True)


async def list_firmware(
    db: AsyncSession, device_type: str | None
) -> list[tuple[FirmwareFile, User | None]]:
    """Stable releases newest first, then test versions newest first; each with its uploader.

    Not paginated: a few files per device type and version, kept by hand (platform-api allows a
    bounded list)."""
    query = select(FirmwareFile, User).outerjoin(User, User.id == FirmwareFile.uploaded_by)
    if device_type:
        query = query.where(FirmwareFile.device_type == device_type)
    rows = [(f, u) for f, u in await db.execute(query)]
    return _newest(r for r in rows if not r[0].test) + _newest(r for r in rows if r[0].test)


async def run_sync(db: AsyncSession) -> list[FirmwareFile]:
    global _syncing
    if _syncing:
        raise SYNC_RUNNING
    _syncing = True
    try:
        try:
            added = await sync.sync(db)
        except Exception as exc:
            await db.rollback()
            # Only our own codes: other exceptions carry codes too (SQLAlchemy's e3q8, gkpj…).
            await _record_sync(db, error=exc.code if isinstance(exc, AppError) else "sync_failed")
            raise
        await _record_sync(db, error=None)
        return added
    finally:
        _syncing = False


async def _record_sync(db: AsyncSession, error: str | None) -> None:
    """Keep the last GitHub check, whoever started it (the scheduler or an admin)."""
    row = await db.get(FirmwareSync, 1) or FirmwareSync(id=1)
    row.checked_at, row.ok, row.error = datetime.now(UTC), error is None, error
    db.add(row)
    await db.commit()


async def last_sync(db: AsyncSession) -> FirmwareSync | None:
    return await db.get(FirmwareSync, 1)


async def upload(
    db: AsyncSession, device_type: str, version: str, name: str, data: bytes, user: User
) -> FirmwareFile:
    """An admin's file: a .ota is checked, a .bin converted (in a thread: it is CPU work)."""
    if driver_for(device_type) is None:
        raise UNKNOWN_TYPE
    if len(data) > get_settings().firmware_max_bytes:
        raise TOO_LARGE
    if name.lower().endswith(".bin"):
        data = await asyncio.to_thread(ota.encode, data)
    else:
        ota.check(data)
    filename = f"{device_type}/upload-{version}.ota"
    row = FirmwareFile(
        device_type=device_type,
        version=version,
        source=Source.upload,
        test=True,
        sha256=store.sha256(data),
        size=len(data),
        filename=filename,
        uploaded_by=user.id,
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise EXISTS from None
    store.save(filename, data)
    await db.commit()
    log.info("Firmware %s %s uploaded by user %s", device_type, version, user.id)
    return row


async def remove(db: AsyncSession, file_id: int) -> None:
    row = await db.get(FirmwareFile, file_id)
    if row is None:
        raise NOT_FOUND
    if row.source is Source.release:
        raise RELEASE
    await db.delete(row)
    await db.commit()
    store.remove(row.filename)
