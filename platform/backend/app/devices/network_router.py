"""/api/settings/devices: the networks to scan and the address the boards reach this app at, for
admins. A PATCH changes only the fields it carries."""

import ipaddress
import logging
from datetime import datetime
from typing import Annotated, Self

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireAdmin
from app.core.db import get_session
from app.core.errors import AppError
from app.devices import link, network, poller, scan
from app.devices.models import Device
from app.devices.network import SCHEME, NetworkConfig

log = logging.getLogger(__name__)

router = APIRouter(prefix="/settings/devices", tags=["settings"])

Db = Annotated[AsyncSession, Depends(get_session)]


def _refused(reason: str, message: str) -> AppError:
    return AppError(422, "invalid_device_address", message, extra={"reason": reason})


def parse_address(value: str) -> str:
    """`http://<private IPv4>:<port>` from what an admin types (the scheme and a final slash are
    optional); "" stays. 422 invalid_device_address, with the reason, otherwise."""
    if not value:
        return ""
    host, _, port = value.removeprefix(SCHEME).removesuffix("/").partition(":")
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError:
        raise _refused("not_ipv4", "Expected http://<IPv4 address>:<port>") from None
    if not network.is_private(ip):
        raise _refused("not_private", "The address must be in a private network")
    if not (port.isascii() and port.isdigit() and len(port) <= 5 and 1 <= int(port) <= 65535):
        raise _refused("port", "The port must be between 1 and 65535")
    return f"{SCHEME}{ip}:{int(port)}"


class NetworkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Checked by scan.addresses, with its own error codes.
    scan_ranges: list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=43)]] | (
        None
    ) = Field(default=None, min_length=1, max_length=16)
    device_base_url: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None
    ) = None  # checked by parse_address; "" = not set

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.scan_ranges is None and self.device_base_url is None:
            raise ValueError("Nothing to change")
        return self


class BoardOut(BaseModel):
    id: int
    name: str
    # offline, off, polled, refused, elsewhere, failing, checking or sending (link.status)
    status: str


class NetworkOut(BaseModel):
    scan_ranges: list[str]
    device_base_url: str | None
    address_problem: str | None  # device_base_url_missing, _not_ipv4 or _not_private
    boards: list[BoardOut]
    updated_at: datetime | None


async def _out(db: AsyncSession, config: NetworkConfig) -> NetworkOut:
    devices = await db.scalars(select(Device).order_by(Device.name, Device.id))
    return NetworkOut(
        scan_ranges=list(config.scan_ranges),
        device_base_url=config.base_url or None,
        address_problem=config.address_problem,
        boards=[BoardOut(id=d.id, name=d.name, status=link.status(d, config)) for d in devices],
        updated_at=config.updated_at,
    )


@router.get("")
async def read(_: RequireAdmin, db: Db) -> NetworkOut:
    return await _out(db, await network.load(db))


@router.patch("")
async def change(body: NetworkIn, admin: RequireAdmin, db: Db) -> NetworkOut:
    admin_id = admin.id
    if body.scan_ranges is not None:
        scan.addresses(body.scan_ranges)
    address = None if body.device_base_url is None else parse_address(body.device_base_url)
    config = await network.save(
        db, scan_ranges=body.scan_ranges, base_url=address, user_id=admin_id
    )
    log.info("Device network settings saved by user %s", admin_id)
    if address is not None:
        poller.wake_all()
    return await _out(db, config)
