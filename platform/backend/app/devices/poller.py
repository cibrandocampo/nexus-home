"""State polling: one task per registered device, under a supervisor started in the lifespan.

The one exception to "background work only in core/scheduler.py" (platform-backend): device I/O
runs continuously, one small task per board. Each task reads `GET /state` every POLL_INTERVAL_S,
stores it through `state.store_state`, tracks online/offline and reboots, and publishes on the bus.
"""

import asyncio
import contextlib
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.devices import link, network, provision
from app.devices.bus import Rebooted, StateChanged, WentOffline, WentOnline, bus
from app.devices.client import DeviceClient, DeviceError
from app.devices.link import pushes_here
from app.devices.models import Device
from app.devices.network import NetworkConfig
from app.devices.service import DEVICE_NOT_FOUND, apply_info, check_info, client_for, settle_token
from app.devices.state import Stored, boot_id, received, store_state
from app.devices.updating import BUSY, is_rotating, is_updating

log = logging.getLogger(__name__)

RESYNC_S = 30  # the supervisor re-reads the registry this often (and when notified)
RESTART_PAUSE_S = 5  # after an unexpected error in a device task
RETRY_S = 0.5  # after a failed poll, while the device still counts as online
REFRESH_READS = 3  # a refresh gives up after this many reads that another write overtook


@dataclass
class Answer:
    state: dict[str, Any]
    read_at: datetime
    number: int  # its place in the order of arrival
    new_boot: bool  # of another run than the snapshot's, confirmed with /info
    info: dict[str, Any] | None  # read after a restart or when never read, None otherwise


def interval(device: Device, config: NetworkConfig) -> float:
    """Seconds between reads: a board that pushes to this platform without failing only needs a
    heartbeat (it proves the board is alive and repairs a lost push); any other one is polled."""
    settings = get_settings()
    return settings.heartbeat_s if pushes_here(device, config) else settings.poll_interval_s


class DevicePoller:
    """Polls one device; `poll_once` returns the seconds until the next poll, None when the
    device is no longer registered. No database connection is held while the board answers, except
    to settle an unconfirmed token rotation (rare, and `settle_token` works on the row)."""

    def __init__(self, device_pk: int) -> None:
        self.device_pk = device_pk
        self.failures = 0
        self.woken = asyncio.Event()  # set by wake(): read now instead of after the delay
        self.provisioned = False  # the first read after the process started provisions push

    async def poll_once(self) -> float | None:
        settings = get_settings()
        if is_updating(self.device_pk):
            # Flashing and restarting: silent on purpose, so no failed poll and no offline flag.
            # The update follows the board itself; polling resumes when it ends.
            return settings.poll_interval_s
        async with get_sessionmaker()() as db:
            config = await network.load(db)
            snapshot = await db.get(Device, self.device_pk)  # detached on close, fields loaded
        if snapshot is None:
            return None
        try:
            answer: Answer | Exception = await _ask(snapshot)
        except (DeviceError, AppError) as exc:
            if isinstance(exc, BUSY):  # an update claimed it after the check above: a skipped poll
                return settings.poll_interval_s
            answer = exc
        if isinstance(answer, DeviceError) and answer.status == 401:
            return await self._refused(snapshot, config)
        async with get_sessionmaker()() as db:
            if isinstance(answer, Exception):
                device = await db.get(Device, self.device_pk)
                if device is None:
                    return None
                events = self._failed(device, answer)
            else:
                self.failures = 0
                device, events, stored = await _answered(db, self.device_pk, answer)
                if device is None:
                    return None
                if stored.suspect:  # the row changed while the board answered: read again, now
                    await db.commit()
                    for event in events:
                        bus.publish(event)
                    return 0
            online, failing = device.online, self.failures > 0
            await db.commit()
        for event in events:
            bus.publish(event)
        if not isinstance(answer, Exception) and self._provision_due(
            snapshot, device, answer, config
        ):
            self.provisioned = True
            target = await provision.provision(self.device_pk)
            if target is not None:
                device.push_target = target
        link.seen(device, config)
        if not online:
            return settings.poll_offline_interval_s
        # A failed poll already waited its timeout: try again soon, so offline is noticed in about
        # POLL_OFFLINE_AFTER timeouts.
        return RETRY_S if failing else interval(device, config)

    async def _refused(self, used: Device, config: NetworkConfig) -> float:
        """The board answered, but refuses the token of `used`: it is online, and marked unless the
        token is known to be another one by now."""
        if is_rotating(self.device_pk):
            return get_settings().poll_interval_s
        async with get_sessionmaker()() as db:
            if used.token_previous_encrypted is not None:  # a rotation the board did not confirm
                device = await db.get(Device, self.device_pk)
                try:
                    if device is None or await settle_token(db, device):
                        return RETRY_S  # read again, with the token it accepts
                except AppError:  # an update claimed it
                    return get_settings().poll_interval_s
            device = await db.get(
                Device, self.device_pk, with_for_update=True, populate_existing=True
            )
            if device is None or device.token_encrypted != used.token_encrypted:
                return RETRY_S  # replaced (or removed) while the read waited
            self.failures = 0
            back = not device.online
            if not device.token_refused:
                log.warning("Device %s refuses the stored token", device.device_id)
            device.online = device.token_refused = True
            device.last_seen_at = datetime.now(UTC)
            await db.commit()
        if back:
            bus.publish(WentOnline(device.id))
        return interval(device, config)

    def _provision_due(
        self, before: Device, after: Device, answer: Answer, config: NetworkConfig
    ) -> bool:
        """Provisioning runs only on these reads, not on every one: the first after the process
        started, a restart, and, never before the pause of the last try ends: a try that failed, an
        address not written or not confirmed yet, a URL taken off to be written again, a
        board pushing elsewhere whose pushes keep failing, and a heartbeat that finds a change no
        push brought (the board may push to another platform now)."""
        if not self.provisioned or answer.new_boot:
            return True
        entry = link.link(self.device_pk, config.revision)
        if not entry.ready():
            return False
        if entry.tries or entry.emptied:
            return True
        if after.push_capable and after.hub_evaluated != config.revision:
            return True
        if after.push_target == provision.ELSEWHERE:
            return (after.push_fails or 0) >= provision.TAKE_AFTER_FAILS
        missed = before.rev is not None and answer.state["rev"] > before.rev
        return pushes_here(before, config) and missed  # a heartbeat read, whatever the intervals

    def _failed(self, device: Device, exc: Exception) -> list:
        self.failures += 1
        code = getattr(exc, "code", type(exc).__name__)
        log.debug("Poll of device %s failed: %s", device.device_id, code)
        if device.online and self.failures >= get_settings().poll_offline_after:
            device.online = False
            log.info("Device %s is offline", device.device_id)
            return [WentOffline(device.id)]
        return []

    async def run(self) -> None:
        while True:
            try:
                delay = await self.poll_once()
            except Exception:
                log.exception("Polling device %s failed unexpectedly", self.device_pk)
                delay = RESTART_PAUSE_S
            if delay is None:
                return
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.woken.wait(), delay)
            self.woken.clear()


async def _answered(
    db: AsyncSession, device_pk: int, answer: Answer
) -> tuple[Device | None, list, Stored | None]:
    """Store a read (under the row's lock) and return the device, the events to publish after the
    commit and what was stored; (None, [], None) when the device was removed meanwhile."""
    stored = await store_state(
        db, device_pk, answer.state, answer.read_at, answer.number, new_boot=answer.new_boot
    )
    if stored is None:
        return None, [], None
    device = await db.get(Device, device_pk)  # the row store_state locked and refreshed
    events: list = []
    device.token_refused = False
    if not device.online:
        device.online = True
        log.info("Device %s is back online", device.device_id)
        events.append(WentOnline(device.id))
    if stored.restarted:
        log.info("Device %s restarted", device.device_id)
        events.append(Rebooted(device.id))
    if answer.info is not None and (stored.restarted or not device.sw_version):
        apply_info(device, answer.info)
    if stored.changed_rev:
        events.append(StateChanged(device.id, answer.state["rev"]))
    return device, events, stored


async def _read_state(client: DeviceClient) -> tuple[dict[str, Any], datetime, int]:
    state = await client.state()
    read_at, number = datetime.now(UTC), received()
    if not isinstance(state.get("rev"), int):
        raise DeviceError(200, "device_bad_answer", "No rev in /state")
    return state, read_at, number


def _another_run(device: Device, state: dict[str, Any]) -> bool:
    """Whether the state comes from another run of the board than the stored one: another `boot_id`,
    or the same with a `rev` that went back (a board without randomness may repeat it)."""
    if device.state is None:
        return False
    boot = boot_id(state)
    if boot != device.boot_id:
        return True
    return boot is not None and device.rev is not None and state["rev"] < device.rev


async def _ask(device: Device) -> Answer:
    """`/state`, and `/info` after a restart or when it was never read; raises when the answer is
    not this board's."""
    client = client_for(device)
    state, read_at, number = await _read_state(client)
    new_boot = _another_run(device, state)
    if new_boot and boot_id(state) == device.boot_id:  # hardly ever: make sure before believing it
        state, read_at, number = await _read_state(client)
        new_boot = _another_run(device, state)
    info: dict[str, Any] | None = None
    if new_boot or not device.sw_version:
        try:
            info = check_info(await client.info())
        except DeviceError, AppError:
            if not new_boot:
                return Answer(state, read_at, number, new_boot, None)  # the next read tries again
            # Whose state is this? Not saved until /info confirms it (the next poll retries).
            log.info("Could not re-read /info of device %s after its restart", device.device_id)
            raise DeviceError(None, "device_unreachable", "No /info after a restart") from None
        if info["id"] != device.device_id:
            # Another board answers at this address now (DHCP): never take its identity or state.
            log.warning("Another device answers at the address of %s", device.device_id)
            raise DeviceError(200, "device_mismatch", "Another device answers at this address")
    return Answer(state, read_at, number, new_boot, info)


REFRESH_REUSE_S = 1.0  # a refresh this soon after a stored read returns that read
_refreshing: dict[int, asyncio.Future[None]] = {}  # device pk → the refresh read in flight


async def refresh(device_pk: int, before_read: Callable[[], None]) -> None:
    """Read a board's `/state` now (the "Refresh" button) and apply it exactly as a poll would.

    Concurrent refreshes of one device share a single read; a device read under REFRESH_REUSE_S ago
    is not asked again. `before_read` runs only when this call starts a read (the rate limit). The
    board never gets two requests at once: the device client's host lock serialises this read with
    the poller's. A failed read raises and changes nothing: the poller decides when a board is
    offline.
    """
    running = _refreshing.get(device_pk)
    if running is None:
        async with get_sessionmaker()() as db:
            snapshot = await db.get(Device, device_pk)  # detached on close, fields loaded
        if snapshot is None:
            raise DEVICE_NOT_FOUND
        running = _refreshing.get(device_pk)  # another refresh may have started meanwhile
        if running is None:
            # When the stored state was read, not when the board was last heard of: that includes a
            # state of a restart nobody confirmed yet, and the stored one is then the old one.
            read = snapshot.state_at
            if (
                snapshot.online
                and read
                and datetime.now(UTC) - read < timedelta(seconds=REFRESH_REUSE_S)
            ):
                return
            before_read()
            running = asyncio.ensure_future(_read_now(snapshot))
            _refreshing[device_pk] = running
            running.add_done_callback(lambda done: _finished(device_pk, done))
    # Shielded: a caller that goes away does not cancel the read the others are waiting for.
    await asyncio.shield(running)


def _finished(device_pk: int, done: asyncio.Future[None]) -> None:
    _refreshing.pop(device_pk, None)
    if not done.cancelled():
        done.exception()  # retrieved: every caller may have gone away before a failure


async def _read_now(snapshot: Device) -> None:
    for _ in range(REFRESH_READS):
        answer = await _ask(snapshot)
        async with get_sessionmaker()() as db:
            device, events, stored = await _answered(db, snapshot.id, answer)
            if device is None:
                raise DEVICE_NOT_FOUND
            await db.commit()
        for event in events:
            bus.publish(event)
        if not stored.suspect:
            return
        snapshot = device  # the row changed while the board answered: read again against it


class Supervisor:
    def __init__(self) -> None:
        self.tasks: dict[int, asyncio.Task] = {}
        self.pollers: dict[int, DevicePoller] = {}
        self._wake = asyncio.Event()

    def notify(self) -> None:
        """The registry changed: start or stop device tasks now instead of at the next resync."""
        self._wake.set()

    async def sync(self) -> None:
        async with get_sessionmaker()() as db:
            registered = set(await db.scalars(select(Device.id)))
        for pk in [pk for pk in self.tasks if pk not in registered or self.tasks[pk].done()]:
            self.tasks.pop(pk).cancel()
            self.pollers.pop(pk, None)
            link.forget(pk)
        for pk in registered - set(self.tasks):
            self.pollers[pk] = DevicePoller(pk)
            self.tasks[pk] = asyncio.create_task(self.pollers[pk].run(), name=f"poll-{pk}")

    async def run(self) -> None:
        while True:
            try:
                await self.sync()
            except Exception:
                log.exception("Device supervisor could not read the registry")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), RESYNC_S)
            self._wake.clear()

    async def stop(self) -> None:
        tasks = list(self.tasks.values())
        self.tasks.clear()
        self.pollers.clear()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task


_supervisor: Supervisor | None = None


def notify() -> None:
    """Called after a device is added or removed; a no-op when polling is not running."""
    if _supervisor is not None:
        _supervisor.notify()


def wake(device_pk: int) -> None:
    """Read this device now: a push or a command saw it restart, its log is from a run not stored
    yet, or its firmware update ended. A no-op without polling."""
    if _supervisor is not None and (task := _supervisor.pollers.get(device_pk)) is not None:
        task.woken.set()


def wake_all() -> None:
    """Read every device now: the address for the boards changed. A no-op without polling."""
    if _supervisor is not None:
        for task in _supervisor.pollers.values():
            task.woken.set()


def start() -> asyncio.Task:
    global _supervisor
    _supervisor = Supervisor()
    return asyncio.create_task(_supervisor.run(), name="device-supervisor")


async def stop(task: asyncio.Task) -> None:
    global _supervisor
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task
    supervisor, _supervisor = _supervisor, None  # set by start(), which the lifespan ran first
    await supervisor.stop()
