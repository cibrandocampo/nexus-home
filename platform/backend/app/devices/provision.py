"""Point each push-capable board at this platform (its `hub_url`), without fighting another platform
that receives its pushes.

The rule (the user's): write this platform's push URL only when the board's `hub_url` is empty, is
this platform's at an older address, or belongs to another platform whose pushes have failed 5 times
in a row; otherwise the board "pushes elsewhere" and an admin can take it over.

A saved address is written the same way, tried again with growing pauses until the board confirms it
(`link.py`); an emptied one is taken off the boards that had it.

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
from app.devices.link import ELSEWHERE, NONE, OWN, Link, confirmed, forget, link
from app.devices.models import Device, DeviceCommand
from app.devices.network import NetworkConfig
from app.devices.service import client_for, get_device, settle_token

log = logging.getLogger(__name__)

TAKE_AFTER_FAILS = 5  # another platform's pushes failed this many times in a row: it is gone

PUSH_UNAVAILABLE = AppError.define(
    409,
    "push_unavailable",
    "Push needs an address for the boards with an IPv4 and firmware that pushes (2.1.0 or later)",
)


async def provision(device_pk: int) -> str | None:
    """Apply the rule to one device; the `push_target` it set, None when the device is gone or the
    board could not be asked (logged; tried again after a pause)."""
    async with get_sessionmaker()() as db:
        config = await network.load(db)
        device = await db.get(Device, device_pk)
        if device is None:
            return None
        entry = link(device_pk, config.revision)
        try:
            target = await _apply(db, device, config, entry, user_id=None)
        except (DeviceError, AppError) as exc:
            log.info("Could not provision push on device %s: %s", device.device_id, exc.code)
            entry.again()
            # Too long, or not one it takes: the same URL will not be accepted later either.
            entry.stopped = isinstance(exc, DeviceError) and exc.code == "invalid_hub_url"
            return None
        if target != OWN or confirmed(device, config):
            entry.settled()
        return target


async def take_over(db: AsyncSession, device_pk: int, user_id: int) -> Device:
    """An admin points the board at this platform, whatever its `hub_url` says."""
    config = await network.load(db)
    device = await get_device(db, device_pk)
    if not device.push_capable or config.push_blocked:
        raise PUSH_UNAVAILABLE
    forget(device_pk)
    entry = link(device_pk, config.revision)
    try:
        await _apply(db, device, config, entry, user_id=user_id, force=True)
    except DeviceError, AppError:
        entry.again()  # the poller sees to it: the board may have been left without its URL
        raise
    return device


async def _apply(
    db: AsyncSession,
    device: Device,
    config: NetworkConfig,
    entry: Link,
    *,
    user_id: int | None,
    force: bool = False,
) -> str:
    if not device.push_capable:
        return await _target(db, device, NONE)
    if config.push_blocked:
        # An address emptied by an admin: this platform's URL goes from the boards, once. An
        # imported one (revision 0) never wrote on them.
        if device.hub_evaluated != config.revision and push.is_own(
            await _hub_url(db, device), await push.instance_id()
        ):
            await _write(db, device, entry, "", user_id, force)
        return await _target(db, device, NONE, config.revision)
    mine = await push.push_url(config)
    current = await _hub_url(db, device)
    entry.emptied = False  # what it holds is known again
    if current == mine:
        await db.refresh(device)  # a push may have confirmed it meanwhile
        if not confirmed(device, config):
            if device.push_state == "ok" and not entry.written:
                # It has nothing new to send, so it would not push until its door moves (a board
                # removed and added again): without its URL and with it again, it does.
                # A push on its way may confirm it meanwhile: it is written back all the same.
                entry.emptied = True
                await _write(db, device, entry, "", user_id, force)
                entry.settled()  # the next read writes it back
            else:
                entry.again()  # it tries by itself: look again later
        return await _target(db, device, OWN, config.revision)
    takeable = not current or push.is_own(current, await push.instance_id())
    if not (force or takeable or (device.push_fails or 0) >= TAKE_AFTER_FAILS):
        return await _target(db, device, ELSEWHERE, config.revision)
    await _write(db, device, entry, mine, user_id, force)
    entry.settled()
    entry.written = True
    if not confirmed(device, config):
        entry.again()  # after the time for its first push
    log.info("Device %s now pushes to this platform (was %r)", device.device_id, current)
    return await _target(db, device, OWN, config.revision)


async def _hub_url(db: AsyncSession, device: Device) -> str:
    await settle_token(db, device)  # after an unconfirmed rotation: use the token the board has
    url = (await client_for(device).settings()).get("hub_url")  # 409 while its firmware updates
    return url if isinstance(url, str) else ""


async def _write(
    db: AsyncSession, device: Device, entry: Link, url: str, user_id: int | None, force: bool
) -> None:
    row = DeviceCommand(
        device_pk=device.id,
        user_id=user_id,
        entity="settings",
        command="push_take_over" if force else "push_provision",
        params={"hub_url": url},
        at=datetime.now(UTC),
        used=True,  # never credited to history events
    )
    try:
        await client_for(device).post("settings", {"hub_url": url})
    except DeviceError as exc:
        if force or not entry.recorded:  # the first of a run: the next ones say the same
            row.result, row.status = exc.code, exc.status
            db.add(row)
            await db.commit()
            entry.recorded = not force
        raise
    row.result, row.status = "ok", 200
    db.add(row)
    await db.commit()


async def _target(
    db: AsyncSession, device: Device, target: str, revision: int | None = None
) -> str:
    """`revision`: the address the board was asked about, None when it was not."""
    device.push_target = target
    if revision is not None:
        device.hub_evaluated = revision
    await db.commit()
    return target
