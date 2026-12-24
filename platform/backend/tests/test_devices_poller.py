import asyncio
import logging
from datetime import UTC, datetime

import httpx
import pytest

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.devices import poller, updating
from app.devices.bus import Rebooted, StateChanged, WentOffline, WentOnline, bus
from app.devices.client import DeviceError
from app.devices.crypto import decrypt_token, encrypt_token
from app.devices.models import Device
from app.devices.poller import DevicePoller, Supervisor
from app.devices.state import received, store_state
from tests.fakeboard import BOOT, BOOT_2, FakeBoard, garage_state

HOST = "10.1.3.50"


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
        entities=[],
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


async def reload(db, device) -> Device:
    pk = device.id  # read before expiring: an expired attribute would need a lazy load
    db.expire_all()
    return await db.get(Device, pk)


async def until(condition, within_s=3.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within_s
    while not await condition():
        assert loop.time() < deadline, "condition not met in time"
        await asyncio.sleep(0.01)


# ---- one poll ----


async def test_a_new_rev_is_saved_and_published(db, lan, device, events):
    lan.boards[HOST].state = garage_state(rev=7, uptime_s=120, door="opening")

    delay = await DevicePoller(device.id).poll_once()

    assert delay == get_settings().poll_interval_s
    row = await reload(db, device)
    assert (row.rev, row.uptime_s, row.state["door"]["state"]) == (7, 120, "opening")
    assert row.last_seen_at is not None
    assert drain(events) == [StateChanged(device.id, 7)]


async def test_the_same_rev_refreshes_the_counters_without_an_event(db, lan, device, events):
    p = DevicePoller(device.id)
    await p.poll_once()
    drain(events)
    first_seen = (await reload(db, device)).last_seen_at
    board = lan.boards[HOST]
    board.state = {**board.state, "uptime_s": 103, "light_level": 999}  # level drifts, rev does not

    await p.poll_once()

    row = await reload(db, device)
    assert row.state["light_level"] == 999  # counters and readings move without a new rev
    assert (row.uptime_s, row.last_seen_at > first_seen) == (103, True)
    assert drain(events) == []


async def test_three_failures_make_it_offline_and_one_answer_brings_it_back(
    db, lan, device, events
):
    p = DevicePoller(device.id)
    lan.boards[HOST].unreachable = True

    delays = [await p.poll_once() for _ in range(3)]

    settings = get_settings()
    assert delays == [poller.RETRY_S] * 2 + [settings.poll_offline_interval_s]
    assert (await reload(db, device)).online is False
    assert drain(events) == [WentOffline(device.id)]
    await p.poll_once()
    assert drain(events) == []  # published once

    lan.boards[HOST].unreachable = False
    assert await p.poll_once() == settings.poll_interval_s
    assert (await reload(db, device)).online is True
    assert drain(events) == [WentOnline(device.id), StateChanged(device.id, 1)]


async def test_failures_count_from_the_last_answer(db, lan, device):
    p = DevicePoller(device.id)
    board = lan.boards[HOST]
    for unreachable in (True, True, False, True, True):
        board.unreachable = unreachable
        await p.poll_once()

    assert (await reload(db, device)).online is True


async def test_the_offline_threshold_comes_from_the_settings(db, lan, device, monkeypatch):
    monkeypatch.setenv("POLL_OFFLINE_AFTER", "1")
    get_settings.cache_clear()
    try:
        lan.boards[HOST].unreachable = True
        await DevicePoller(device.id).poll_once()
    finally:
        get_settings.cache_clear()

    assert (await reload(db, device)).online is False


@pytest.mark.parametrize("state", [{"uptime_s": 5}, {"rev": "7"}])
async def test_an_answer_without_a_rev_counts_as_a_failure(db, lan, device, state):
    lan.boards[HOST].state = state
    p = DevicePoller(device.id)

    for _ in range(3):
        await p.poll_once()

    assert (await reload(db, device)).online is False


async def test_a_stored_token_that_no_longer_decrypts_counts_as_a_failure(db, lan, device):
    device.token_encrypted = "not-fernet"
    await db.commit()
    p = DevicePoller(device.id)

    for _ in range(3):
        await p.poll_once()

    assert (await reload(db, device)).online is False


async def test_another_boot_id_is_a_restart_and_info_is_read_again(db, lan, device, events):
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=9, uptime_s=5000)
    await p.poll_once()
    drain(events)
    board.state = garage_state(rev=1, uptime_s=4, boot=BOOT_2)
    board.sw_version = "2.0.7"

    await p.poll_once()

    assert drain(events) == [Rebooted(device.id), StateChanged(device.id, 1)]
    row = await reload(db, device)
    assert (row.sw_version, row.uptime_s, row.rev) == ("2.0.7", 4, 1)


async def test_after_a_restart_nothing_is_saved_until_info_confirms_the_board(
    db, lan, device, events, caplog
):
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=9, uptime_s=5000)
    await p.poll_once()
    board.state = garage_state(rev=1, uptime_s=4, boot=BOOT_2)
    board.raw["info"] = httpx.Response(500, text="busy")

    with caplog.at_level(logging.INFO):
        await p.poll_once()

    assert "Could not re-read /info of device garage-abc123" in caplog.text
    assert (await reload(db, device)).rev == 9  # whose state? not saved yet
    drain(events)
    del board.raw["info"]

    await p.poll_once()  # the restart is seen again, /info answers now

    assert drain(events) == [Rebooted(device.id), StateChanged(device.id, 1)]
    assert (await reload(db, device)).rev == 1


async def test_a_removed_device_ends_its_poller(db, device):
    await db.delete(device)
    await db.commit()

    assert await DevicePoller(device.id).poll_once() is None


async def test_the_poll_loop_survives_an_unexpected_error(monkeypatch, caplog):
    calls = []

    async def poll_once(self):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        return None

    monkeypatch.setattr(DevicePoller, "poll_once", poll_once)
    monkeypatch.setattr(poller, "RESTART_PAUSE_S", 0)

    await DevicePoller(1).run()

    assert len(calls) == 2
    assert "Polling device 1 failed unexpectedly" in caplog.text


async def test_the_loop_waits_the_returned_delay(monkeypatch):
    delays = iter([0.01, None])

    async def poll_once(self):
        return next(delays)

    monkeypatch.setattr(DevicePoller, "poll_once", poll_once)

    await asyncio.wait_for(DevicePoller(1).run(), 1)


# ---- supervisor ----


async def test_the_supervisor_follows_the_registry(db, lan, device, monkeypatch):
    monkeypatch.setenv("POLL_INTERVAL_S", "0.5")
    get_settings.cache_clear()
    sup = Supervisor()
    task = asyncio.create_task(sup.run())
    try:
        await until(lambda: _has(sup, device.id))
        await until(lambda: _rev_saved(db, device))

        await db.delete(device)
        await db.commit()
        sup.notify()
        await until(lambda: _empty(sup))
    finally:
        task.cancel()
        await sup.stop()
        get_settings.cache_clear()


async def _has(sup, pk):
    return pk in sup.tasks


async def _empty(sup):
    return not sup.tasks


async def _rev_saved(db, device):
    return (await reload(db, device)).rev == 1


async def test_a_finished_device_task_is_started_again(db, device):
    sup = Supervisor()
    sup.tasks[device.id] = asyncio.create_task(asyncio.sleep(0))
    await asyncio.sleep(0.01)

    await sup.sync()

    try:
        assert not sup.tasks[device.id].done()
    finally:
        await sup.stop()


async def test_the_supervisor_survives_a_database_error(monkeypatch, caplog):
    sup = Supervisor()
    calls = []

    async def sync():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("db down")

    monkeypatch.setattr(sup, "sync", sync)
    monkeypatch.setattr(poller, "RESYNC_S", 0.01)
    task = asyncio.create_task(sup.run())
    await until(lambda: _calls(calls, 2))
    task.cancel()
    await sup.stop()

    assert "Device supervisor could not read the registry" in caplog.text


async def _calls(calls, n):
    return len(calls) >= n


async def test_start_and_stop_leave_no_task_running(db, device):
    task = poller.start()
    await until(lambda: _has(poller._supervisor, device.id))
    poller.notify()  # running: wakes the supervisor (a resync, nothing changes)
    await asyncio.sleep(0.05)
    device_tasks = list(poller._supervisor.tasks.values())
    assert len(device_tasks) == 1

    await poller.stop(task)

    assert task.done() and all(t.done() for t in device_tasks)
    assert poller._supervisor is None
    poller.notify()  # not running: a no-op


async def test_adding_and_removing_through_the_api_notifies_the_supervisor(
    client, lan, make_user, monkeypatch
):
    from app.core.security import create_access_token
    from app.users.models import Role
    from tests.helpers import auth

    lan.add(HOST)
    admin = await make_user("admin@example.com", role=Role.admin)
    headers = auth(create_access_token(admin.id, "admin"))
    notified = []
    monkeypatch.setattr(poller, "notify", lambda: notified.append(1))

    pk = (
        await client.post(
            "/api/devices", json={"host": HOST, "token": "board-token-1"}, headers=headers
        )
    ).json()["id"]
    await client.delete(f"/api/devices/{pk}", headers=headers)

    assert notified == [1, 1]


async def test_the_first_state_ever_is_not_a_restart(db, lan, device, events):
    await DevicePoller(device.id).poll_once()

    assert drain(events) == [StateChanged(device.id, 1)]
    assert (await reload(db, device)).boot_id == BOOT


async def test_uptime_alone_never_means_a_restart(db, lan, device, events):
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=3, uptime_s=5000)
    await p.poll_once()
    drain(events)
    requests = len(board.requests)
    board.state = garage_state(rev=4, uptime_s=20)

    await p.poll_once()

    assert drain(events) == [StateChanged(device.id, 4)]
    assert len(board.requests) == requests + 1  # /info was not read


async def test_a_repeated_boot_id_is_told_by_the_rev_after_reading_twice(db, lan, device, events):
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=9)
    await p.poll_once()
    drain(events)
    board.requests.clear()
    board.state = garage_state(rev=2)

    await p.poll_once()

    assert [r.url.path.rsplit("/", 1)[1] for r in board.requests] == ["state", "state", "info"]
    assert drain(events) == [Rebooted(device.id), StateChanged(device.id, 2)]


async def test_a_rev_that_went_back_only_once_is_not_a_restart(db, lan, device, events):
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=9)
    await p.poll_once()
    drain(events)
    board.requests.clear()
    answers = [garage_state(rev=2), garage_state(rev=10)]

    async def once_lower(request):
        board.requests.append(request)
        return httpx.Response(200, json=answers.pop(0))

    board.handle = once_lower

    await p.poll_once()

    assert [r.url.path.rsplit("/", 1)[1] for r in board.requests] == ["state", "state"]
    assert drain(events) == [StateChanged(device.id, 10)]


async def test_a_push_handled_before_an_older_read_is_not_a_restart(db, lan, device, events):
    """The board pushes rev 11 just after answering a read with rev 10, and the push wins."""
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=9)
    await p.poll_once()
    row = await reload(db, device)
    row.online = False
    await db.commit()
    drain(events)
    real, board.state = board.answer, garage_state(rev=11)

    async def pushed_meanwhile(request):
        board.requests.append(request)
        if len(board.requests) == 1:
            async with get_sessionmaker()() as other:
                now = datetime.now(UTC)
                await store_state(other, device.id, garage_state(rev=11), now, received())
                await other.commit()
            return httpx.Response(200, json=garage_state(rev=10))
        return real(request)

    board.requests.clear()
    board.handle = pushed_meanwhile

    assert await p.poll_once() == 0  # read again at once
    assert drain(events) == [WentOnline(device.id)]  # it did answer
    row = await reload(db, device)
    assert (row.rev, row.online) == (11, True)
    assert await p.poll_once() == get_settings().poll_interval_s

    assert drain(events) == []
    assert (await reload(db, device)).rev == 11


async def test_an_update_from_an_old_firmware_and_back(db, lan, device, events):
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=9, boot=None)
    await p.poll_once()
    assert drain(events) == [StateChanged(device.id, 9)]
    assert (await reload(db, device)).firmware_outdated

    for boot, version in [(BOOT, "3.0.0"), (None, "2.2.0")]:
        board.state, board.sw_version = garage_state(rev=1, boot=boot), version
        await p.poll_once()

        assert drain(events) == [Rebooted(device.id), StateChanged(device.id, 1)]
        row = await reload(db, device)
        assert (row.boot_id, row.sw_version) == (boot, version)
        assert row.firmware_outdated is (boot is None)


async def test_after_a_restart_the_same_rev_is_still_a_new_state(db, lan, device, events):
    # rev lives in the board's RAM: every boot starts again from 1.
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=1, uptime_s=50, door="open")
    await p.poll_once()
    drain(events)
    board.state = garage_state(rev=1, uptime_s=2, door="closed", boot=BOOT_2)  # door closed by hand

    await p.poll_once()

    assert drain(events) == [Rebooted(device.id), StateChanged(device.id, 1)]
    assert (await reload(db, device)).state["door"]["state"] == "closed"


async def test_another_board_at_the_address_never_takes_this_ones_identity(
    db, lan, device, events, caplog
):
    board = lan.boards[HOST]
    p = DevicePoller(device.id)
    board.state = garage_state(rev=9, uptime_s=5000)
    await p.poll_once()
    drain(events)
    before = await reload(db, device)
    name, state = before.name, before.state
    board.device_id, board.name, board.sw_version = "garage-ffffff", "Shed", "9.9.9"
    board.state = garage_state(rev=1, uptime_s=4, door="open", boot=BOOT_2)

    for _ in range(3):
        await p.poll_once()

    row = await reload(db, device)
    assert (row.device_id, row.name, row.sw_version) == ("garage-abc123", name, "2.0.6")
    assert row.state == state  # the other board's state is not saved either
    assert row.online is False  # counts as failed polls
    assert drain(events) == [WentOffline(device.id)]
    assert "Another device answers at the address of garage-abc123" in caplog.text


async def test_a_device_removed_during_a_poll_ends_quietly(db, lan, device, monkeypatch, caplog):
    from app.devices import poller as module

    real_ask = module._ask

    async def ask_then_remove(snapshot):
        answer = await real_ask(snapshot)
        async with get_sessionmaker()() as other:
            await other.delete(await other.get(Device, snapshot.id))
            await other.commit()
        return answer

    monkeypatch.setattr(module, "_ask", ask_then_remove)

    assert await DevicePoller(device.id).poll_once() is None
    assert "Traceback" not in caplog.text


async def test_a_device_removed_during_a_failed_poll_ends_quietly(db, lan, device, monkeypatch):
    from app.devices import poller as module

    async def fail_then_remove(snapshot):
        async with get_sessionmaker()() as other:
            await other.delete(await other.get(Device, snapshot.id))
            await other.commit()
        raise DeviceError(None, "device_unreachable", "timed out")

    monkeypatch.setattr(module, "_ask", fail_then_remove)

    assert await DevicePoller(device.id).poll_once() is None


# ---- a refused token ----


@pytest.fixture
def board3(lan, device):
    return lan.add(HOST, FakeBoard(firmware3=True))


async def test_a_refused_token_is_marked_and_is_not_offline(db, board3, device, events):
    board3.token = "changed-elsewhere"
    p = DevicePoller(device.id)

    delays = [await p.poll_once() for _ in range(4)]

    row = await reload(db, device)
    assert (row.online, row.token_refused, p.failures) == (True, True, 0)
    assert row.last_seen_at is not None
    assert delays == [get_settings().poll_interval_s] * 4
    assert drain(events) == []

    board3.token = "board-token-1"
    await p.poll_once()
    assert (await reload(db, device)).token_refused is False


async def test_an_offline_board_that_refuses_the_token_is_online_again(db, board3, device, events):
    p = DevicePoller(device.id)
    board3.unreachable = True
    for _ in range(3):
        await p.poll_once()
    drain(events)
    board3.unreachable, board3.token = False, "changed-elsewhere"

    await p.poll_once()

    row = await reload(db, device)
    assert (row.online, row.token_refused) == (True, True)
    assert drain(events) == [WentOnline(device.id)]


async def test_a_token_replaced_while_the_read_waited_marks_nothing(db, board3, device):
    board3.token = "the-new-token"

    async def handle(request):
        response = board3.answer(request)
        if response.status_code == 401:
            async with get_sessionmaker()() as other:
                row = await other.get(Device, device.id)
                row.token_encrypted = encrypt_token("the-new-token")
                await other.commit()
        return response

    board3.handle = handle
    p = DevicePoller(device.id)

    assert await p.poll_once() == poller.RETRY_S

    assert (await reload(db, device)).token_refused is False
    await p.poll_once()
    row = await reload(db, device)
    assert (row.rev, row.token_refused) == (1, False)


async def test_a_refusal_during_a_rotation_says_nothing(db, board3, device):
    board3.token = "not-stored-yet"
    with updating.rotating(device.id):
        delay = await DevicePoller(device.id).poll_once()

    assert delay == get_settings().poll_interval_s
    assert (await reload(db, device)).token_refused is False
    assert not updating.is_rotating(device.id)
    await DevicePoller(device.id).poll_once()
    assert (await reload(db, device)).token_refused is True


async def test_a_refusal_settles_an_unconfirmed_rotation(db, board3, device):
    board3.token = "the-previous-one"
    device.token_previous_encrypted = encrypt_token("the-previous-one")
    await db.commit()
    p = DevicePoller(device.id)

    assert await p.poll_once() == poller.RETRY_S
    await p.poll_once()

    row = await reload(db, device)
    assert (decrypt_token(row.token_encrypted), row.token_previous_encrypted) == (
        "the-previous-one",
        None,
    )
    assert (row.rev, row.token_refused) == (1, False)


async def test_a_board_that_takes_neither_token_is_marked_and_keeps_both(db, board3, device):
    board3.token = "a-third-one"
    device.token_previous_encrypted = encrypt_token("the-previous-one")
    await db.commit()

    await DevicePoller(device.id).poll_once()

    row = await reload(db, device)
    assert row.token_refused is True
    assert row.token_previous_encrypted is not None


async def test_an_update_starting_while_a_token_settles_skips_the_poll(
    db, board3, device, monkeypatch
):
    board3.token = "the-previous-one"
    device.token_previous_encrypted = encrypt_token("the-previous-one")
    await db.commit()
    real = board3.answer

    def claimed_meanwhile(request):
        if request.url.path == "/api/v1/state":
            updating.claim(device.id)
        return real(request)

    monkeypatch.setattr(board3, "answer", claimed_meanwhile)

    delay = await DevicePoller(device.id).poll_once()

    assert delay == get_settings().poll_interval_s
    row = await reload(db, device)
    assert (row.token_refused, row.token_previous_encrypted is None) == (False, False)
