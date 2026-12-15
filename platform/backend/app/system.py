"""/api/system/status: the platform's own state, for the Settings page.

Every user sees the version, how long it has run, its devices and the firmware catalogue's last
GitHub check; admins also see how it is configured (email, the scanned ranges, the address the
boards download firmware from). No database field: without a database nobody can sign in to ask.
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireUser
from app.core.config import get_settings
from app.core.db import get_session
from app.devices import scan
from app.devices.drivers import DRIVERS
from app.devices.models import Device
from app.firmware import service as firmware
from app.firmware.updates import latest_release
from app.users.models import Role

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
    push: (
        int  # boards that push their state (phase B of the navigation-and-push plan); 0 until then
    )


class FirmwareStatus(BaseModel):
    checked_at: datetime | None  # the last GitHub check, None before the first
    ok: bool | None
    error: str | None
    latest: dict[str, str | None]  # device type → newest stable release in the catalogue


class AdminStatus(BaseModel):
    email_configured: bool
    scan_ranges: list[str]
    device_base_url: str | None


class SystemStatus(BaseModel):
    version: str
    started_at: datetime | None
    devices: DevicesStatus
    poll_interval_s: float
    firmware: FirmwareStatus
    admin: AdminStatus | None = None


@router.get("/status")
async def status(user: RequireUser, db: Db) -> SystemStatus:
    settings = get_settings()
    total, online = (
        await db.execute(
            select(func.count(), func.count().filter(Device.online.is_(True))).select_from(Device)
        )
    ).one()
    last = await firmware.last_sync(db)
    latest = {kind: getattr(await latest_release(db, kind), "version", None) for kind in DRIVERS}
    answer = SystemStatus(
        version=settings.app_version,
        started_at=_started_at,
        devices=DevicesStatus(total=total, online=online, push=0),
        poll_interval_s=settings.poll_interval_s,
        firmware=FirmwareStatus(
            checked_at=last.checked_at if last else None,
            ok=last.ok if last else None,
            error=last.error if last else None,
            latest=latest,
        ),
    )
    if user.role == Role.admin:
        host = settings.smtp_host.strip()
        answer.admin = AdminStatus(
            email_configured=bool(host) and host != "localhost",
            scan_ranges=scan.configured_ranges(),
            device_base_url=settings.device_base_url or None,
        )
    return answer
