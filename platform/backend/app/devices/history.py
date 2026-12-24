"""Event history: the boards' logs, collected once, with the dates the boards gave them.

A board keeps its last 64 events in RAM, newest first, numbered (`seq`) from 1 at each start and
dated by itself (`at`), and loses them on a restart. The collector reads `GET /log` when the poller
publishes a change (and at least every LOG_READ_EVERY_S per online device) and stores the entries
after the last one it has of that run of the board (`DeviceBoot.last_seq`).
"""

import asyncio
import contextlib
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, NamedTuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.core.types import MAX_DB_INT
from app.devices import poller
from app.devices.bus import Rebooted, StateChanged, bus
from app.devices.client import DeviceError
from app.devices.commands import attribute
from app.devices.models import Device, DeviceEvent
from app.devices.service import client_for
from app.devices.state import board_date, boot_id, newest_boot

log = logging.getLogger(__name__)

LOG_SIZE = 64  # entries a garage board keeps
UINT32_MAX = 2**32 - 1
NAME = re.compile(r"^[a-z0-9_]{1,32}\Z")


class Entry(NamedTuple):
    seq: int
    t: int
    at: datetime | None  # None: the board did not know the date yet
    event: str
    source: str
    reason: str
    value: int


@dataclass
class Log:
    boot_id: str
    entries: list[Entry]  # oldest first


def _count(value: object, maximum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= maximum


def parse_log(answer: dict[str, Any]) -> Log:
    """The `/log` answer, oldest first; malformed entries are skipped."""
    boot, events = boot_id(answer), answer.get("events")
    if boot is None or not isinstance(events, list):
        raise DeviceError(200, "device_bad_answer", "Not a /log answer")
    entries = []
    for e in reversed(events):
        if not isinstance(e, dict):
            continue
        seq, t, value, at = e.get("seq"), e.get("t"), e.get("value"), board_date(e.get("at"))
        # `t` is not compared with the board's uptime: a counter that fell behind loses no event.
        if not (_count(seq, UINT32_MAX) and _count(t, MAX_DB_INT) and _count(value, UINT32_MAX)):
            continue
        if at is None and e.get("at") is not None:
            continue
        # Names are firmware identifiers (`door_opening`, `api`): anything else, a NUL or a lone
        # surrogate included, would not even go into the database.
        event, source, reason = names = (e.get("event"), e.get("source"), e.get("reason"))
        if not all(isinstance(n, str) and NAME.match(n) for n in names):
            continue
        entries.append(Entry(seq, t, at, event[:32], source[:16], reason[:32], value))
    return Log(boot, entries)


async def store_log(db: AsyncSession, device: Device, board_log: Log, now: datetime) -> int | None:
    """Store the new entries of `board_log`; returns how many, None when the device is gone.

    An entry the board has not dated yet stops the reading there: a later one gets it with its date.
    """
    # The device before its boot, as store_state does: the events reference both, and the other
    # order could deadlock with a state being stored.
    held = select(Device.id).where(Device.id == device.id)
    if await db.scalar(held.with_for_update(read=True, key_share=True)) is None:
        return None
    boot = await db.scalar(
        newest_boot(device.id, board_log.boot_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if boot is None:  # its state is not stored yet: the poller does it, then this log is read again
        poller.wake(device.id)
        return 0
    oldest = now - timedelta(days=get_settings().event_retention_days)
    last, lost, fresh = boot.last_seq, False, []
    for entry in board_log.entries:
        if entry.seq <= last:
            continue
        if entry.at is None:
            break
        lost = lost or (last > 0 and entry.seq != last + 1)
        last = entry.seq
        if entry.at >= oldest:  # an older one would go in the next clean-up
            fresh.append(entry)
    boot.last_seq = last
    if lost:
        log.warning(
            "Device %s logged more than %d events between two reads", device.device_id, LOG_SIZE
        )
    rows = [DeviceEvent(device_pk=device.id, boot_id=boot.id, **entry._asdict()) for entry in fresh]
    await attribute(db, device.id, rows)  # before adding them: its queries must not see them
    db.add_all(rows)
    await db.commit()
    return len(fresh)


async def collect(device_pk: int) -> int | None:
    """Read one device's log and store what is new; None when it could not be read."""
    async with get_sessionmaker()() as db:
        snapshot = await db.get(Device, device_pk)
    if snapshot is None or snapshot.firmware_outdated:  # its log has no numbers and no dates
        return None
    try:
        board_log = parse_log(await client_for(snapshot).log())
    except (DeviceError, AppError) as exc:
        log.debug("Log of device %s not read: %s", snapshot.device_id, getattr(exc, "code", exc))
        return None
    now = datetime.now(UTC)
    async with get_sessionmaker()() as db:
        return await store_log(db, snapshot, board_log, now)


class Collector:
    """Reads logs on the poller's events, and every LOG_READ_EVERY_S per online device."""

    def __init__(self) -> None:
        self.queue = bus.subscribe()
        self.last_read: dict[int, float] = {}

    async def due(self) -> list[int]:
        loop_now = asyncio.get_running_loop().time()
        every = get_settings().log_read_every_s
        async with get_sessionmaker()() as db:
            online = list(await db.scalars(select(Device.id).where(Device.online.is_(True))))
        return [pk for pk in online if loop_now - self.last_read.get(pk, -every) >= every]

    async def read(self, device_pk: int) -> None:
        """One device; its failure never stops the reads of the others."""
        self.last_read[device_pk] = asyncio.get_running_loop().time()
        try:
            await collect(device_pk)
        except Exception:
            log.exception("Reading the log of device %s failed", device_pk)

    async def step(self, wait_s: float) -> None:
        with contextlib.suppress(TimeoutError):
            event = await asyncio.wait_for(self.queue.get(), wait_s)
            if isinstance(event, StateChanged | Rebooted):
                await self.read(event.device_pk)
        for pk in await self.due():
            await self.read(pk)

    async def run(self) -> None:
        while True:
            try:
                await self.step(1.0)
            except Exception:
                log.exception("Event history collection failed")
                await asyncio.sleep(1.0)

    def close(self) -> None:
        bus.unsubscribe(self.queue)


_collector: Collector | None = None


def start() -> asyncio.Task:
    """Subscribe before the poller starts, so its first events are not missed."""
    global _collector
    _collector = Collector()
    return asyncio.create_task(_collector.run(), name="history-collector")


async def stop(task: asyncio.Task) -> None:
    global _collector
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    collector, _collector = _collector, None  # set by start(), which the lifespan ran first
    collector.close()
