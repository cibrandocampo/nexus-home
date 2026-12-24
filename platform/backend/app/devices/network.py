"""The network settings of the devices: the ranges a scan looks at, and the address the boards reach
this app at. One row (`device_network`), edited by admins (Settings → Services).

SCAN_RANGES and DEVICE_BASE_URL only fill an empty table (`import_from_env`, on start); nothing else
reads them. Every reader loads the row with the session it has, before contacting a board: a change
counts at once, with no restart.
"""

import ipaddress
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.devices.models import DeviceNetwork
from app.devices.scan import addresses

log = logging.getLogger(__name__)

SCHEME: Final = "http://"
# Where a board may send its token, which every push carries.
PRIVATE: Final = tuple(
    ipaddress.IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
_LOCK: Final = 0x6E6574776F726B  # "network": the advisory lock of the one row


def is_private(ip: ipaddress.IPv4Address) -> bool:
    return any(ip in network for network in PRIVATE)


def _split(text: str) -> list[str]:
    return [item.strip() for item in text.split(",") if item.strip()]


@dataclass(frozen=True)
class NetworkConfig:
    scan_ranges: tuple[str, ...] = ()
    base_url: str = ""  # `http://<IPv4>:<port>`, "" = not set; an imported one may hold a name
    revision: int = 0  # 0: imported from .env; otherwise when it was saved (Unix seconds)
    updated_at: datetime | None = None

    @property
    def push_blocked(self) -> str | None:
        """Why boards cannot push here, or None: they need an address, with an IPv4 host (a board
        cannot resolve names)."""
        if not self.base_url:
            return "device_base_url_missing"
        return None if self._ip() else "device_base_url_not_ipv4"

    @property
    def address_problem(self) -> str | None:
        """What to tell an admin about the address: why it is blocked, or that it is not one of a
        private network (only an imported one: it works, but the boards' tokens go there)."""
        if self.push_blocked:
            return self.push_blocked
        return None if is_private(self._ip()) else "device_base_url_not_private"

    def _ip(self) -> ipaddress.IPv4Address | None:
        try:
            return ipaddress.IPv4Address(self.base_url.removeprefix(SCHEME).split(":", 1)[0])
        except ValueError:
            return None


def to_config(row: DeviceNetwork | None) -> NetworkConfig:
    if row is None:
        return NetworkConfig()
    return NetworkConfig(
        scan_ranges=tuple(_split(row.scan_ranges)),
        base_url=row.device_base_url,
        revision=row.address_revision,
        updated_at=row.updated_at,
    )


async def load(db: AsyncSession) -> NetworkConfig:
    """The settings as they are in the database now, whatever the session has already read."""
    return to_config(await db.get(DeviceNetwork, 1, populate_existing=True))


async def _lock_row(db: AsyncSession) -> DeviceNetwork | None:
    """The row, nobody else writing it until this transaction ends (an advisory lock: the first
    save has no row to lock yet)."""
    await db.execute(select(func.pg_advisory_xact_lock(_LOCK)))
    return await db.get(DeviceNetwork, 1, populate_existing=True)


async def save(
    db: AsyncSession,
    *,
    scan_ranges: list[str] | None = None,
    base_url: str | None = None,
    user_id: int | None,
) -> NetworkConfig:
    """Write what is given (None leaves it as it is) and commit. Saving the address, even the same
    one, is a new revision, never used before: also after a downgrade or a restored backup."""
    row = await _lock_row(db)
    if row is None:
        row = DeviceNetwork(id=1, scan_ranges="", device_base_url="", address_revision=0)
        db.add(row)
    if scan_ranges is not None:
        row.scan_ranges = ", ".join(scan_ranges)
    if base_url is not None:
        row.device_base_url = base_url
        row.address_revision = max(int(time.time()), row.address_revision + 1)
    row.updated_by = user_id
    row.updated_at = func.now()  # also when the values are the same
    await db.commit()
    await db.refresh(row)
    return to_config(row)


async def import_from_env(db: AsyncSession) -> bool:
    """Fill an empty table from SCAN_RANGES and DEVICE_BASE_URL (an upgrade, a first start)."""
    if await _lock_row(db) is not None:
        await db.rollback()
        return False
    settings = get_settings()
    ranges = _split(settings.scan_ranges)
    try:
        addresses(ranges)
    except AppError as exc:
        log.warning("SCAN_RANGES not imported (%s): set the networks in Settings", exc.code)
        ranges = []
    base_url = settings.device_base_url
    port = base_url.removeprefix(SCHEME).partition(":")[2]
    if port and not 1 <= int(port) <= 65535:
        log.warning("DEVICE_BASE_URL not imported (its port): set the address in Settings")
        base_url = ""
    db.add(DeviceNetwork(id=1, scan_ranges=", ".join(ranges), device_base_url=base_url))
    await db.commit()
    log.info("Networks and address for the boards imported from the environment")
    return True
