"""Point each push-capable board at this platform (its `hub_url`), without fighting another platform
that receives its pushes.

The rule (the user's): write this platform's push URL only when the board's `hub_url` is empty, is
this platform's at an older address, or belongs to another platform whose pushes have failed 5 times
in a row; otherwise the board "pushes elsewhere" and an admin can take it over.

Runs from the device's poller task (never inside a push handler: the board waits for that answer),
only on the triggers the poller decides (`poller.DevicePoller`), and from the take-over endpoint.
It talks to the board through the device client directly: the settings module filters fields
through the driver (no `hub_url`) and needs a user.
"""

import logging
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.devices import (
    network,
    push,  # a module: push.py imports the poller, which imports this
)
from app.devices.client import DeviceError
from app.devices.models import Device, DeviceCommand
from app.devices.service import client_for, get_device, settle_token

log = logging.getLogger(__name__)

OWN, ELSEWHERE, NONE = "own", "elsewhere", "none"
TAKE_AFTER_FAILS = 5  # another platform's pushes failed this many times in a row: it is gone

PUSH_UNAVAILABLE = AppError.define(
    409,
    "push_unavailable",
    "Push needs an address for the boards with an IPv4 and firmware that pushes (2.1.0 or later)",
)


async def provision(device_pk: int) -> str | None:
    """Apply the rule to one device; the `push_target` it set, None when the device is gone or the
    board could not be asked (logged; the next trigger tries again)."""
    async with get_sessionmaker()() as db:
        device = await db.get(Device, device_pk)
        if device is None:
            return None
        try:
            return await _apply(db, device, user_id=None)
        except (DeviceError, AppError) as exc:
            log.info("Could not provision push on device %s: %s", device.device_id, exc.code)
            return None


async def take_over(db: AsyncSession, device_pk: int, user_id: int) -> Device:
    """An admin points the board at this platform, whatever its `hub_url` says."""
    device = await get_device(db, device_pk)
    await _apply(db, device, user_id=user_id, force=True)
    return device


async def _apply(
    db: AsyncSession, device: Device, *, user_id: int | None, force: bool = False
) -> str:
    config = await network.load(db)
    if not device.push_capable or config.push_blocked:
        if force:
            raise PUSH_UNAVAILABLE
        return await _target(db, device, NONE)
    mine = await push.push_url(config)
    await settle_token(db, device)  # after an unconfirmed rotation: use the token the board has
    client = client_for(device)  # 409 while its firmware updates
    current = (await client.settings()).get("hub_url")
    current = current if isinstance(current, str) else ""
    if current == mine:
        return await _target(db, device, OWN)
    takeable = not current or push.is_own(current, await push.instance_id())
    if not (force or takeable or (device.push_fails or 0) >= TAKE_AFTER_FAILS):
        return await _target(db, device, ELSEWHERE)
    row = DeviceCommand(
        device_pk=device.id,
        user_id=user_id,
        entity="settings",
        command="push_take_over" if force else "push_provision",
        params={"hub_url": mine},
        at=datetime.now(UTC),
        used=True,  # never credited to history events
    )
    try:
        await client.post("settings", {"hub_url": mine})
    except DeviceError as exc:
        row.result, row.status = exc.code, exc.status
        db.add(row)
        await db.commit()
        raise
    row.result, row.status = "ok", 200
    db.add(row)
    log.info("Device %s now pushes to this platform (was %r)", device.device_id, current)
    return await _target(db, device, OWN)


async def _target(db: AsyncSession, device: Device, target: str) -> str:
    device.push_target = target
    await db.commit()
    return target
