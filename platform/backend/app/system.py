"""/api/system/status: the platform's own state, for the Settings page.

Every user sees the version, how long it has run, its devices and the firmware catalogue's last
GitHub check; admins also see how it is configured (email, the scanned ranges, the address the
boards download firmware from). No database field: without a database nobody can sign in to ask.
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
from app.emails import settings as email_settings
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
    push: int  # boards that push their state to this platform without failing
    push_failing: int  # boards that should and cannot


class FirmwareStatus(BaseModel):
    checked_at: datetime | None  # the last GitHub check, None before the first
    ok: bool | None
    error: str | None
    latest: dict[str, str | None]  # device type → newest stable release in the catalogue


class AdminStatus(BaseModel):
    email_configured: bool
    scan_ranges: list[str]
    device_base_url: str | None
    push_ready: bool  # boards can push here: an address set, with an IPv4
    push_blocked: str | None  # why not: device_base_url_missing, device_base_url_not_ipv4


class SystemStatus(BaseModel):
    version: str
    started_at: datetime | None
    devices: DevicesStatus
    poll_interval_s: float
    heartbeat_s: float
    firmware: FirmwareStatus
    admin: AdminStatus | None = None


@router.get("/status")
async def status(user: RequireUser, db: Db) -> SystemStatus:
    settings = get_settings()
    config = await network.load(db)
    devices = (await db.scalars(select(Device))).all()
    last = await firmware.last_sync(db)
    latest = {kind: getattr(await latest_release(db, kind), "version", None) for kind in DRIVERS}
    answer = SystemStatus(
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
    if user.role == Role.admin:
        answer.admin = AdminStatus(
            email_configured=email_settings.usable(await email_settings.load(db)),
            scan_ranges=list(config.scan_ranges),
            device_base_url=config.base_url or None,
            push_ready=config.push_blocked is None,
            push_blocked=config.push_blocked,
        )
    return answer
