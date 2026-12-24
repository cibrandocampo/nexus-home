"""Boards push their state: `POST /api/devices/push/{instance_id}` (firmware 2.1.0, `push.cpp`).

On every change a board POSTs `{"device_id", "state"}` with its bearer token to its `hub_url`, and
waits for the answer: the handler never calls the board back (no `/info`, no token settling,
nothing through the device client). The poller stays as a slow heartbeat and handles restarts.

The instance id names this platform in the push URL, so a board's `hub_url` is recognised as this
platform's even after DEVICE_BASE_URL changes.
"""

import hmac
import ipaddress
import json
import logging
import secrets
import time
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Request, Response
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_session, get_sessionmaker
from app.core.errors import AppError
from app.devices import poller
from app.devices.bus import StateChanged, WentOnline, bus
from app.devices.client import storable
from app.devices.crypto import decrypt_token
from app.devices.models import Device, PlatformInstance
from app.devices.service import DEVICE_ID
from app.devices.state import received, store_state
from app.devices.updating import is_updating

log = logging.getLogger(__name__)

MAX_BODY = 8192  # a board's state is about 600 bytes
CLOCK_WARN_S = 10  # a board this far from our time gets a warning in the log
CLOCK_WARN_EVERY_S = 3600  # ... at most this often
NOT_FOUND = AppError.define(404, "not_found", "Not found")
TOO_LARGE = AppError.define(413, "push_too_large", "The push is larger than 8 KiB")
BAD_PUSH = AppError.define(400, "invalid_push", "Expected {device_id, state} with an integer rev")
UNAUTHORIZED = AppError.define(401, "unauthorized", "Unknown device or wrong token")

_instance_id: str | None = None
_clock_warned: dict[int, float] = {}  # device pk → when (monotonic) its clock was last warned of


async def instance_id() -> str:
    """This platform's id: created once (16 hex characters), then kept in memory."""
    global _instance_id
    if _instance_id is None:
        async with get_sessionmaker()() as db:
            await db.execute(
                insert(PlatformInstance)
                .values(id=1, instance_id=secrets.token_hex(8))
                .on_conflict_do_nothing(index_elements=["id"])
            )
            _instance_id = await db.scalar(select(PlatformInstance.instance_id))
            await db.commit()
    return _instance_id


def reset() -> None:
    """Forget the cached id (tests empty the tables between runs)."""
    global _instance_id
    _instance_id = None
    _clock_warned.clear()


async def push_url() -> str | None:
    """Where the boards push to; None while DEVICE_BASE_URL is not set."""
    base = get_settings().device_base_url
    return f"{base}/api/devices/push/{await instance_id()}" if base else None


def push_blocked() -> str | None:
    """Why boards cannot push here, or None: they need DEVICE_BASE_URL, with an IPv4 host (a board
    cannot resolve names)."""
    base = get_settings().device_base_url
    if not base:
        return "device_base_url_missing"
    host = base.removeprefix("http://").split(":", 1)[0]
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        return "device_base_url_not_ipv4"
    return None


def push_ready() -> bool:
    return push_blocked() is None


def is_own(hub_url: str, instance: str) -> bool:
    """A push URL of this platform, at whatever address."""
    return hub_url.startswith("http://") and hub_url.endswith(f"/api/devices/push/{instance}")


router = APIRouter(prefix="/devices/push", tags=["devices"])

Db = Annotated[AsyncSession, Depends(get_session)]
InstancePath = Annotated[str, Path(max_length=64)]


async def _body(request: Request) -> bytes:
    try:
        announced = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise BAD_PUSH from None
    if announced > MAX_BODY:
        raise TOO_LARGE
    body = b""
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise TOO_LARGE
    return body


def _parse(body: bytes) -> tuple[str, dict[str, Any]]:
    try:
        push = json.loads(body)
    except ValueError:
        raise BAD_PUSH from None
    if not isinstance(push, dict):
        raise BAD_PUSH
    device_id, state = push.get("device_id"), push.get("state")
    if (
        not isinstance(device_id, str)
        # A board id only (`garage-3562d4`): it goes into the log on a refusal. fullmatch: `$`
        # alone would let a trailing newline through.
        or not DEVICE_ID.fullmatch(device_id)
        or not isinstance(state, dict)
        or not isinstance(state.get("rev"), int)
        or isinstance(state.get("rev"), bool)
        or not storable(push)
    ):
        raise BAD_PUSH
    return device_id, state


def _bearer(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" and token else None


def _matches(encrypted: str | None, token: str) -> bool:
    if encrypted is None:
        return False
    try:
        stored = decrypt_token(encrypted)
    except AppError:  # the key changed: no token matches
        return False
    return hmac.compare_digest(stored.encode(), token.encode())


async def _authenticate(db: AsyncSession, device: Device | None, token: str | None) -> bool:
    """The current token, or the previous one left by an unconfirmed rotation: the board proves
    it kept that one, so it becomes the current one here (without asking the board)."""
    if device is None or token is None:
        return False
    previous = device.token_previous_encrypted
    if _matches(device.token_encrypted, token):
        if previous is not None:  # the board has the new token: the rotation is confirmed
            await db.execute(
                update(Device)
                .where(Device.id == device.id, Device.token_previous_encrypted == previous)
                .values(token_previous_encrypted=None)
            )
            await db.commit()
        return True
    if not _matches(previous, token):
        return False
    swapped = await db.execute(
        update(Device)
        .where(Device.id == device.id, Device.token_previous_encrypted == previous)
        .values(token_encrypted=previous, token_previous_encrypted=None)
    )
    await db.commit()
    if swapped.rowcount:
        log.info("Device %s pushed with its previous token: kept that one", device.device_id)
    return True


def _check_clock(device: Device, state: dict[str, Any], now: datetime) -> None:
    """Warn when the board's date is off: only the log needs it, nothing here depends on it."""
    try:
        off_s = (datetime.fromisoformat(state["time"]) - now).total_seconds()
    except KeyError, TypeError, ValueError:  # no date yet, or none we understand
        return
    last = _clock_warned.get(device.id)
    if abs(off_s) <= CLOCK_WARN_S or (
        last is not None and time.monotonic() - last < CLOCK_WARN_EVERY_S
    ):
        return
    _clock_warned[device.id] = time.monotonic()
    log.warning("The clock of device %s is %+.0f s off", device.device_id, off_s)


@router.post("/{instance}", status_code=204)
async def receive_push(instance: InstancePath, request: Request, db: Db) -> Response:
    if not hmac.compare_digest(instance.encode(), (await instance_id()).encode()):
        raise NOT_FOUND
    ip = ratelimit.client_ip(request)
    ratelimit.PUSH_IP.hit(ip)
    device_id, state = _parse(await _body(request))
    now, number = datetime.now(UTC), received()
    device = await db.scalar(select(Device).where(Device.device_id == device_id))
    if not await _authenticate(db, device, _bearer(request)):
        log.warning("Refused a push for device %s from %s", device_id, ip)
        raise UNAUTHORIZED
    ratelimit.PUSH_DEVICE.hit(str(device.id))
    if is_updating(device.id):  # flashing and restarting: the update follows the board itself
        return Response(status_code=202)
    _check_clock(device, state, now)
    stored = await store_state(db, device.id, state, now, number)
    if stored is not None and stored.suspect:
        # A restart needs /info read again before anything is stored: the poller's job, now.
        await db.commit()
        poller.wake(device.id)
        return Response(status_code=202)
    events: list = []
    if stored is not None and not device.online:  # the row store_state locked and refreshed
        device.online = True
        log.info("Device %s is back online", device.device_id)
        events.append(WentOnline(device.id))
    if stored is not None and stored.changed_rev:
        events.append(StateChanged(device.id, state["rev"]))
    await db.commit()
    for event in events:
        bus.publish(event)
    return Response(status_code=204)
