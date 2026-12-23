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
# ... plus the board's clock drift, which grows with its uptime: generous, so a real restart is
# never taken for the same boot (that would turn its lower `rev` down until it caught up).
CLOCK_DRIFT = 0.01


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


def same_boot(device: Device, state: dict[str, Any], read_at: datetime) -> bool:
    """Whether the stored state was read after the boot `state` reports: no restart since then,
    whatever the restart check said.

    The check compares the uptime with the time since the stored read, so a long gap without reads
    (the platform itself switched off for the night) lets the board's clock drift past its slack,
    and a running board looks restarted. Its boot, measured from its uptime, is still before the
    stored read.
    """
    if device.state_at is None:
        return False
    uptime = _uptime(state) or 0
    boot = read_at - timedelta(seconds=uptime)
    slack = REBOOT_SLACK_S + CLOCK_DRIFT * uptime
    return device.state_at >= boot + timedelta(seconds=slack)


def accepts(device: Device, state: dict[str, Any], read_at: datetime, restart: bool) -> bool:
    """Whether `state`, read at `read_at`, may replace the stored one.

    - Not a restart: when its `rev` is not older. The same `rev` is stored too: counters such as
      the door's `since_s` move without changing `rev`, and the pages show them.
    - A restart (`rev` lives in the board's RAM and starts again at boot): always, once
      `same_boot` has ruled out a stored state read after that boot. A second writer that
      detects the same restart later finds a state already read after the boot: a normal read for
      it (`store_state` also turns it down when it is an older read of the same `rev`).
    """
    if restart:
        return True
    return device.rev is None or state["rev"] >= device.rev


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
    late = False
    if restart and same_boot(device, state, read_at):
        restart = False  # a long gap, not a restart (see same_boot)
        # ... or a second writer of a restart already stored, with an older read of it
        late = state["rev"] == device.rev and read_at < device.state_at
    if late or not accepts(device, state, read_at, restart):
        return Stored(accepted=False, changed_rev=False, restarted=False)
    previous = device.rev
    device.state = state
    device.rev = state["rev"]
    device.uptime_s = _uptime(state)
    device.state_at = read_at
    _push_status(device, state)
    changed = restart or previous != state["rev"]
    return Stored(accepted=True, changed_rev=changed, restarted=restart)
