"""POST /api/devices/{id}/refresh: read a board's state now, as a poll would."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.core.security import create_access_token
from app.devices import poller, updating
from app.devices.bus import Rebooted, StateChanged, WentOnline, bus
from app.devices.crypto import encrypt_token
from app.devices.models import Device
from app.devices.state import received, store_state
from app.users.models import Role
from tests.fakeboard import BOOT, BOOT_2, ENTITIES, garage_state
from tests.helpers import auth

HOST = "10.1.3.50"


@pytest.fixture
async def device(db, lan):
    # The board has been up for the 5 s since it was last seen: not a restart.
    lan.add(HOST).state = garage_state(rev=1, uptime_s=105)
    row = Device(
        device_id="garage-abc123",
        type="garage",
        name="Garage",
        host=HOST,
        token_encrypted=encrypt_token("board-token-1"),
        entities=ENTITIES,
        state=garage_state(rev=1),
        rev=1,
        boot_id=BOOT,
        uptime_s=100,
        online=True,
        # Read long enough ago that a refresh asks the board.
        last_seen_at=datetime.now(UTC) - timedelta(seconds=5),
        state_at=datetime.now(UTC) - timedelta(seconds=5),
    )
    db.add(row)
    await db.commit()
    return row


@pytest.fixture
async def ana(make_user):
    user = await make_user("ana@example.com", role=Role.user, first_name="Ana")
    return user, auth(create_access_token(user.id, "user"))


async def refresh(client, headers, pk=1):
    return await client.post(f"/api/devices/{pk}/refresh", headers=headers)


async def stored(pk) -> Device:
    async with get_sessionmaker()() as fresh:
        return await fresh.get(Device, pk)


def drain(events) -> list:
    found = []
    while not events.empty():
        found.append(events.get_nowait())
    return found


def state_reads(board) -> int:
    return sum(1 for r in board.requests if r.url.path == "/api/v1/state")


# ---- access ----


async def test_refresh_needs_a_user_role(client, make_user, device, lan):
    assert (await refresh(client, {})).status_code == 401
    none = await make_user("none@example.com", role=Role.none)

    response = await refresh(client, auth(create_access_token(none.id, "none")))

    assert response.status_code == 403
    assert state_reads(lan.boards[HOST]) == 0


async def test_refresh_of_an_unknown_device_is_404(client, ana):
    response = await refresh(client, ana[1], pk=99)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "device_not_found"


async def test_an_admin_can_refresh(client, make_user, device, lan):
    admin = await make_user("admin@example.com", role=Role.admin)
    lan.boards[HOST].state = garage_state(rev=2, uptime_s=105)

    response = await refresh(client, auth(create_access_token(admin.id, "admin")))

    assert response.status_code == 200
    assert response.json()["rev"] == 2


# ---- the read ----


async def test_refresh_stores_a_new_state_and_publishes_it(client, lan, device, ana):
    lan.boards[HOST].state = garage_state(rev=2, uptime_s=105, door="open")
    events = bus.subscribe()

    response = await refresh(client, ana[1])

    assert response.status_code == 200
    body = response.json()
    assert (body["rev"], body["state"]["door"]["state"], body["uptime_s"]) == (2, "open", 105)
    saved = await stored(device.id)
    assert (saved.rev, saved.state["door"]["state"]) == (2, "open")
    assert drain(events) == [StateChanged(device.id, 2)]
    assert state_reads(lan.boards[HOST]) == 1


async def test_same_rev_stores_the_counters_and_publishes_nothing(client, lan, device, ana):
    state = garage_state(rev=1, uptime_s=106)
    state["door"]["since_s"] = 16
    lan.boards[HOST].state = state
    events = bus.subscribe()

    response = await refresh(client, ana[1])

    assert response.status_code == 200
    saved = await stored(device.id)
    assert (saved.rev, saved.uptime_s, saved.state["door"]["since_s"]) == (1, 106, 16)
    assert drain(events) == []


async def test_a_restarted_board_is_handled_as_the_poller_does(client, lan, device, ana):
    board = lan.boards[HOST]
    board.sw_version = "2.0.7"
    board.state = garage_state(rev=1, uptime_s=3, boot=BOOT_2)
    events = bus.subscribe()

    response = await refresh(client, ana[1])

    assert response.status_code == 200
    assert [r.url.path for r in board.requests][-2:] == ["/api/v1/state", "/api/v1/info"]
    saved = await stored(device.id)
    assert (saved.sw_version, saved.uptime_s, saved.rev) == ("2.0.7", 3, 1)
    assert drain(events) == [Rebooted(device.id), StateChanged(device.id, 1)]


async def test_an_offline_board_that_answers_comes_back_online(client, db, lan, device, ana):
    device.online = False
    await db.commit()
    lan.boards[HOST].state = garage_state(rev=2, uptime_s=200)
    events = bus.subscribe()

    response = await refresh(client, ana[1])

    assert response.status_code == 200
    assert response.json()["online"] is True
    assert drain(events) == [WentOnline(device.id), StateChanged(device.id, 2)]


async def test_a_restart_stored_while_the_board_answers_is_read_again(client, lan, device, ana):
    """The refresh compared its answer with a run that is no longer the stored one."""
    board = lan.boards[HOST]
    board.state = garage_state(rev=1, uptime_s=105)
    real = board.answer

    async def restarted_meanwhile(request):
        board.requests.append(request)
        response = real(request)
        if request.url.path.endswith("/state") and state_reads(board) == 1:
            board.state = garage_state(rev=3, uptime_s=2, boot=BOOT_2)
            async with get_sessionmaker()() as other:
                now = datetime.now(UTC)
                await store_state(other, device.id, board.state, now, received(), new_boot=True)
                await other.commit()
        return response

    board.handle = restarted_meanwhile
    board.sw_version = device.sw_version

    response = await refresh(client, ana[1])

    assert (response.status_code, response.json()["rev"]) == (200, 3)
    assert state_reads(board) == 2


async def test_a_refresh_does_not_chase_a_board_for_ever(client, lan, device, ana):
    """Every answer finds a newer run of the board stored meanwhile."""
    board = lan.boards[HOST]
    real, runs = board.answer, iter(range(1, 100))

    async def always_overtaken(request):
        board.requests.append(request)
        response = real(request)
        if request.url.path.endswith("/state"):
            board.state = garage_state(rev=3, boot=f"{next(runs):08x}")
            async with get_sessionmaker()() as other:
                now = datetime.now(UTC)
                await store_state(other, device.id, board.state, now, received(), new_boot=True)
                await other.commit()
        return response

    board.handle = always_overtaken
    board.state = garage_state(rev=1)

    response = await refresh(client, ana[1])

    assert (response.status_code, state_reads(board)) == (200, 3)
    assert response.json()["state"]["boot_id"] == "00000003"  # what is stored by then


async def test_a_board_heard_of_but_not_stored_is_read(client, db, lan, device, ana):
    """A push of a restart moves `last_seen_at` only: the stored state is still the old one."""
    device.state_at = datetime.now(UTC) - timedelta(seconds=30)
    device.last_seen_at = datetime.now(UTC)
    await db.commit()

    await refresh(client, ana[1])

    assert state_reads(lan.boards[HOST]) == 1


# ---- one read for many callers ----


async def test_concurrent_refreshes_share_one_read(client, lan, device, ana):
    board = lan.boards[HOST]
    board.state = garage_state(rev=2, uptime_s=105)
    board.delay_s = 0.2

    first, second = await asyncio.gather(refresh(client, ana[1]), refresh(client, ana[1]))

    assert (first.status_code, second.status_code) == (200, 200)
    assert first.json()["rev"] == second.json()["rev"] == 2
    assert state_reads(board) == 1


async def test_a_read_under_a_second_old_is_reused(client, db, lan, device, ana):
    device.state_at = datetime.now(UTC) - timedelta(seconds=0.3)
    await db.commit()

    response = await refresh(client, ana[1])

    assert response.status_code == 200
    assert response.json()["rev"] == 1
    assert state_reads(lan.boards[HOST]) == 0


async def test_an_offline_device_is_always_asked(client, db, lan, device, ana):
    device.online = False
    device.state_at = datetime.now(UTC) - timedelta(seconds=0.3)
    await db.commit()

    await refresh(client, ana[1])

    assert state_reads(lan.boards[HOST]) == 1


async def test_a_refresh_never_overlaps_the_poller_on_the_board(client, lan, device, ana):
    from app.devices.poller import DevicePoller

    board = lan.boards[HOST]
    board.delay_s = 0.1

    await asyncio.gather(DevicePoller(device.id).poll_once(), refresh(client, ana[1]))

    assert board.max_in_flight == 1
    assert state_reads(board) == 2


async def test_callers_that_start_together_still_share_one_read(lan, device):
    """Both load the device before either has started the read: the second finds it after."""
    board = lan.boards[HOST]
    board.delay_s = 0.1
    started = []

    await asyncio.gather(
        poller.refresh(device.id, lambda: started.append(1)),
        poller.refresh(device.id, lambda: started.append(2)),
    )

    assert len(started) == 1  # either one starts it, never both
    assert state_reads(board) == 1


async def test_a_caller_arriving_during_a_read_joins_it(lan, device):
    board = lan.boards[HOST]
    board.delay_s = 0.2
    started = []
    first = asyncio.create_task(poller.refresh(device.id, lambda: started.append(1)))
    await asyncio.sleep(0.1)  # the first read is now waiting for the board

    await poller.refresh(device.id, lambda: started.append(2))
    await first

    assert started == [1]
    assert state_reads(board) == 1


async def test_a_cancelled_read_is_forgotten(lan, device):
    """At shutdown the shared read can be cancelled: its callers see it, the next refresh reads."""
    lan.boards[HOST].delay_s = 0.2
    caller = asyncio.create_task(poller.refresh(device.id, lambda: None))
    await asyncio.sleep(0.05)

    poller._refreshing[device.id].cancel()

    with pytest.raises(asyncio.CancelledError):
        await caller
    assert device.id not in poller._refreshing


async def test_a_device_removed_while_its_board_answers_is_404(db, lan, device):
    board = lan.boards[HOST]
    board.delay_s = 0.2

    async def remove_meanwhile():
        await asyncio.sleep(0.05)
        async with get_sessionmaker()() as other:
            await other.delete(await other.get(Device, device.id))
            await other.commit()

    with pytest.raises(AppError) as raised:
        await asyncio.gather(poller.refresh(device.id, lambda: None), remove_meanwhile())

    assert raised.value.code == "device_not_found"


# ---- failures ----


async def test_a_board_that_does_not_answer_changes_nothing(client, lan, device, ana):
    lan.boards[HOST].unreachable = True
    events = bus.subscribe()

    response = await refresh(client, ana[1])

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "device_unreachable"
    saved = await stored(device.id)
    assert (saved.online, saved.rev) == (True, 1)
    assert drain(events) == []


async def test_a_board_error_uses_the_command_envelope(client, lan, device, ana):
    lan.boards[HOST].failures["state"] = (500, "internal")

    response = await refresh(client, ana[1])

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "device_error"


async def test_another_board_at_the_address_is_refused(client, lan, device, ana):
    board = lan.boards[HOST]
    board.device_id = "garage-ffffff"
    board.state = garage_state(rev=1, uptime_s=2, boot=BOOT_2)

    response = await refresh(client, ana[1])

    assert response.status_code == 502
    assert (await stored(device.id)).uptime_s == 100


async def test_a_refresh_during_an_update_is_409(client, lan, device, ana):
    updating.claim(device.id)
    try:
        response = await refresh(client, ana[1])
    finally:
        updating.release(device.id)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "update_in_progress"
    assert state_reads(lan.boards[HOST]) == 0


# ---- rate limit ----


@pytest.fixture
def limits_on(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


async def test_board_reads_are_rate_limited_like_commands(client, lan, device, ana, limits_on):
    user, headers = ana
    for _ in range(ratelimit.COMMAND_USER.limit):
        ratelimit.COMMAND_USER.hit(str(user.id))

    response = await refresh(client, headers)

    assert response.status_code == 429
    assert state_reads(lan.boards[HOST]) == 0


async def test_a_reused_read_does_not_count(client, db, lan, device, ana, limits_on):
    user, headers = ana
    for _ in range(ratelimit.COMMAND_USER.limit):
        ratelimit.COMMAND_USER.hit(str(user.id))
    device.state_at = datetime.now(UTC)
    await db.commit()

    response = await refresh(client, headers)

    assert response.status_code == 200
    assert state_reads(lan.boards[HOST]) == 0
