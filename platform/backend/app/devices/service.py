"""Device registry rules shared by the endpoints."""

import logging
import re
import secrets
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.devices.client import DeviceClient, DeviceError, Health, host_lock
from app.devices.crypto import decrypt_token, encrypt_token
from app.devices.drivers import device_type, driver_for
from app.devices.models import Device
from app.devices.updating import ensure_idle

log = logging.getLogger(__name__)

DEVICE_NOT_FOUND = AppError.define(404, "device_not_found", "Device not found")
DEVICE_EXISTS = AppError.define(409, "device_exists", "This device is already registered")
UNREACHABLE = AppError.define(502, "device_unreachable", "The device did not answer")
NOT_A_DEVICE = AppError.define(422, "not_a_device", "No nexusHome device API at this address")
OTHER_DEVICE = AppError.define(409, "device_mismatch", "Another device answers at this address")
TOKEN_INVALID = AppError.define(400, "device_token_invalid", "The device refused this token")
TOKEN_REQUIRED = AppError.define(400, "device_token_required", "This device has a token: enter it")

# `<type>-<id>`: lower-case letters and digits, as the boards build it (`garage-3562d4`).
DEVICE_ID = re.compile(r"^[a-z][a-z0-9]{0,30}-[0-9a-z]{1,32}$")


def device_error(exc: DeviceError) -> AppError | type[AppError]:
    """A board failure as the platform reports it (no board error code leaks unmapped)."""
    if exc.status is None:
        return UNREACHABLE
    if exc.code == "device_mismatch":
        return OTHER_DEVICE
    if exc.status == 401:  # another token, or none (`no_token`: its settings were erased)
        return AppError(409, "device_token_invalid", "The device refused the stored token")
    return AppError(502, "device_error", f"The device answered {exc.status} {exc.code}")


def check_info(info: dict[str, Any]) -> dict[str, Any]:
    """The `/info` answer of a nexusHome board, or `not_a_device`."""
    device_id = info.get("id")
    entities = info.get("entities")
    if (
        info.get("api") != "v1"
        or not isinstance(device_id, str)
        or not DEVICE_ID.match(device_id)
        or not isinstance(entities, list)
        or not all(isinstance(e, dict) and isinstance(e.get("id"), str) for e in entities)
    ):
        raise NOT_A_DEVICE
    return info


def _text(info: dict[str, Any], key: str, limit: int) -> str:
    value = info.get(key)
    return value[:limit] if isinstance(value, str) else ""


def apply_info(device: Device, info: dict[str, Any]) -> None:
    """Copy what `/info` says about the board onto its row."""
    device.name = _text(info, "name", 64) or device.device_id
    device.model = _text(info, "model", 128)
    device.sw_version = _text(info, "sw_version", 48)  # as long as a catalogue version
    device.modem_fw = _text(info, "modem_fw", 32)
    device.mode = _text(info, "mode", 16)
    device.reset_reason = _text(info, "reset_reason", 32)
    device.mac = _text(info, "mac", 17)
    device.entities = info["entities"]
    device.push_capable = info.get("push") is True  # firmware 2.1.0+ pushes its state


def device_token(device: Device) -> str | None:
    return decrypt_token(device.token_encrypted) if device.token_encrypted else None


def client_for(device: Device) -> DeviceClient:
    """The client for platform requests to a registered board; 409 while its firmware updates."""
    ensure_idle(device.id)
    return DeviceClient(device.host, device_token(device), device_id=device.device_id)


async def list_devices(
    db: AsyncSession, *, q: str | None, page: int, size: int
) -> tuple[list[Device], int]:
    query = select(Device)
    if q and q.strip():
        term = q.strip()
        query = query.where(
            or_(
                Device.name.icontains(term, autoescape=True),
                Device.device_id.icontains(term, autoescape=True),
            )
        )
    total = await db.scalar(select(func.count()).select_from(query.subquery()))
    rows = await db.scalars(
        query.order_by(Device.name, Device.id).offset((page - 1) * size).limit(size)
    )
    return list(rows), total or 0


async def get_device(db: AsyncSession, pk: int) -> Device:
    device = await db.get(Device, pk)
    if device is None:
        raise DEVICE_NOT_FOUND
    return device


async def identify(host: str, *, wait_s: float | None = None) -> Health:
    """The nexusHome board at `host`, asked without a token, or `not_a_device`."""
    try:
        health = await DeviceClient(host, timeout=wait_s).health()
    except DeviceError as exc:
        raise (UNREACHABLE if exc.status is None else NOT_A_DEVICE) from None
    if health.info is not None:
        check_info(health.info)
    elif not DEVICE_ID.match(health.id) or driver_for(device_type(health.id)) is None:
        raise NOT_A_DEVICE  # only an id to go by: it must be of a known type
    return health


async def check_token(host: str, token: str, device_id: str) -> None:
    """An authenticated read: the board accepts `token`, or `device_token_invalid`."""
    try:
        await DeviceClient(host, token, device_id=device_id).settings()
    except DeviceError as exc:
        if exc.status == 401:
            raise TOKEN_INVALID from None
        raise device_error(exc) from None


async def _give_token(host: str, device_id: str) -> str:
    """Set a new random token on a board that has none (user decision 2026-11-27)."""
    token = secrets.token_urlsafe(24)  # 32 characters, within the boards' 8 to 64
    try:
        await DeviceClient(host).post("settings", {"token": token})
    except DeviceError as exc:
        if exc.status == 401:  # it has one already (3.0.0 says so only here)
            raise TOKEN_REQUIRED from None
        if not exc.unclear or not await _may_have_taken(host, token, device_id):
            raise device_error(exc) from None
    log.info("Set a new token on device %s", device_id)
    return token


async def _may_have_taken(host: str, token: str, device_id: str) -> bool:
    """After an answer to a new token that says nothing. False only when the board shows it is not
    on it: in doubt it is stored, as a board on a token nobody knows can only be reset by hand."""
    try:
        settings = await DeviceClient(host, token, device_id=device_id).settings()
    except DeviceError as exc:
        return exc.status != 401
    return settings.get("token_set") is not False


async def add_device(db: AsyncSession, host: str, token: str | None) -> Device:
    health = await identify(host)
    # One registration per board at a time (one app instance): a second admin adding the same new
    # board waits, then finds it registered, instead of giving it a second token.
    async with host_lock(f"register:{health.id}"):
        return await _register(db, host, health, token)


async def _register(db: AsyncSession, host: str, health: Health, token: str | None) -> Device:
    if await db.scalar(select(Device.id).where(Device.device_id == health.id)):
        raise DEVICE_EXISTS
    given = token is None
    if token is not None:
        await check_token(host, token, health.id)
    elif health.info is not None and health.info.get("auth") is not False:
        raise TOKEN_REQUIRED
    else:
        token = await _give_token(host, health.id)
    try:
        info = check_info(await DeviceClient(host, token, device_id=health.id).info())
        if info["id"] != health.id:
            raise OTHER_DEVICE
    except (DeviceError, AppError) as exc:
        if not given:
            raise device_error(exc) if isinstance(exc, DeviceError) else exc from None
        # The board has its new token: stored whatever fails now. The poller reads /info later.
        log.info("Device %s registered before reading its /info", health.id)
        info = health.info
    device = Device(
        device_id=health.id,
        type=device_type(health.id),
        name=health.id,
        entities=[],
        host=host,
        token_encrypted=encrypt_token(token),
        online=True,
        last_seen_at=datetime.now(UTC),
    )
    if info is not None:
        apply_info(device, info)
    db.add(device)
    try:
        await db.commit()
    except IntegrityError:  # registered meanwhile by another request
        await db.rollback()
        raise DEVICE_EXISTS from None
    log.info("Registered device %s", device.device_id)
    return device


async def delete_device(db: AsyncSession, pk: int) -> None:
    device = await get_device(db, pk)
    ensure_idle(device.id)  # its update task would finish on a removed device
    await db.delete(device)
    await db.commit()
    log.info("Removed device %s", device.device_id)


async def accepts(device: Device, token: str) -> bool:
    """Whether the board answers an authenticated read with this token."""
    try:
        await DeviceClient(device.host, token, device_id=device.device_id).settings()
    except DeviceError:
        return False
    return True


async def settle_token(db: AsyncSession, device: Device) -> bool:
    """After a rotation the board did not confirm, two tokens are stored: find the one the board
    accepts and keep only that one. True when settled (or nothing was pending); False when the board
    accepts neither right now (both stay stored)."""
    ensure_idle(device.id)
    if device.token_previous_encrypted is None:
        return True
    current = device_token(device)
    if current is not None and await accepts(device, current):
        device.token_previous_encrypted = None
    elif await accepts(device, decrypt_token(device.token_previous_encrypted)):
        device.token_encrypted, device.token_previous_encrypted = (
            device.token_previous_encrypted,
            None,
        )
    else:
        return False
    await db.commit()
    log.info("Settled the token of device %s", device.device_id)
    return True
