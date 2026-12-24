"""/api/system/status: the platform's own state, for the Settings page.

Every user sees the version, how long it has run, its devices and the firmware catalogue's last
GitHub check. How it is configured has its own endpoints, for admins (/api/settings).
No database field: without a database nobody can sign in to ask.
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireUser
from app.core.config import get_settings
from app.core.db import get_session
from app.devices import link, network
from app.devices.drivers import DRIVERS
from app.devices.models import Device
from app.firmware import service as firmware
from app.firmware.updates import latest_release

router = APIRouter(prefix="/system", tags=["system"])

Db = Annotated[AsyncSession, Depends(get_session)]

_started_at: datetime | None = None


def mark_started() -> None:
    """Called once by the lifespan."""
    global _started_at
    _started_at = datetime.now(UTC)


class DevicesStatus(BaseModel):
    total: int
    online: int
    push: int  # boards that push their state to this platform without failing
    push_failing: int  # boards that should and cannot


class FirmwareStatus(BaseModel):
    checked_at: datetime | None  # the last GitHub check, None before the first
    ok: bool | None
    error: str | None
    latest: dict[str, str | None]  # device type → newest stable release in the catalogue


class SystemStatus(BaseModel):
    version: str
    started_at: datetime | None
    devices: DevicesStatus
    poll_interval_s: float
    heartbeat_s: float
    firmware: FirmwareStatus


@router.get("/status")
async def status(_: RequireUser, db: Db) -> SystemStatus:
    settings = get_settings()
    config = await network.load(db)
    devices = (await db.scalars(select(Device))).all()
    last = await firmware.last_sync(db)
    latest = {kind: getattr(await latest_release(db, kind), "version", None) for kind in DRIVERS}
    return SystemStatus(
        version=settings.app_version,
        started_at=_started_at,
        devices=DevicesStatus(
            total=len(devices),
            online=sum(d.online for d in devices),
            push=sum(link.pushes_here(d, config) for d in devices),
            push_failing=sum(link.status(d, config) == "failing" for d in devices),
        ),
        poll_interval_s=settings.poll_interval_s,
        heartbeat_s=settings.heartbeat_s,
        firmware=FirmwareStatus(
            checked_at=last.checked_at if last else None,
            ok=last.ok if last else None,
            error=last.error if last else None,
            latest=latest,
        ),
    )
