"""/api/devices: the registry (list and read for users; add and remove for admins)."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Path, Query, Response
from fastapi.exceptions import RequestValidationError
from pydantic import AwareDatetime, StringConstraints, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import RequireAdmin, RequireUser
from app.core import ratelimit
from app.core.db import get_session
from app.core.types import MAX_DB_INT, NO_NUL, IdPath
from app.devices import commands, events, link, network, poller, provision, scan, service
from app.devices import settings as device_settings
from app.devices.client import DeviceError
from app.devices.models import Device
from app.devices.network import NetworkConfig
from app.devices.schemas import (
    CommandIn,
    CommandOut,
    DeviceCreate,
    DeviceOut,
    DevicePage,
    DeviceUpdate,
    EventPage,
    ScanOut,
    ScanRanges,
    ScanRequest,
    TokenOut,
)

router = APIRouter(prefix="/devices", tags=["devices"])

Db = Annotated[AsyncSession, Depends(get_session)]


def _out(device: Device, config: NetworkConfig) -> DeviceOut:
    answer = DeviceOut.model_validate(device)
    answer.push_confirmed = link.confirmed(device, config)
    return answer


@router.get("")
async def list_devices(
    user: RequireUser,
    db: Db,
    q: Annotated[str | None, Query(max_length=100, pattern=NO_NUL)] = None,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DevicePage:
    config = await network.load(db)
    devices, total = await service.list_devices(db, q=q, page=page, size=size)
    return DevicePage(items=[_out(d, config) for d in devices], total=total, page=page, size=size)


@router.post("", status_code=201)
async def add_device(body: DeviceCreate, admin: RequireAdmin, db: Db) -> DeviceOut:
    # It checks a secret against a board: limited like the other secret checks.
    ratelimit.DEVICE_ADD_USER.hit(str(admin.id))
    device = await service.add_device(db, body.host, body.token)
    poller.notify()  # start polling it now
    return _out(device, await network.load(db))


# Before /{device_pk}: these paths would otherwise match it and fail as a non-integer id.
@router.get("/scan-ranges")
async def scan_ranges(admin: RequireAdmin, db: Db) -> ScanRanges:
    return ScanRanges(ranges=list((await network.load(db)).scan_ranges))


@router.post("/scan")
async def scan_network(admin: RequireAdmin, db: Db, body: ScanRequest | None = None) -> ScanOut:
    ratelimit.SCAN_USER.hit(str(admin.id))
    ranges = body.ranges if body and body.ranges else (await network.load(db)).scan_ranges
    if not ranges:
        raise scan.RANGES_MISSING
    items, scanned, duration = await scan.scan(db, list(ranges))
    return ScanOut(items=items, scanned=scanned, duration_s=duration)


@router.get("/{device_pk}")
async def get_device(device_pk: IdPath, user: RequireUser, db: Db) -> DeviceOut:
    return _out(await service.get_device(db, device_pk), await network.load(db))


@router.delete("/{device_pk}", status_code=204)
async def delete_device(device_pk: IdPath, admin: RequireAdmin, db: Db) -> None:
    await service.delete_device(db, device_pk)
    poller.notify()


EventNames = Annotated[
    list[Annotated[str, StringConstraints(max_length=32, pattern=r"^[a-z_]+$")]] | None,
    Query(alias="event", max_length=32),
]
Since = Annotated[AwareDatetime | None, Query(alias="from")]
Until = Annotated[AwareDatetime | None, Query(alias="to")]
Page = Annotated[int, Query(ge=1, le=100_000)]
Size = Annotated[int, Query(ge=1, le=100)]


@router.get("/{device_pk}/events")
async def device_events(
    device_pk: IdPath,
    user: RequireUser,
    db: Db,
    event: EventNames = None,
    since: Since = None,
    until: Until = None,
    page: Page = 1,
    size: Size = 50,
) -> EventPage:
    await service.get_device(db, device_pk)  # 404 for an unknown device
    items, total = await events.list_events(
        db, device_pk=device_pk, events=event, since=since, until=until, page=page, size=size
    )
    return EventPage(items=items, total=total, page=page, size=size)


events_router = APIRouter(prefix="/events", tags=["devices"])


@events_router.get("")
async def all_events(
    user: RequireUser,
    db: Db,
    device: Annotated[int | None, Query(ge=1, le=MAX_DB_INT)] = None,
    event: EventNames = None,
    since: Since = None,
    until: Until = None,
    page: Page = 1,
    size: Size = 50,
) -> EventPage:
    items, total = await events.list_events(
        db, device_pk=device, events=event, since=since, until=until, page=page, size=size
    )
    return EventPage(items=items, total=total, page=page, size=size)


Name = Annotated[str, Path(pattern=r"^[a-z0-9_]{1,32}$")]


@router.post("/{device_pk}/entities/{entity}/{command}")
async def send_command(
    device_pk: IdPath,
    entity: Name,
    command: Name,
    user: RequireUser,
    db: Db,
    body: CommandIn | None = None,
) -> CommandOut:
    ratelimit.COMMAND_USER.hit(str(user.id))
    params = body.model_dump(exclude_none=True) if body else {}
    return CommandOut(**await commands.send(db, device_pk, entity, command, params, user))


@router.post("/{device_pk}/refresh")
async def refresh_device(device_pk: IdPath, user: RequireUser, db: Db) -> DeviceOut:
    """Read the board's state now, as a poll would, and answer the device. It reaches a board, so
    it counts against the same limit as a command (only when it actually asks the board)."""
    try:
        await poller.refresh(device_pk, lambda: ratelimit.COMMAND_USER.hit(str(user.id)))
    except DeviceError as exc:
        raise commands.board_error(exc) from None
    return _out(await service.get_device(db, device_pk), await network.load(db))


@router.get("/{device_pk}/settings")
async def read_settings(device_pk: IdPath, admin: RequireAdmin, db: Db) -> dict[str, Any]:
    return await device_settings.read_settings(db, device_pk)


@router.patch("/{device_pk}/settings")
async def change_settings(
    device_pk: IdPath, admin: RequireAdmin, db: Db, body: Annotated[dict[str, Any], Body()]
) -> dict[str, Any]:
    device = await service.get_device(db, device_pk)
    driver = device_settings.driver_of(device)
    try:
        values = device_settings.settings_model(driver).model_validate(body)
    except ValidationError as exc:
        raise RequestValidationError(
            [{**e, "loc": ("body", *e["loc"])} for e in exc.errors(include_url=False)]
        ) from None
    return await device_settings.change_settings(db, device_pk, values, admin)


@router.post("/{device_pk}/restart", status_code=204)
async def restart(device_pk: IdPath, admin: RequireAdmin, db: Db) -> None:
    await device_settings.restart(db, device_pk, admin)


@router.post("/{device_pk}/rotate-token", status_code=204)
async def rotate_token(device_pk: IdPath, admin: RequireAdmin, db: Db) -> None:
    ratelimit.DEVICE_TOKEN_USER.hit(str(admin.id))
    await device_settings.rotate_token(db, device_pk, admin)


@router.get("/{device_pk}/token")
async def reveal_token(
    device_pk: IdPath, admin: RequireAdmin, db: Db, response: Response
) -> TokenOut:
    ratelimit.DEVICE_TOKEN_USER.hit(str(admin.id))
    response.headers["Cache-Control"] = "no-store"  # a secret: never kept by a browser or proxy
    return TokenOut(**await device_settings.reveal_token(db, device_pk, admin))


@router.patch("/{device_pk}")
async def update_device(
    device_pk: IdPath, body: DeviceUpdate, admin: RequireAdmin, db: Db
) -> DeviceOut:
    if body.token is not None:
        ratelimit.DEVICE_TOKEN_USER.hit(str(admin.id))
    if body.host is not None:
        ratelimit.DEVICE_ADD_USER.hit(str(admin.id))  # it probes an address, like an add
    device = await device_settings.update_device(db, device_pk, body.host, body.token, admin)
    return _out(device, await network.load(db))


@router.post("/{device_pk}/push/take-over")
async def take_over_push(device_pk: IdPath, admin: RequireAdmin, db: Db) -> DeviceOut:
    """Point the board's pushes at this platform even if another platform receives them."""
    ratelimit.DEVICE_TOKEN_USER.hit(str(admin.id))
    try:
        device = await provision.take_over(db, device_pk, admin.id)
    except DeviceError as exc:
        raise service.device_error(exc) from None
    return _out(device, await network.load(db))
