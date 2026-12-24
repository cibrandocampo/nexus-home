"""Firmware updates of a device, shaped like Home Assistant's `update` entity.

`GET /api/devices/{pk}/firmware` answers `installed_version`, `latest_version` (the newest stable
release for its type: test versions never count), `release_summary`, `release_url`, `in_progress`
and the last update. `POST` installs a version from the catalogue: the board is given a ticketed URL
of this app (firmware/download.py), downloads and verifies it, answers, flashes and restarts; the
update follows it as `tools/update.sh` does and ends `ok`, `failed:<code>`, `wrong_version`,
`timeout` or `interrupted`. UpdateStarted / UpdateFinished go on the bus (HA's `in_progress`).

One background task per update (like the poller's device tasks); while it runs the device is
claimed (devices/updating.py): no polls, no other requests to it.
"""

import asyncio
import contextlib
import logging
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireAdmin, RequireUser
from app.core import ratelimit
from app.core.db import get_session, get_sessionmaker
from app.core.errors import AppError
from app.core.types import IdPath
from app.devices import link, network, poller, updating
from app.devices.bus import UpdateFinished, UpdateStarted, bus
from app.devices.client import DeviceClient, DeviceError
from app.devices.events import user_name
from app.devices.models import Device
from app.devices.network import NetworkConfig
from app.devices.schemas import Ref
from app.devices.service import apply_info, check_info, device_token, get_device, settle_token
from app.devices.state import boot_id
from app.firmware import download, versions
from app.firmware.models import FirmwareFile, FirmwareUpdate, Source
from app.firmware.schemas import DeviceFirmwareOut, UpdateIn, UpdateOut
from app.firmware.service import NOT_FOUND
from app.users.models import User

log = logging.getLogger(__name__)

POST_TIMEOUT_S = 150  # the board answers after downloading and verifying (DOWNLOAD_MAX_MS 120 s)
BACK_WITHIN_S = 180  # flashing and restarting, after the answer
POLL_EVERY_S = 2
LOST_GRACE_S = 90  # no answer to the request: a board answering unrestarted by then did not flash
IMMEDIATE_S = 3  # the board refuses at once (door_busy): answered as a 409, not as a 202
SUMMARY_MAX = 255  # Home Assistant's release_summary limit

BASE_URL_MISSING = AppError.define(
    409,
    "device_base_url_missing",
    "Set the address for the boards in Settings: updates come from it",
)
OFFLINE = AppError.define(409, "device_offline", "The device is offline")
DOOR_BUSY = AppError.define(409, "door_busy", "The door is moving: update when it stops")

router = APIRouter(prefix="/devices", tags=["firmware"])
Db = Annotated[AsyncSession, Depends(get_session)]

_tasks: dict[int, asyncio.Task] = {}  # update id → its task


# ---- reading ----


def summary(notes: str) -> str | None:
    """The first lines of the release notes, within Home Assistant's 255 characters."""
    out = ""
    for line in (line.strip() for line in notes.splitlines()):
        if not line:
            continue
        candidate = f"{out}\n{line}" if out else line
        if len(candidate) > SUMMARY_MAX:
            return out or line[: SUMMARY_MAX - 1] + "…"
        out = candidate
    return out or None


def update_out(row: FirmwareUpdate, user: User | None) -> UpdateOut:
    return UpdateOut(
        id=row.id,
        from_version=row.from_version,
        to_version=row.to_version,
        source=row.source,
        started_at=row.started_at,
        finished_at=row.finished_at,
        result=row.result,
        by=Ref(id=user.id, name=user_name(user)) if user else None,
    )


async def latest_release(db: AsyncSession, device_type: str) -> FirmwareFile | None:
    stable = await db.scalars(
        select(FirmwareFile).where(
            FirmwareFile.device_type == device_type,
            FirmwareFile.source == Source.release,
            FirmwareFile.test.is_(False),
        )
    )
    return max(stable, key=lambda f: versions.version_key(f.version), default=None)


async def device_firmware(db: AsyncSession, device_pk: int) -> DeviceFirmwareOut:
    device = await get_device(db, device_pk)
    latest = await latest_release(db, device.type)
    last = (
        await db.execute(
            select(FirmwareUpdate, User)
            .outerjoin(User, User.id == FirmwareUpdate.user_id)
            .where(FirmwareUpdate.device_pk == device.id)
            .order_by(FirmwareUpdate.id.desc())
            .limit(1)
        )
    ).first()
    installed = device.sw_version or None
    return DeviceFirmwareOut(
        installed_version=installed,
        latest_version=latest.version if latest else None,
        release_summary=summary(latest.notes) if latest else None,
        release_url=latest.release_url if latest else None,
        in_progress=updating.is_updating(device.id),
        update_available=bool(
            latest
            and installed
            and versions.version_key(latest.version) > versions.version_key(installed)
        ),
        last_update=update_out(*last) if last else None,
    )


# ---- starting ----


async def _pick(
    db: AsyncSession, device_type: str, version: str, source: Source | None
) -> FirmwareFile:
    """The catalogue file; a release before an upload of the same version."""
    query = select(FirmwareFile).where(
        FirmwareFile.device_type == device_type, FirmwareFile.version == version
    )
    if source is not None:
        query = query.where(FirmwareFile.source == source)
    files = list(await db.scalars(query))
    if not files:
        raise NOT_FOUND
    return min(files, key=lambda f: f.source is not Source.release)


async def _check_address(
    db: AsyncSession, device: Device, config: NetworkConfig, accepted: bool
) -> None:
    """A board told to download from an address it cannot reach may hang until its power is cut: 409
    unless the address is proved: by this board when it should push here, by any other when it
    cannot prove anything (no push, or another platform's). `accepted`: an admin takes the risk."""
    if config.push_blocked:  # an imported name: nothing pushes, so nothing can prove it
        return
    if link.expected(device, config):
        if not link.confirmed(device, config) or link.fails(device):
            raise _unconfirmed(can_accept=False)
    elif config.revision and not accepted:
        proved = select(Device.id).where(Device.hub_confirmed == config.revision).limit(1)
        if await db.scalar(proved) is None:
            raise _unconfirmed(can_accept=True)


def _unconfirmed(*, can_accept: bool) -> AppError:
    return AppError(
        409,
        "device_base_url_unconfirmed",
        "Not known yet whether the device reaches this platform at its address",
        extra={"can_accept": can_accept},
    )


async def start(
    db: AsyncSession,
    device_pk: int,
    version: str,
    source: Source | None,
    user: User,
    *,
    unconfirmed_address: bool = False,
) -> UpdateOut:
    config = await network.load(db)
    base = config.base_url
    device = await get_device(db, device_pk)
    if not base:
        raise BASE_URL_MISSING
    file = await _pick(db, device.type, version, source)
    updating.ensure_idle(device.id)
    if not device.online:
        raise OFFLINE
    await _check_address(db, device, config, unconfirmed_address)
    await settle_token(db, device)  # after an unconfirmed rotation: the token the board has
    updating.claim(device.id)  # 409 if another request claimed it meanwhile
    try:
        row = FirmwareUpdate(
            device_pk=device.id,
            user_id=user.id,
            from_version=device.sw_version,
            to_version=file.version,
            source=file.source,
            started_at=datetime.now(UTC),
        )
        db.add(row)
        await db.commit()
    except BaseException:
        updating.release(device.id)
        raise
    name = f"{device.type}-{file.version}.ota"
    ticket = download.issue(file.id, name)
    url = f"{base}/api/firmware/download/{ticket}/{name}"
    answered: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
    task = _tasks[row.id] = asyncio.create_task(
        _run(row.id, device.id, url, ticket, file.version, answered), name=f"update-{row.id}"
    )
    bus.publish(UpdateStarted(device.id, row.id, file.version))
    log.info(
        "Firmware update %s of device %s: %s → %s by user %s",
        row.id,
        device.device_id,
        row.from_version,
        file.version,
        user.id,
    )
    with contextlib.suppress(TimeoutError):
        refused = await asyncio.wait_for(asyncio.shield(answered), IMMEDIATE_S)
        if refused is not None:  # the board said no at once: answer with the recorded result
            await asyncio.shield(task)  # it records the refusal and releases the device
            if refused == "door_busy":
                raise DOOR_BUSY
    await db.refresh(row)
    return update_out(row, user)


# ---- the update itself ----


async def _run(
    update_id: int,
    device_pk: int,
    url: str,
    ticket: str,
    target: str,
    answered: asyncio.Future[str | None],
) -> None:
    result, info = "interrupted", None
    try:
        result, info = await _update(device_pk, url, target, answered)
    except asyncio.CancelledError:
        raise
    except Exception:
        log.exception("Firmware update %s failed unexpectedly", update_id)
        result = "failed:internal_error"
    finally:
        if not answered.done():
            answered.set_result(None)
        download.revoke(ticket)
        try:
            await _finish(update_id, device_pk, result, info)
        finally:
            updating.release(device_pk)
            # The board pushed its new state while claimed, and will not again: read it now, not at
            # the next heartbeat.
            poller.wake(device_pk)
            _tasks.pop(update_id, None)
            bus.publish(UpdateFinished(device_pk, update_id, result))


async def _update(
    device_pk: int, url: str, target: str, answered: asyncio.Future[str | None]
) -> tuple[str, dict[str, Any] | None]:
    async with get_sessionmaker()() as db:
        device = await db.get(Device, device_pk)  # detached on close, fields loaded
    if device is None:  # removed meanwhile: the row went with it
        return "failed:device_not_found", None
    token = device_token(device)
    board = DeviceClient(device.host, token, device_id=device.device_id)
    try:
        before = boot_id(await board.state())
    except DeviceError as exc:  # nothing was sent
        answered.set_result(exc.code)
        return f"failed:{_failure(exc)}", None
    loop = asyncio.get_running_loop()
    sent = loop.time()
    lost = False
    try:
        await DeviceClient(
            device.host, token, device_id=device.device_id, timeout=POST_TIMEOUT_S
        ).post("firmware", {"url": url})
    except DeviceError as exc:
        if exc.status is not None:  # the board refused or failed: it did not flash
            answered.set_result(exc.code)
            return f"failed:{_failure(exc)}", None
        lost = True  # it may still have downloaded it and be flashing: watch it
    answered.set_result(None)
    deadline = loop.time() + BACK_WITHIN_S
    while loop.time() < deadline:
        await asyncio.sleep(POLL_EVERY_S)
        try:
            # Back when it runs again: another boot_id, also from or to a firmware without one.
            if boot_id(await board.state()) != before:
                info = check_info(await board.info())
                if info["id"] != device.device_id:
                    return "failed:device_mismatch", None
                return ("ok" if info["sw_version"] == target else "wrong_version"), info
        except (DeviceError, AppError) as exc:
            if exc.code == "device_mismatch":
                return "failed:device_mismatch", None
            continue  # flashing (silent) or restarting
        if lost and loop.time() - sent > LOST_GRACE_S:
            return "failed:no_answer", None  # answers, never restarted: the update did not start
    return "timeout", None


def _failure(exc: DeviceError) -> str:
    if exc.status is None:
        return "no_answer"
    return "device_token_invalid" if exc.code == "unauthorized" else exc.code


async def _finish(update_id: int, device_pk: int, result: str, info: dict[str, Any] | None) -> None:
    async with get_sessionmaker()() as db:
        row = await db.get(FirmwareUpdate, update_id)
        if row is not None:
            row.result, row.finished_at = result, datetime.now(UTC)
        device = await db.get(Device, device_pk)
        if info is not None and device is not None:
            apply_info(device, info)  # installed_version at once; the poller sees the restart
        await db.commit()
    log.info("Firmware update %s: %s", update_id, result)


# ---- lifespan ----


async def recover() -> None:
    """At start-up: updates left running by a stopped app are over."""
    async with get_sessionmaker()() as db:
        await db.execute(
            update(FirmwareUpdate)
            .where(FirmwareUpdate.result.is_(None))
            .values(result="interrupted", finished_at=datetime.now(UTC))
        )
        await db.commit()


async def stop() -> None:
    tasks = list(_tasks.values())
    for task in tasks:
        task.cancel()
    for task in tasks:
        with contextlib.suppress(asyncio.CancelledError):
            await task


# ---- API ----


@router.get("/{device_pk}/firmware")
async def get_firmware(device_pk: IdPath, user: RequireUser, db: Db) -> DeviceFirmwareOut:
    return await device_firmware(db, device_pk)


@router.post("/{device_pk}/firmware", status_code=202)
async def install(device_pk: IdPath, body: UpdateIn, admin: RequireAdmin, db: Db) -> UpdateOut:
    ratelimit.FIRMWARE_UPDATE_USER.hit(str(admin.id))
    return await start(
        db,
        device_pk,
        body.version,
        body.source,
        admin,
        unconfirmed_address=body.unconfirmed_address,
    )
