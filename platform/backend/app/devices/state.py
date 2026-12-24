"""The one conditional write of a board's `/state`, shared by every path that reads it (the poller,
the refresh, commands, and the push endpoint).

Called after the board answered, never while waiting for one. It locks the device row, so two
writers of the same board are serialised, and never puts an older state over a newer one: with
pushes and a slow heartbeat a stale write would stay until the next change.

Which one is older is told by the board (`boot_id`, drawn at every start, and `rev`, which counts
from there) and by the order in which the answers arrived here. Never by a clock: the board's runs
slow, and on 2026-12-23 a rule based on its uptime froze the stored state for good.
"""

import itertools
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.types import MAX_DB_INT
from app.devices.models import Device, DeviceBoot

BOOT_ID = re.compile(r"[0-9a-f]{8}")
DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", re.ASCII)

_arrivals = itertools.count(1)
_last_stored: dict[int, int] = {}  # device pk → number of its stored state, while this process runs


def received() -> int:
    """The place of an answer or push in the order of arrival: call it as soon as one is here. The
    platform is one process (entrypoint.sh), so one counter orders everything."""
    return next(_arrivals)


def boot_id(state: dict[str, Any]) -> str | None:
    """The run of the board a state belongs to; None from firmware before 3.0.0."""
    value = state.get("boot_id")
    return value if isinstance(value, str) and BOOT_ID.fullmatch(value) else None


def board_date(value: object) -> datetime | None:
    """A date as the boards write it (`2026-12-23T17:00:00Z`); None for null or anything else."""
    if not isinstance(value, str) or not DATE.fullmatch(value):
        return None
    try:
        return datetime.fromisoformat(value).astimezone(UTC)
    except ValueError:  # the 30th of February
        return None


@dataclass(frozen=True)
class Stored:
    accepted: bool  # the state was stored
    # ... and it is a new state: its `rev` differs from the stored one, or it is the first after a
    # restart (`rev` starts again at boot, so an equal `rev` says nothing): publish StateChanged
    changed_rev: bool
    restarted: bool  # ... and it is the first state stored after a restart: publish Rebooted
    # Not stored: it seems to come from another run of the board, and the caller did not confirm it
    # (`new_boot`). The poller has to read the board.
    suspect: bool = False


LATE = Stored(accepted=False, changed_rev=False, restarted=False)
SUSPECT = Stored(accepted=False, changed_rev=False, restarted=False, suspect=True)


def _uptime(state: dict[str, Any]) -> int | None:
    uptime = state.get("uptime_s")
    return uptime if isinstance(uptime, int) and 0 <= uptime <= MAX_DB_INT else None


PUSH_STATES = {"off", "ok", "failing"}


def _push_status(device: Device, state: dict[str, Any]) -> None:
    """The board's push status (`state.push`, firmware 2.1.0+). A state that carries it proves the
    board pushes, even before its `/info` is read again (a board updated before this platform)."""
    push = state.get("push")
    if not isinstance(push, dict):
        device.push_state = device.push_fails = None
        return
    device.push_capable = True
    status, fails = push.get("state"), push.get("fails")
    device.push_state = status if status in PUSH_STATES else None
    ok = isinstance(fails, int) and not isinstance(fails, bool) and 0 <= fails <= 65535
    device.push_fails = fails if ok else None


async def _store_boot(
    db: AsyncSession, device_pk: int, boot: str, state: dict[str, Any], *, new: bool
) -> None:
    """The `DeviceBoot` of a stored state, which the history hangs its events on. A new run has a
    row of its own, also when the board repeats a `boot_id`."""
    row = None
    if not new:  # there may be none yet: a device from before the boots were kept this way
        row = await db.scalar(newest_boot(device_pk, boot))
    if row is None:
        row = DeviceBoot(device_pk=device_pk, board_boot_id=boot)
        db.add(row)
    if row.started_at is None:
        row.started_at = board_date(state.get("booted_at"))


def newest_boot(device_pk: int, boot: str) -> Select[tuple[DeviceBoot]]:
    return (
        select(DeviceBoot)
        .where(DeviceBoot.device_pk == device_pk, DeviceBoot.board_boot_id == boot)
        .order_by(DeviceBoot.id.desc())
        .limit(1)
    )


async def store_state(
    db: AsyncSession,
    device_pk: int,
    state: dict[str, Any],
    read_at: datetime,
    number: int,
    *,
    new_boot: bool = False,
) -> Stored | None:
    """Store a board's `/state` answer (with an int `rev`) under the device row's lock.

    `number` is its place in the order of arrival (`received`). `new_boot`: the caller checked with
    `/info` that the board started again; without it, a state of another run is not stored but
    `suspect`. Any state of the run already stored is stored when its `rev` is not older: with the
    same `rev` too, as counters such as the door's `since_s` move without changing it.

    `last_seen_at` always moves (never backwards); everything else only when the state is stored.
    The caller commits, then publishes. None when the device no longer exists.
    """
    device = await db.scalar(
        select(Device)
        .where(Device.id == device_pk)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if device is None:
        return None
    if device.last_seen_at is None or read_at > device.last_seen_at:
        device.last_seen_at = read_at
    if number < _last_stored.get(device_pk, 0):
        return LATE  # one that arrived after it is already stored
    boot = boot_id(state)
    first = device.state is None
    # Firmware before 3.0.0 says nothing about its restarts: what it sends is stored as it comes.
    same_run = boot == device.boot_id and (
        boot is None or device.rev is None or state["rev"] >= device.rev
    )
    if not (first or same_run or new_boot):
        return SUSPECT
    restarted = not (first or same_run)
    changed = first or restarted or device.rev != state["rev"]
    device.state = state
    device.rev = state["rev"]
    device.boot_id = boot
    device.uptime_s = _uptime(state)
    device.state_at = read_at
    _push_status(device, state)
    if boot is not None:
        await _store_boot(db, device.id, boot, state, new=first or restarted)
    _last_stored[device_pk] = number
    return Stored(accepted=True, changed_rev=changed, restarted=restarted)
