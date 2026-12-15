"""The one conditional write of a board's `/state`, shared by every path that reads it (the poller,
the refresh, commands, and the push endpoint).

Called after the board answered, never while waiting for one. It locks the device row, so two
writers of the same board are serialised, and never puts an older state over a newer one: with
pushes and a slow heartbeat a stale write would stay until the next change.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.types import MAX_DB_INT
from app.devices.models import Device

REBOOT_SLACK_S = 5  # uptime and wall clock drift apart by a request or two, not by this much


@dataclass(frozen=True)
class Stored:
    accepted: bool  # the state was stored
    # ... and it is a new state: its `rev` differs from the stored one, or it is the first after a
    # restart (`rev` starts again at boot, so an equal `rev` says nothing): publish StateChanged
    changed_rev: bool
    restarted: bool  # ... and it is the first state stored after a restart: publish Rebooted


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


def accepts(device: Device, state: dict[str, Any], read_at: datetime, restart: bool) -> bool:
    """Whether `state`, read at `read_at`, may replace the stored one.

    - Not a restart: when its `rev` is not older. The same `rev` is stored too: counters such as
      the door's `since_s` move without changing `rev`, and the pages show them.
    - A restart (`rev` lives in the board's RAM and starts again at boot): when the stored state
      was read before the boot (with a slack for the clocks). A second writer that detects the same
      restart later finds a state already read after the boot, and is turned down.
    """
    if not restart:
        return device.rev is None or state["rev"] >= device.rev
    if device.state_at is None:
        return True
    boot = read_at - timedelta(seconds=_uptime(state) or 0)
    return device.state_at < boot + timedelta(seconds=REBOOT_SLACK_S)


async def store_state(
    db: AsyncSession,
    device_pk: int,
    state: dict[str, Any],
    read_at: datetime,
    *,
    restart: bool = False,
) -> Stored | None:
    """Store a board's `/state` answer (with an int `rev`) under the device row's lock.

    `last_seen_at` always moves (never backwards); everything else (`state`, `rev`, `uptime_s`,
    `state_at`) only when the state is accepted, so a rejected answer from a rebooted board cannot
    hide the restart from the next poll. The caller commits, then publishes. None when the device
    no longer exists.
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
    if not accepts(device, state, read_at, restart):
        return Stored(accepted=False, changed_rev=False, restarted=False)
    previous = device.rev
    device.state = state
    device.rev = state["rev"]
    device.uptime_s = _uptime(state)
    device.state_at = read_at
    _push_status(device, state)
    changed = restart or previous != state["rev"]
    return Stored(accepted=True, changed_rev=changed, restarted=restart)
