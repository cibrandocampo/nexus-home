import asyncio
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core import ratelimit
from app.core.config import Settings, get_settings
from app.core.db import get_sessionmaker
from app.core.security import create_access_token
from app.devices import poller, updating
from app.devices.bus import Rebooted, UpdateFinished, UpdateStarted, bus
from app.devices.crypto import encrypt_token
from app.devices.history import collect
from app.devices.models import Device
from app.devices.poller import DevicePoller
from app.firmware import download, updates, versions
from app.firmware.models import FirmwareFile, FirmwareUpdate, Source
from app.users.models import Role
from tests.fakeboard import BOOT, BOOT_2, ENTITIES, garage_state
from tests.helpers import auth

OTA = (Path(__file__).parent / "fixtures" / "firmware" / "synthetic.ota").read_bytes()
HOST = "10.1.3.50"
BASE = "http://10.1.1.20:8000"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    """Real waits, scaled down: polls every 10 ms, back within 1 s, lost answers settle in 0.2 s."""
    monkeypatch.setenv("DEVICE_BASE_URL", BASE)
    get_settings.cache_clear()
    monkeypatch.setattr(updates, "POLL_EVERY_S", 0.01)
    monkeypatch.setattr(updates, "BACK_WITHIN_S", 1.0)
    monkeypatch.setattr(updates, "LOST_GRACE_S", 0.2)
    monkeypatch.setattr(updates, "IMMEDIATE_S", 0.5)


@pytest.fixture
async def device(db, lan):
    lan.add(HOST)
    row = Device(
        device_id="garage-abc123",
        type="garage",
        name="Garage",
        host=HOST,
        token_encrypted=encrypt_token("board-token-1"),
        sw_version="2.0.6",
        entities=ENTITIES,
        state=garage_state(rev=1),
        rev=1,
        boot_id=BOOT,
        online=True,
        uptime_s=100,
    )
    db.add(row)
    await db.commit()
    return row


@pytest.fixture
def board(device, lan):
    return lan.boards[HOST]


def content(version, source=Source.release):
    return OTA + f"{source.value} {version}".encode()


@pytest.fixture
async def catalogue(db):
    # Every file has its own content: a board that got another one would show.
    files = {}
    for version, source, test, notes in [
        ("2.0.7", Source.release, False, "Fixes the light.\n\nMore detail here."),
        ("2.0.5", Source.release, False, ""),
        ("2.1.0-rc1", Source.release, True, "Candidate"),  # newer, but a test version
        ("2.2.0-bench", Source.upload, True, ""),
        ("2.0.7", Source.upload, True, ""),  # the same version uploaded too
    ]:
        data = content(version, source)
        row = FirmwareFile(
            device_type="garage",
            version=version,
            source=source,
            test=test,
            sha256=versions.sha256(data),
            size=len(data),
            data=data,
            release_url=f"https://github.com/o/r/releases/tag/garage-v{version}",
            notes=notes,
        )
        db.add(row)
        files[(version, source)] = row
    await db.commit()
    return files


@pytest.fixture
async def admin(make_user):
    user = await make_user("admin@example.com", role=Role.admin, first_name="Ada")
    return user, auth(create_access_token(user.id, "admin"))


async def install(client, headers, version="2.0.7", **extra):
    return await client.post(
        "/api/devices/1/firmware", json={"version": version, **extra}, headers=headers
    )


async def finished(update_id: int) -> FirmwareUpdate:
    task = updates._tasks.get(update_id)
    if task is not None:
        await asyncio.wait_for(asyncio.shield(task), 5)
    async with get_sessionmaker()() as fresh:
        return await fresh.get(FirmwareUpdate, update_id)


async def stored_device() -> Device:
    async with get_sessionmaker()() as fresh:
        return await fresh.get(Device, 1)


# ---- access ----


async def test_reading_needs_a_user_and_installing_an_admin(client, make_user, device, catalogue):
    assert (await client.get("/api/devices/1/firmware")).status_code == 401
    none = await make_user("none@example.com", role=Role.none)
    user = await make_user("user@example.com", role=Role.user)
    as_none = auth(create_access_token(none.id, "none"))
    as_user = auth(create_access_token(user.id, "user"))

    assert (await client.get("/api/devices/1/firmware", headers=as_none)).status_code == 403
    assert (await client.get("/api/devices/1/firmware", headers=as_user)).status_code == 200
    assert (await install(client, as_user)).status_code == 403
    assert (await install(client, {})).status_code == 401


# ---- the Home Assistant shape ----


async def test_the_firmware_answer_is_home_assistants_update_entity(
    client, device, catalogue, admin
):
    _, headers = admin

    body = (await client.get("/api/devices/1/firmware", headers=headers)).json()

    assert body == {
        "installed_version": "2.0.6",
        "latest_version": "2.0.7",  # not 2.1.0-rc1 nor 2.2.0-bench: test versions never count
        "release_summary": "Fixes the light.\nMore detail here.",
        "release_url": "https://github.com/o/r/releases/tag/garage-v2.0.7",
        "in_progress": False,
        "update_available": True,
        "last_update": None,
    }


async def test_without_releases_or_a_version_nothing_is_available(client, db, device, admin):
    _, headers = admin
    device.sw_version = ""
    await db.commit()

    body = (await client.get("/api/devices/1/firmware", headers=headers)).json()

    assert (body["installed_version"], body["latest_version"], body["update_available"]) == (
        None,
        None,
        False,
    )
    assert (body["release_summary"], body["release_url"]) == (None, None)
    assert (await client.get("/api/devices/9/firmware", headers=headers)).status_code == 404


def test_the_summary_fits_home_assistants_255_characters():
    assert updates.summary("") is None
    assert updates.summary("\n  \n") is None
    assert updates.summary("one\n\ntwo") == "one\ntwo"
    assert updates.summary("a" * 300) == "a" * 254 + "…"
    assert updates.summary("short\n" + "b" * 300) == "short"


# ---- an update that works ----


async def test_an_update_installs_the_version_and_follows_the_board(
    client, board, catalogue, admin
):
    user, headers = admin
    events = bus.subscribe()

    response = await install(client, headers)

    assert response.status_code == 202
    started = response.json()
    assert (started["from_version"], started["to_version"], started["source"]) == (
        "2.0.6",
        "2.0.7",
        "release",  # a release before an upload of the same version
    )
    assert (started["result"], started["by"]) == (None, {"id": user.id, "name": "Ada"})
    (url,) = board.firmware_urls
    assert url.startswith(f"{BASE}/api/firmware/download/")
    assert url.endswith("/garage-2.0.7.ota")
    assert len(url) < 160  # the board's url buffer

    row = await finished(started["id"])

    assert row.result == "ok"
    assert row.finished_at is not None
    assert (await stored_device()).sw_version == "2.0.7"
    assert not updating.is_updating(1)
    seen = [events.get_nowait() for _ in range(events.qsize())]
    assert seen == [UpdateStarted(1, row.id, "2.0.7"), UpdateFinished(1, row.id, "ok")]
    after = (await client.get("/api/devices/1/firmware", headers=headers)).json()
    assert (after["installed_version"], after["update_available"]) == ("2.0.7", False)
    assert after["last_update"]["result"] == "ok"
    assert after["last_update"]["by"] == {"id": user.id, "name": "Ada"}


async def test_the_board_is_read_as_soon_as_its_update_ends(
    client, board, catalogue, admin, monkeypatch
):
    woken = []
    monkeypatch.setattr(poller, "wake", lambda pk: woken.append((pk, updating.is_updating(pk))))

    response = await install(client, admin[1])
    await finished(response.json()["id"])

    assert woken == [(1, False)]  # once it is free: a claimed device is not read


async def test_a_test_version_or_an_upload_can_be_installed_on_purpose(
    client, board, catalogue, admin
):
    _, headers = admin

    response = await install(client, headers, "2.0.7", source="upload")
    assert response.json()["source"] == "upload"
    assert (await finished(response.json()["id"])).result == "ok"

    board.boot_after = "0000000c"
    downgrade = await install(client, headers, "2.0.5")  # older: allowed (the UI warns)
    assert (await finished(downgrade.json()["id"])).result == "ok"
    assert (await stored_device()).sw_version == "2.0.5"


async def test_an_answer_lost_while_the_board_still_flashes_ends_ok(
    client, board, catalogue, admin
):
    _, headers = admin
    board.lose = {"firmware"}

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "ok"


# ---- updates that fail ----


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (502, "server_unreachable"),
        (502, "file_not_found"),
        (502, "download_timeout"),
        (502, "download_failed"),
        (502, "verify_failed"),
        (500, "storage_error"),
        (400, "invalid_url"),
    ],
)
async def test_board_errors_end_the_update(client, board, catalogue, admin, status, code):
    _, headers = admin
    board.failures["firmware"] = (status, code)

    response = await install(client, headers)

    assert response.status_code == 202
    assert response.json()["result"] == f"failed:{code}"  # refused at once: already recorded
    assert (await finished(response.json()["id"])).result == f"failed:{code}"
    assert (await stored_device()).sw_version == "2.0.6"
    assert not updating.is_updating(1)


async def test_a_refused_token(client, board, catalogue, admin):
    _, headers = admin
    board.token = "another"

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "failed:device_token_invalid"


async def test_a_moving_door_is_a_409_at_once(client, db, board, catalogue, admin):
    _, headers = admin
    board.failures["firmware"] = (409, "door_busy")

    response = await install(client, headers)

    assert (response.status_code, response.json()["error"]["code"]) == (409, "door_busy")
    (row,) = list(await db.scalars(select(FirmwareUpdate)))
    assert row.result == "failed:door_busy"
    assert not updating.is_updating(1)
    board.failures.clear()
    assert (await install(client, headers)).status_code == 202  # once it stops


async def test_a_lost_answer_and_no_restart_is_no_answer(client, board, catalogue, admin):
    _, headers = admin
    board.lose = {"firmware"}
    board.ignore_firmware = True

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "failed:no_answer"


async def test_back_on_another_version(client, board, catalogue, admin):
    _, headers = admin
    board.flash_to = "2.0.5"

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "wrong_version"
    assert (await stored_device()).sw_version == "2.0.5"  # what it runs


async def test_another_board_takes_the_address_without_a_failed_request(
    client, board, catalogue, admin
):
    _, headers = admin
    board.ignore_firmware = True  # never silent: nothing makes the client ask again who it is

    response = await install(client, headers)
    board.device_id = "garage-ffffff"
    board.state = {**board.state, "boot_id": BOOT_2}

    assert (await finished(response.json()["id"])).result == "failed:device_mismatch"
    assert (await stored_device()).sw_version == "2.0.6"


async def test_another_board_answers_after_the_restart(client, board, catalogue, admin):
    _, headers = admin

    response = await install(client, headers)
    board.device_id = "garage-ffffff"  # DHCP gave the address to another board meanwhile

    assert (await finished(response.json()["id"])).result == "failed:device_mismatch"
    assert (await stored_device()).sw_version == "2.0.6"


async def test_a_board_that_never_comes_back_times_out(client, board, catalogue, admin):
    _, headers = admin
    board.flash_polls = 10_000

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "timeout"
    assert not updating.is_updating(1)


async def test_an_unexpected_error_ends_the_update(client, board, catalogue, admin, monkeypatch):
    _, headers = admin

    async def boom(*args):
        raise RuntimeError("bug")

    monkeypatch.setattr(updates, "_update", boom)

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "failed:internal_error"
    assert not updating.is_updating(1)


async def test_a_device_removed_during_its_update(client, db, board, catalogue, admin):
    _, headers = admin
    board.flash_polls = 10_000

    response = await install(client, headers)
    await db.delete(await db.get(Device, 1))
    await db.commit()
    task = updates._tasks[response.json()["id"]]
    await asyncio.wait_for(task, 5)

    assert not updating.is_updating(1)
    assert await updates._update(1, "http://x/garage-1.0.0.ota", "1.0.0", asyncio.Future()) == (
        "failed:device_not_found",
        None,
    )


# ---- refusals ----


async def test_refused_before_starting(client, db, device, catalogue, admin, monkeypatch):
    _, headers = admin

    missing = await install(client, headers, "9.9.9")
    wrong_source = await install(client, headers, "2.2.0-bench", source="release")
    unknown = await client.post(
        "/api/devices/9/firmware", json={"version": "2.0.7"}, headers=headers
    )
    bad = await install(client, headers, "two")
    device.online = False
    await db.commit()
    offline = await install(client, headers)
    monkeypatch.setenv("DEVICE_BASE_URL", "")
    get_settings.cache_clear()
    no_base = await install(client, headers)

    codes = [
        (r.status_code, r.json()["error"]["code"])
        for r in (missing, wrong_source, unknown, bad, offline, no_base)
    ]
    assert codes == [
        (404, "firmware_not_found"),
        (404, "firmware_not_found"),
        (404, "device_not_found"),
        (422, "validation_error"),
        (409, "device_offline"),
        (409, "device_base_url_missing"),
    ]
    assert list(await db.scalars(select(FirmwareUpdate))) == []
    assert not updating.is_updating(1)


async def test_while_it_updates_the_device_is_left_alone(client, board, catalogue, admin):
    _, headers = admin
    board.flash_polls = 10_000
    started = (await install(client, headers)).json()
    requests = len(board.requests)

    second = await install(client, headers)
    command = await client.post("/api/devices/1/entities/light/on", headers=headers)
    token = await client.patch("/api/devices/1", json={"token": "x" * 16}, headers=headers)
    removal = await client.delete("/api/devices/1", headers=headers)
    restart = await client.post("/api/devices/1/restart", headers=headers)
    reading = (await client.get("/api/devices/1/firmware", headers=headers)).json()
    poller = DevicePoller(1)
    delay = await poller.poll_once()
    log = await collect(1)

    for refused in (second, command, token, removal, restart):
        assert (refused.status_code, refused.json()["error"]["code"]) == (409, "update_in_progress")
    assert reading["in_progress"] is True
    assert (delay, poller.failures, log) == (get_settings().poll_interval_s, 0, None)
    assert (await stored_device()).online is True
    await finished(started["id"])
    # Only the update's own watcher reached the board meanwhile.
    assert {r.url.path for r in board.requests[requests:]} <= {"/api/v1/health", "/api/v1/state"}


async def test_updates_are_rate_limited(client, board, catalogue, admin, monkeypatch):
    _, headers = admin
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    get_settings.cache_clear()
    for _ in range(ratelimit.FIRMWARE_UPDATE_USER.limit):
        ratelimit.FIRMWARE_UPDATE_USER.hit(str(admin[0].id))

    assert (await install(client, headers)).status_code == 429


# ---- the download ----


async def test_the_ticket_serves_the_file_only_while_the_update_runs(
    client, board, catalogue, admin
):
    _, headers = admin
    board.flash_polls = 10_000
    started = (await install(client, headers)).json()
    (url,) = board.firmware_urls
    path = url.removeprefix(BASE)
    ticket = path.split("/")[4]

    got = await client.get(path)
    head = await client.head(path)
    wrong_name = await client.get(f"/api/firmware/download/{ticket}/garage-2.0.5.ota")
    other = await client.get("/api/firmware/download/nope/garage-2.0.7.ota")

    assert (got.status_code, got.content) == (200, content("2.0.7"))
    # Spelled exactly: the WiFi module's HTTP client matches "Content-Length: " case-sensitively.
    assert (b"Content-Length", str(len(content("2.0.7"))).encode()) in got.headers.raw
    assert "authorization" not in {k.lower() for k in got.request.headers}
    assert head.status_code == 200
    assert (b"Content-Length", str(len(content("2.0.7"))).encode()) in head.headers.raw
    assert (wrong_name.status_code, other.status_code) == (404, 404)
    await finished(started["id"])
    assert (await client.get(path)).status_code == 404


async def test_a_ticket_expires_and_a_removed_file_is_a_404(client, monkeypatch):
    monkeypatch.setattr(download, "TICKET_MAX_S", -1)
    expired = download.issue(1, "garage-1.0.0.ota")
    monkeypatch.setattr(download, "TICKET_MAX_S", 600)
    missing = download.issue(999, "garage-1.0.0.ota")

    for ticket in (expired, missing):
        response = await client.get(f"/api/firmware/download/{ticket}/garage-1.0.0.ota")
        assert response.status_code == 404
    assert expired not in download._tickets


# ---- the app's lifespan ----


async def test_updates_left_running_are_interrupted_at_start_and_at_stop(
    client, db, board, catalogue, admin
):
    _, headers = admin
    db.add(
        FirmwareUpdate(
            device_pk=1,
            from_version="2.0.5",
            to_version="2.0.6",
            source=Source.release,
            started_at=board_time(),
        )
    )
    await db.commit()
    await updates.recover()
    board.flash_polls = 10_000
    running = (await install(client, headers)).json()

    await updates.stop()

    async with get_sessionmaker()() as fresh:
        results = list(
            await fresh.scalars(select(FirmwareUpdate.result).order_by(FirmwareUpdate.id))
        )
    assert results == ["interrupted", "interrupted"]
    assert running["id"] not in updates._tasks
    assert not updating.is_updating(1)


def board_time():
    from datetime import UTC, datetime

    return datetime.now(UTC)


# ---- settings ----


@pytest.mark.parametrize(
    "value",
    ["https://10.1.1.20", "http://10.1.1.20/", "http://10.1.1.20/app", "http://a b", "10.1.1.20"],
)
def test_device_base_url_is_a_plain_http_origin(value):
    with pytest.raises(ValidationError):
        Settings(device_base_url=value)


def test_device_base_url_examples(monkeypatch):
    monkeypatch.delenv("DEVICE_BASE_URL")
    assert Settings(device_base_url="http://10.1.1.20:8000").device_base_url
    assert Settings(device_base_url="http://nas.local").device_base_url
    assert Settings().device_base_url == ""


async def test_a_record_that_cannot_be_saved_releases_the_device(
    client, board, catalogue, admin, monkeypatch
):
    _, headers = admin

    def broken(**fields):
        raise RuntimeError("database gone")

    monkeypatch.setattr(updates, "FirmwareUpdate", broken)

    assert (await install(client, headers)).status_code == 500
    assert not updating.is_updating(1)
    assert board.firmware_urls == []


async def test_a_poll_racing_the_claim_is_skipped_not_failed(device, board, monkeypatch):
    from app.core.config import get_settings as settings
    from app.devices import poller

    monkeypatch.setenv("POLL_OFFLINE_AFTER", "1")
    settings.cache_clear()
    monkeypatch.setattr(poller, "is_updating", lambda pk: False)  # checked just before the claim
    updating.claim(1)
    requests = len(board.requests)
    polling = DevicePoller(1)

    delay = await polling.poll_once()

    assert (delay, polling.failures) == (settings().poll_interval_s, 0)
    assert len(board.requests) == requests
    assert (await stored_device()).online is True


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (None, BOOT),  # 2.2.0 → 3.0.0
        (BOOT, BOOT_2),  # 3.0.0 → 3.0.x
        (BOOT, None),  # 3.0.0 → 2.2.0
    ],
)
async def test_the_board_is_back_when_it_runs_again(client, board, catalogue, admin, before, after):
    _, headers = admin
    board.state, board.boot_after = garage_state(rev=1, boot=before), after
    await DevicePoller(1).poll_once()

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "ok"
    assert (await stored_device()).sw_version == "2.0.7"
    events = bus.subscribe()
    await DevicePoller(1).poll_once()  # the restart, for everybody else
    assert Rebooted(1) in [events.get_nowait() for _ in range(events.qsize())]


async def test_the_same_run_is_not_back_whatever_its_uptime(client, board, catalogue, admin):
    _, headers = admin
    board.boot_after = BOOT

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "timeout"


@pytest.mark.parametrize(
    ("status", "result"), [(None, "failed:no_answer"), (500, "failed:internal")]
)
async def test_nothing_is_sent_when_the_state_cannot_be_read_before(
    client, board, catalogue, admin, status, result
):
    _, headers = admin
    if status is None:
        board.unreachable = True
    else:
        board.failures["state"] = (status, "internal")

    response = await install(client, headers)

    assert (response.status_code, response.json()["result"]) == (202, result)
    assert board.firmware_urls == []
    assert not updating.is_updating(1)


async def test_the_run_before_the_update_is_the_one_read_not_the_stored_one(
    client, board, catalogue, admin
):
    """It restarted since the last poll: that is not the restart of the update."""
    _, headers = admin
    board.state = garage_state(rev=1, boot="0000000c")
    board.ignore_firmware = True

    response = await install(client, headers)

    assert (await finished(response.json()["id"])).result == "timeout"
