"""Heartbeat, hub_url provisioning and take-over (app/devices/provision.py, poller intervals)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import create_access_token
from app.devices import poller, provision, push, updating
from app.devices.crypto import encrypt_token
from app.devices.models import Device, DeviceCommand
from app.devices.poller import DevicePoller, interval
from app.users.models import Role
from tests.fakeboard import BOOT_2, ENTITIES, FakeBoard, error, garage_state
from tests.helpers import auth

HOST = "10.1.3.50"
BASE = "http://10.1.1.20:8000"
OTHER = "http://10.1.1.99:8000/api/devices/push/0123456789abcdef"


@pytest.fixture(autouse=True)
def base_url(monkeypatch):
    monkeypatch.setenv("DEVICE_BASE_URL", BASE)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def pushed(rev=1, uptime_s=100, state="ok", fails=0, **kw):
    return {
        **garage_state(rev=rev, uptime_s=uptime_s, **kw),
        "push": {"state": state, "fails": fails},
    }


@pytest.fixture
def board(lan) -> FakeBoard:
    b = lan.add(HOST, FakeBoard(push=True))
    b.settings["hub_url"] = ""
    b.state = pushed(rev=1, state="off")
    return b


@pytest.fixture
async def device(db, board):
    row = Device(
        device_id="garage-abc123",
        type="garage",
        name="Garage",
        host=HOST,
        token_encrypted=encrypt_token("board-token-1"),
        entities=ENTITIES,
        online=True,
        push_capable=True,
    )
    db.add(row)
    await db.commit()
    return row


async def mine() -> str:
    return f"{BASE}/api/devices/push/{await push.instance_id()}"


async def stored(pk) -> Device:
    async with get_sessionmaker()() as fresh:
        return await fresh.get(Device, pk)


async def audit() -> list[DeviceCommand]:
    async with get_sessionmaker()() as fresh:
        return list(await fresh.scalars(select(DeviceCommand).order_by(DeviceCommand.id)))


def settings_writes(board) -> list[str]:
    return [
        r.content.decode()
        for r in board.requests
        if r.method == "POST" and r.url.path == "/api/v1/settings"
    ]


def settings_reads(board) -> int:
    return sum(r.method == "GET" and r.url.path == "/api/v1/settings" for r in board.requests)


# ---- intervals ----


@pytest.mark.parametrize(
    ("capable", "state", "target", "heartbeat"),
    [
        (True, "ok", "own", True),
        (True, "failing", "own", False),
        (True, "off", "own", False),
        (True, "ok", "elsewhere", False),
        (True, "ok", "none", False),
        (False, None, "none", False),
    ],
)
def test_interval(capable, state, target, heartbeat):
    device = Device(push_capable=capable, push_state=state, push_target=target)
    settings = get_settings()

    assert interval(device) == (settings.heartbeat_s if heartbeat else settings.poll_interval_s)


async def test_a_pushing_board_is_read_at_the_heartbeat(device, board):
    board.settings["hub_url"] = await mine()
    board.state = pushed(rev=2, state="ok")

    delay = await DevicePoller(device.id).poll_once()

    assert delay == get_settings().heartbeat_s
    assert (await stored(device.id)).push_target == "own"


async def test_a_failed_heartbeat_retries_quickly_then_goes_offline(db, device, board):
    board.settings["hub_url"] = await mine()
    board.state = pushed(rev=2, state="ok")
    p = DevicePoller(device.id)
    assert await p.poll_once() == get_settings().heartbeat_s
    board.unreachable = True

    delays = [await p.poll_once() for _ in range(get_settings().poll_offline_after)]

    assert delays[:-1] == [poller.RETRY_S] * (len(delays) - 1)
    assert delays[-1] == get_settings().poll_offline_interval_s
    assert not (await stored(device.id)).online


# ---- the provisioning table ----


async def test_equal_to_mine_is_own_and_nothing_is_written(device, board):
    board.settings["hub_url"] = await mine()

    assert await provision.provision(device.id) == "own"
    assert settings_writes(board) == []


async def test_empty_is_written(device, board):
    assert await provision.provision(device.id) == "own"

    assert board.settings["hub_url"] == await mine()
    (row,) = await audit()
    assert (row.user_id, row.entity, row.command, row.result) == (
        None,
        "settings",
        "push_provision",
        "ok",
    )
    assert row.params == {"hub_url": await mine()}


async def test_own_at_an_old_address_is_rewritten(device, board):
    board.settings["hub_url"] = f"http://10.1.1.5:8000/api/devices/push/{await push.instance_id()}"

    assert await provision.provision(device.id) == "own"
    assert board.settings["hub_url"] == await mine()


async def test_another_live_platform_is_left_alone(device, board):
    board.settings["hub_url"] = OTHER
    board.state = pushed(fails=0)

    await DevicePoller(device.id).poll_once()

    assert (await stored(device.id)).push_target == "elsewhere"
    assert board.settings["hub_url"] == OTHER
    assert settings_writes(board) == []


@pytest.mark.parametrize(("fails", "taken"), [(4, False), (5, True)])
async def test_another_platform_is_taken_after_5_failures(db, device, board, fails, taken):
    board.settings["hub_url"] = OTHER
    device.push_fails = fails
    await db.commit()

    target = await provision.provision(device.id)

    assert target == ("own" if taken else "elsewhere")
    assert board.settings["hub_url"] == (await mine() if taken else OTHER)


async def test_a_hostname_base_url_is_none_and_nothing_is_written(device, board, monkeypatch):
    monkeypatch.setenv("DEVICE_BASE_URL", "http://backend:8000")
    get_settings.cache_clear()

    assert await provision.provision(device.id) == "none"
    assert board.requests == []


async def test_a_board_that_does_not_push_is_none(db, device, board):
    device.push_capable = False
    await db.commit()

    assert await provision.provision(device.id) == "none"
    assert board.requests == []


async def test_a_board_that_does_not_answer_keeps_its_target(db, device, board):
    device.push_target = "own"
    await db.commit()
    board.unreachable = True

    assert await provision.provision(device.id) is None
    assert (await stored(device.id)).push_target == "own"


async def test_a_refused_write_is_recorded(device, board, monkeypatch):
    monkeypatch.setattr(board, "post_settings", lambda body: error(500, "save_failed"))

    assert await provision.provision(device.id) is None
    (row,) = await audit()
    assert (row.command, row.result, row.status) == ("push_provision", "save_failed", 500)


async def test_a_removed_device_is_not_provisioned(db, device):
    pk = device.id
    await db.delete(device)
    await db.commit()

    assert await provision.provision(pk) is None


async def test_the_board_s_previous_token_is_settled_first(db, device, board):
    device.token_previous_encrypted = device.token_encrypted
    device.token_encrypted = encrypt_token("board-token-2")  # rotation not confirmed
    await db.commit()

    assert await provision.provision(device.id) == "own"
    row = await stored(device.id)
    assert row.token_previous_encrypted is None


async def test_nothing_during_an_update(device, board):
    updating.claim(device.id)
    try:
        assert await provision.provision(device.id) is None
    finally:
        updating.release(device.id)
    assert board.requests == []


# ---- triggers ----


async def test_the_first_read_after_start_provisions_then_not_again(device, board):
    p = DevicePoller(device.id)
    await p.poll_once()
    assert settings_reads(board) == 1
    board.state = pushed(rev=2, uptime_s=102)

    await p.poll_once()
    await p.poll_once()

    assert settings_reads(board) == 1
    assert DevicePoller(device.id).provisioned is False  # a new process start provisions again


async def test_a_board_that_refuses_the_url_is_followed_the_same(device, board, monkeypatch):
    monkeypatch.setattr(board, "post_settings", lambda body: error(500, "save_failed"))
    p = DevicePoller(device.id)

    await p.poll_once()

    assert p.provisioned is True  # tried: the next trigger tries again
    assert board.settings["hub_url"] == ""


async def test_a_restart_read_provisions(db, device, board):
    p = DevicePoller(device.id)
    board.state = pushed(rev=5, uptime_s=1000)
    await p.poll_once()
    board.state = pushed(rev=1, uptime_s=3, boot=BOOT_2)  # restarted

    await p.poll_once()

    assert settings_reads(board) == 2


async def test_a_heartbeat_with_a_missed_rev_provisions(db, device, board):
    board.settings["hub_url"] = await mine()
    board.state = pushed(rev=2, uptime_s=100)
    p = DevicePoller(device.id)
    await p.poll_once()
    assert settings_reads(board) == 1
    # Another platform took the board over: its changes no longer reach this one.
    board.settings["hub_url"] = OTHER
    board.state = pushed(rev=4, uptime_s=160)

    await p.poll_once()

    assert settings_reads(board) == 2
    assert (await stored(device.id)).push_target == "elsewhere"


async def test_a_heartbeat_without_a_missed_rev_does_not_provision(device, board):
    board.settings["hub_url"] = await mine()
    board.state = pushed(rev=2, uptime_s=100)
    p = DevicePoller(device.id)
    await p.poll_once()
    board.state = pushed(rev=2, uptime_s=160)

    await p.poll_once()

    assert settings_reads(board) == 1


async def test_a_polled_read_of_an_own_device_does_not_provision(device, board):
    board.settings["hub_url"] = await mine()
    board.state = pushed(rev=2, state="failing", fails=1)  # its pushes fail: polled, not heartbeat
    p = DevicePoller(device.id)
    await p.poll_once()
    board.state = pushed(rev=3, uptime_s=102, state="failing", fails=2)

    await p.poll_once()

    assert settings_reads(board) == 1


async def test_elsewhere_with_failing_pushes_is_taken_on_a_later_read(device, board):
    board.settings["hub_url"] = OTHER
    p = DevicePoller(device.id)
    await p.poll_once()
    assert (await stored(device.id)).push_target == "elsewhere"
    board.state = pushed(rev=2, uptime_s=102, state="failing", fails=4)
    await p.poll_once()
    assert settings_reads(board) == 1  # 4 failures: not a trigger yet
    board.state = pushed(rev=3, uptime_s=104, state="failing", fails=5)

    await p.poll_once()

    assert settings_reads(board) == 2
    assert board.settings["hub_url"] == await mine()
    assert (await stored(device.id)).push_target == "own"


async def test_a_board_already_on_2_1_0_is_recognised_from_its_state(db, device, board):
    device.push_capable = False  # registered before this platform version: /info not re-read
    await db.commit()

    await DevicePoller(device.id).poll_once()

    row = await stored(device.id)
    assert (row.push_capable, row.push_target) == (True, "own")
    assert board.settings["hub_url"] == await mine()


async def test_a_lost_push_is_repaired_by_the_next_heartbeat(device, board):
    board.settings["hub_url"] = await mine()
    board.state = pushed(rev=2, uptime_s=100)
    p = DevicePoller(device.id)
    await p.poll_once()
    board.state = pushed(rev=3, uptime_s=150, door="open")  # its push never arrived

    await p.poll_once()

    row = await stored(device.id)
    assert (row.rev, row.state["door"]["state"]) == (3, "open")


async def test_the_push_handler_never_provisions(client, device, board, monkeypatch):
    calls = []
    monkeypatch.setattr(provision, "provision", lambda pk: calls.append(pk))

    response = await client.post(
        f"/api/devices/push/{await push.instance_id()}",
        json={"device_id": "garage-abc123", "state": pushed(rev=2)},
        headers={"Authorization": "Bearer board-token-1"},
    )

    assert response.status_code == 204
    assert calls == []
    assert board.requests == []


# ---- take-over ----


@pytest.fixture
async def admin_headers(make_user):
    admin = await make_user("admin@example.com", role=Role.admin)
    return auth(create_access_token(admin.id, "admin")), admin


async def take(client, headers, pk):
    return await client.post(f"/api/devices/{pk}/push/take-over", headers=headers)


async def test_take_over_writes_mine_whatever_the_board_says(client, device, board, admin_headers):
    headers, admin = admin_headers
    board.settings["hub_url"] = OTHER

    response = await take(client, headers, device.id)

    assert response.status_code == 200
    assert response.json()["push_target"] == "own"
    assert board.settings["hub_url"] == await mine()
    (row,) = await audit()
    assert (row.user_id, row.command) == (admin.id, "push_take_over")


async def test_take_over_needs_an_admin(client, device, make_user):
    assert (await take(client, {}, device.id)).status_code == 401
    user = await make_user("ana@example.com", role=Role.user)

    response = await take(client, auth(create_access_token(user.id, "user")), device.id)

    assert response.status_code == 403


async def test_take_over_unavailable(client, db, device, board, admin_headers, monkeypatch):
    headers, _ = admin_headers
    device.push_capable = False
    await db.commit()

    response = await take(client, headers, device.id)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "push_unavailable"
    device.push_capable = True
    await db.commit()
    monkeypatch.setenv("DEVICE_BASE_URL", "")
    get_settings.cache_clear()
    assert (await take(client, headers, device.id)).json()["error"]["code"] == "push_unavailable"


async def test_take_over_of_a_board_that_fails(client, device, board, admin_headers):
    headers, _ = admin_headers
    board.unreachable = True

    response = await take(client, headers, device.id)

    assert (response.status_code, response.json()["error"]["code"]) == (502, "device_unreachable")


async def test_take_over_of_an_unknown_device(client, admin_headers):
    assert (await take(client, admin_headers[0], 99)).status_code == 404


async def test_take_over_is_rate_limited(client, device, board, admin_headers, monkeypatch):
    headers, _ = admin_headers
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    get_settings.cache_clear()
    for _ in range(ratelimit.DEVICE_TOKEN_USER.limit):
        await take(client, headers, device.id)

    assert (await take(client, headers, device.id)).status_code == 429


# ---- status ----


async def test_status_counts_pushing_devices(client, db, device, admin_headers, monkeypatch):
    headers, _ = admin_headers
    device.push_target, device.push_state = "own", "ok"
    db.add(
        Device(
            device_id="garage-abc124",
            type="garage",
            name="B",
            host="10.1.3.51",
            entities=[],
            push_target="own",
            push_state="failing",
            last_seen_at=datetime.now(UTC),
        )
    )
    await db.commit()

    body = (await client.get("/api/system/status", headers=headers)).json()

    assert body["devices"]["push"] == 1
    assert body["heartbeat_s"] == get_settings().heartbeat_s
    assert (body["admin"]["push_ready"], body["admin"]["push_blocked"]) == (True, None)


@pytest.mark.parametrize(
    ("base", "why"),
    [("", "device_base_url_missing"), ("http://nas.lan:8000", "device_base_url_not_ipv4")],
)
async def test_status_says_why_push_is_not_ready(client, admin_headers, monkeypatch, base, why):
    monkeypatch.setenv("DEVICE_BASE_URL", base)
    get_settings.cache_clear()

    body = (await client.get("/api/system/status", headers=admin_headers[0])).json()

    assert (body["admin"]["push_ready"], body["admin"]["push_blocked"]) == (False, why)


async def test_equal_intervals_do_not_make_polled_reads_heartbeats(device, board, monkeypatch):
    monkeypatch.setenv("HEARTBEAT_S", "10")
    monkeypatch.setenv("POLL_INTERVAL_S", "10")
    get_settings.cache_clear()
    board.settings["hub_url"] = await mine()
    board.state = pushed(rev=2, state="failing", fails=1)
    p = DevicePoller(device.id)
    await p.poll_once()
    board.state = pushed(rev=3, uptime_s=102, state="failing", fails=2)

    await p.poll_once()

    assert settings_reads(board) == 1
