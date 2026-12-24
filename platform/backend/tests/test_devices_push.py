"""Boards pushing their state: POST /api/devices/push/{instance_id} (app/devices/push.py)."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import create_access_token
from app.devices import poller, push, updating
from app.devices.bus import StateChanged, WentOnline, bus
from app.devices.crypto import encrypt_token
from app.devices.models import Device, PlatformInstance
from app.devices.poller import DevicePoller, Supervisor
from app.users.models import Role
from tests.fakeboard import BOOT, BOOT_2, ENTITIES, FakeBoard, garage_state
from tests.helpers import auth

HOST = "10.1.3.50"
TOKEN = "board-token-1"


@pytest.fixture
async def device(db, lan):
    lan.add(HOST)
    now = datetime.now(UTC)
    row = Device(
        device_id="garage-abc123",
        type="garage",
        name="Garage",
        host=HOST,
        token_encrypted=encrypt_token(TOKEN),
        entities=ENTITIES,
        state=garage_state(rev=5, uptime_s=1000),
        rev=5,
        boot_id=BOOT,
        uptime_s=1000,
        state_at=now,
        last_seen_at=now,
        online=True,
    )
    db.add(row)
    await db.commit()
    return row


@pytest.fixture
def events():
    return bus.subscribe()


def drain(queue) -> list:
    out = []
    while not queue.empty():
        out.append(queue.get_nowait())
    return out


async def send(client, state, *, token=TOKEN, device_id="garage-abc123", instance=None, **kw):
    instance = instance or await push.instance_id()
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    body = kw.pop("content", None)
    if body is None:
        kw["json"] = {"device_id": device_id, "state": state}
    else:
        kw["content"] = body
    return await client.post(f"/api/devices/push/{instance}", headers=headers, **kw)


async def stored(pk) -> Device:
    async with get_sessionmaker()() as fresh:
        return await fresh.get(Device, pk)


def pushing(rev, uptime_s=1001, push_state="ok", fails=0, **state):
    return {
        **garage_state(rev=rev, uptime_s=uptime_s, **state),
        "push": {"state": push_state, "fails": fails},
    }


@pytest.fixture
def limits_on(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


# ---- instance id ----


async def test_the_instance_id_is_created_once_and_kept(db):
    first = await push.instance_id()
    push.reset()

    assert len(first) == 16 and all(c in "0123456789abcdef" for c in first)
    assert await push.instance_id() == first
    assert list(await db.scalars(select(PlatformInstance.instance_id))) == [first]


async def test_the_push_url(monkeypatch):
    monkeypatch.setenv("DEVICE_BASE_URL", "http://10.1.1.20:8000")
    get_settings.cache_clear()
    try:
        url = await push.push_url()
    finally:
        get_settings.cache_clear()

    assert url == f"http://10.1.1.20:8000/api/devices/push/{await push.instance_id()}"


async def test_no_push_url_without_a_device_base_url(monkeypatch):
    monkeypatch.setenv("DEVICE_BASE_URL", "")
    get_settings.cache_clear()
    try:
        assert await push.push_url() is None
    finally:
        get_settings.cache_clear()


# ---- storing ----


async def test_a_push_is_stored_and_published(client, lan, device, events):
    response = await send(client, pushing(6, door="opening"))

    assert response.status_code == 204
    row = await stored(device.id)
    assert (row.rev, row.state["door"]["state"], row.uptime_s) == (6, "opening", 1001)
    assert (row.push_capable, row.push_state, row.push_fails) == (True, "ok", 0)
    assert drain(events) == [StateChanged(device.id, 6)]
    assert lan.boards[HOST].requests == []  # never calls the board


async def test_the_same_rev_is_stored_without_an_event(client, device, events):
    response = await send(client, pushing(5, uptime_s=1003))

    assert response.status_code == 204
    assert (await stored(device.id)).uptime_s == 1003
    assert drain(events) == []


async def test_a_rev_that_goes_back_is_left_to_the_poller(client, device, events, monkeypatch):
    woken = []
    monkeypatch.setattr(poller, "wake", woken.append)

    response = await send(client, pushing(4, door="open"))

    assert (response.status_code, woken) == (202, [device.id])
    row = await stored(device.id)
    assert (row.rev, row.state["door"]["state"]) == (5, "closed")
    assert drain(events) == []


async def test_the_push_status_is_stored(client, device):
    assert (await send(client, pushing(6, push_state="failing", fails=3))).status_code == 204

    row = await stored(device.id)
    assert (row.push_state, row.push_fails) == ("failing", 3)


@pytest.mark.parametrize("value", [{"state": "weird", "fails": -1}, {"state": "ok", "fails": True}])
async def test_a_strange_push_status_is_stored_as_unknown(client, device, value):
    response = await send(client, {**garage_state(rev=6, uptime_s=1001), "push": value})

    assert response.status_code == 204
    row = await stored(device.id)
    assert row.push_capable
    assert (row.push_state, row.push_fails) == (
        None if value["state"] == "weird" else "ok",
        None,
    )


async def test_an_offline_device_comes_back_online(client, db, device, events):
    device.online = False
    await db.commit()

    await send(client, pushing(6))

    assert (await stored(device.id)).online
    assert drain(events) == [WentOnline(device.id), StateChanged(device.id, 6)]


async def test_the_device_shows_its_push_fields(client, device, make_user):
    user = await make_user("ana@example.com", role=Role.user)
    await send(client, pushing(6, push_state="ok"))

    body = (
        await client.get(
            f"/api/devices/{device.id}", headers=auth(create_access_token(user.id, "user"))
        )
    ).json()

    assert (body["push_capable"], body["push_state"]) == (True, "ok")


# ---- refusals ----


async def test_another_instance_is_404(client, device):
    response = await send(client, pushing(6), instance="0000000000000000")

    assert response.status_code == 404
    assert response.json()["error"] == {"code": "not_found", "message": "Not found"}


@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"token": "wrong-token-9"}, "bad token"),
        ({"token": None}, "no token"),
        ({"device_id": "garage-ffffff"}, "unknown device"),
    ],
)
async def test_refused_pushes_are_401_and_never_log_the_token(
    client, lan, device, events, caplog, kwargs, reason
):
    caplog.set_level(logging.INFO)

    response = await send(client, pushing(6), **kwargs)

    assert response.status_code == 401, reason
    assert response.json()["error"]["code"] == "unauthorized"
    assert (await stored(device.id)).rev == 5
    assert drain(events) == []
    assert "Refused a push for device" in caplog.text
    assert "wrong-token-9" not in caplog.text and TOKEN not in caplog.text
    assert lan.boards[HOST].requests == []


async def test_a_token_that_no_longer_decrypts_is_refused(client, db, device):
    device.token_encrypted = "not-a-fernet-token"
    await db.commit()

    assert (await send(client, pushing(6))).status_code == 401


async def test_a_board_without_a_token_cannot_push(client, db, device):
    device.token_encrypted = None
    await db.commit()

    assert (await send(client, pushing(6))).status_code == 401


async def test_the_previous_token_is_accepted_and_kept_without_calling_the_board(
    client, db, lan, device
):
    # A rotation the board did not confirm: it still has the old token.
    device.token_previous_encrypted = device.token_encrypted
    device.token_encrypted = encrypt_token("board-token-2")
    await db.commit()

    response = await send(client, pushing(6))

    assert response.status_code == 204
    row = await stored(device.id)
    assert row.token_previous_encrypted is None
    assert (await send(client, pushing(7))).status_code == 204  # now the current token
    assert (await send(client, pushing(8), token="board-token-2")).status_code == 401
    assert lan.boards[HOST].requests == []


async def test_a_new_token_the_platform_has_not_stored_is_refused(client, device):
    assert (await send(client, pushing(6), token="board-token-3")).status_code == 401


async def test_an_oversized_body_is_413(client, device):
    big = pushing(6)
    big["padding"] = "x" * 9000

    response = await send(client, big)

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "push_too_large"


async def test_a_body_larger_than_announced_is_413(client, device):
    async def chunks():
        yield b'{"device_id": "garage-abc123", "state": {"rev": 6, "pad": "'
        yield b"x" * 9000
        yield b'"}}'

    response = await send(client, None, content=chunks())

    assert response.status_code == 413


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[]",
        b'{"device_id": "garage-abc123"}',
        b'{"device_id": 7, "state": {"rev": 6}}',
        b'{"device_id": "", "state": {"rev": 6}}',
        # Board ids only: the id goes into the log on a refusal (no forged lines).
        b'{"device_id": "x\\n2026-12-15 00:00:00 INFO app.auth: FORGED", "state": {"rev": 6}}',
        b'{"device_id": "garage-abc123\\n", "state": {"rev": 6}}',
        b'{"device_id": "' + b"a" * 65 + b'", "state": {"rev": 6}}',
        b'{"device_id": "garage-abc123", "state": {"rev": "6"}}',
        b'{"device_id": "garage-abc123", "state": {"rev": true}}',
        b'{"device_id": "garage-abc123", "state": {"rev": 6, "name": "a\\u0000b"}}',
    ],
)
async def test_a_malformed_push_is_400(client, device, body):
    response = await send(client, None, content=body)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_push"
    assert (await stored(device.id)).rev == 5


async def test_a_bad_content_length_is_400(client, device):
    response = await client.post(
        f"/api/devices/push/{await push.instance_id()}",
        content=b"{}",
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Length": "x"},
    )

    assert response.status_code == 400


async def test_the_address_limit_comes_before_authentication(client, device, limits_on):
    for _ in range(ratelimit.PUSH_IP.limit):
        await send(client, pushing(6), token="wrong-token-9")

    response = await send(client, pushing(6))

    assert response.status_code == 429


async def test_each_device_is_limited(client, device, limits_on, monkeypatch):
    monkeypatch.setattr(ratelimit.PUSH_IP, "limit", 1000)
    for i in range(ratelimit.PUSH_DEVICE.limit):
        assert (await send(client, pushing(6 + i))).status_code == 204

    response = await send(client, pushing(100))

    assert response.status_code == 429
    assert (await stored(device.id)).rev == 5 + ratelimit.PUSH_DEVICE.limit


# ---- update and restart ----


async def test_during_an_update_nothing_is_stored(client, lan, device, events):
    updating.claim(device.id)
    try:
        response = await send(client, pushing(6))
    finally:
        updating.release(device.id)

    assert response.status_code == 202
    assert (await stored(device.id)).rev == 5
    assert drain(events) == []
    assert lan.boards[HOST].requests == []


async def test_a_restart_wakes_the_poller_and_stores_nothing(
    client, lan, device, events, monkeypatch
):
    woken = []
    monkeypatch.setattr(poller, "wake", woken.append)

    state = {**pushing(1, uptime_s=3), "boot_id": BOOT_2}
    response = await send(client, state)

    assert response.status_code == 202
    assert woken == [device.id]
    row = await stored(device.id)
    assert (row.rev, row.uptime_s) == (5, 1000)
    assert row.last_seen_at > device.last_seen_at  # it was heard of
    assert drain(events) == []
    assert lan.boards[HOST].requests == []


# ---- wake ----


async def test_wake_reads_the_device_now(db, lan, device, monkeypatch):
    monkeypatch.setattr(poller, "RESYNC_S", 3600)
    board = lan.boards[HOST]
    board.state = garage_state(rev=5, uptime_s=1001)
    monkeypatch.setattr(get_settings(), "poll_interval_s", 3600)
    supervisor = Supervisor()
    monkeypatch.setattr(poller, "_supervisor", supervisor)
    await supervisor.sync()
    try:
        await _until(lambda: _state_reads(board) == 1)
        board.state = garage_state(rev=1, uptime_s=2, boot=BOOT_2)  # restarted

        poller.wake(device.id)

        await _until(lambda: _state_reads(board) == 2)
    finally:
        await supervisor.stop()


async def test_wake_without_polling_is_a_no_op(monkeypatch):
    monkeypatch.setattr(poller, "_supervisor", None)
    poller.wake(1)
    supervisor = Supervisor()
    monkeypatch.setattr(poller, "_supervisor", supervisor)
    poller.wake(1)  # no task for this device

    assert supervisor.pollers == {}


async def test_a_woken_poller_clears_its_event(monkeypatch):
    p = DevicePoller(1)
    calls = []

    async def poll_once():
        calls.append(1)
        return None if len(calls) == 2 else 3600

    monkeypatch.setattr(p, "poll_once", poll_once)
    task = asyncio.create_task(p.run())
    await asyncio.sleep(0.01)
    p.woken.set()
    await asyncio.wait_for(task, 1)

    assert len(calls) == 2 and not p.woken.is_set()


def _state_reads(board: FakeBoard) -> int:
    return sum(r.url.path == "/api/v1/state" for r in board.requests)


async def _until(condition, within_s=3.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within_s
    while not condition():
        assert loop.time() < deadline, "condition not met in time"
        await asyncio.sleep(0.01)


async def test_info_push_marks_the_device_push_capable(db, lan, device, monkeypatch):
    board = lan.boards[HOST]
    board.state = garage_state(rev=1, uptime_s=2, boot=BOOT_2)  # the poller re-reads /info
    info = FakeBoard.info
    monkeypatch.setattr(FakeBoard, "info", lambda self: {**info(self), "push": True})

    await DevicePoller(device.id).poll_once()

    assert (await stored(device.id)).push_capable


async def test_a_state_without_push_clears_the_push_status(client, db, device):
    await send(client, pushing(6, push_state="failing", fails=2))

    async with get_sessionmaker()() as session:
        from app.devices.state import received, store_state

        await store_state(session, device.id, garage_state(rev=7), datetime.now(UTC), received())
        await session.commit()

    row = await stored(device.id)
    assert (row.push_state, row.push_fails) == (None, None)
    assert row.push_capable  # once seen, kept until /info says otherwise


async def test_after_a_long_silence_a_push_is_still_stored(client, db, device):
    # Its clock runs slow: the uptime fell behind ours, and that means nothing.
    device.state_at -= timedelta(hours=7)
    await db.commit()

    response = await send(client, pushing(6, uptime_s=1600))

    assert response.status_code == 204


async def test_a_wrong_clock_is_logged_once_an_hour(client, device, caplog, monkeypatch):
    def at(seconds, rev):
        date = datetime.now(UTC) + timedelta(seconds=seconds)
        return {**pushing(rev), "time": date.strftime("%Y-%m-%dT%H:%M:%SZ")}

    def warnings():
        return [r.getMessage() for r in caplog.records if "clock of device" in r.getMessage()]

    for state in (at(5, 6), pushing(7), {**pushing(8), "time": None}, {**pushing(9), "time": "x"}):
        assert (await send(client, state)).status_code == 204
    assert warnings() == []

    for rev in (10, 11):
        assert (await send(client, at(-60, rev))).status_code == 204  # stored all the same
    assert len(warnings()) == 1
    assert "garage-abc123 is -6" in warnings()[0]
    push._clock_warned[device.id] -= push.CLOCK_WARN_EVERY_S
    await send(client, at(-60, 12))
    assert len(warnings()) == 2


async def test_a_previous_token_swapped_meanwhile_is_still_accepted(db, device, caplog):
    device.token_previous_encrypted = device.token_encrypted
    device.token_encrypted = encrypt_token("board-token-2")
    await db.commit()
    async with get_sessionmaker()() as other:  # another push swapped it first
        row = await other.get(Device, device.id)
        row.token_encrypted, row.token_previous_encrypted = row.token_previous_encrypted, None
        await other.commit()
    caplog.set_level(logging.INFO)

    assert await push._authenticate(db, device, TOKEN) is True
    assert "kept that one" not in caplog.text


async def test_a_push_with_the_new_token_confirms_the_rotation(client, db, lan, device):
    device.token_previous_encrypted = encrypt_token("board-token-0")
    await db.commit()

    assert (await send(client, pushing(6))).status_code == 204

    row = await stored(device.id)
    assert row.token_previous_encrypted is None
    assert (await send(client, pushing(7), token="board-token-0")).status_code == 401
    assert lan.boards[HOST].requests == []
