import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, select, text, update

from app.core.config import get_settings
from app.core.db import get_engine, get_sessionmaker
from app.core.scheduler import cleanup
from app.core.security import create_access_token
from app.devices import history
from app.devices.bus import StateChanged, WentOnline, bus
from app.devices.client import DeviceError
from app.devices.crypto import encrypt_token
from app.devices.history import Collector, Entry, collect, parse_log, store_log
from app.devices.models import Device, DeviceBoot, DeviceEvent
from app.devices.state import received, store_state
from app.users.models import Role
from tests.fakeboard import BOOT, BOOT_2, board_log, garage_state, iso
from tests.helpers import auth

HOST = "10.1.3.50"
NOW = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


def entry(t, event="light_on", source="api", reason="none", value=0, **extra):
    return {"t": t, "event": event, "source": source, "reason": reason, "value": value, **extra}


def answer(uptime, *events, boot=BOOT):
    """A `/log` answer with its events numbered (newest first) and without dates."""
    numbered = [
        {"seq": len(events) - i, "at": None, **x} if isinstance(x, dict) else x
        for i, x in enumerate(events)
    ]
    return {"boot_id": boot, "uptime_s": uptime, "events": numbered}


async def store(db, device, uptime, entries, now=None, **kw):
    now = now or NOW
    return await store_log(db, device, board_log(uptime, entries, now, **kw), now)


def e(t, event="light_on", source="api", reason="none", value=0):
    return (t, event, source, reason, value)


@pytest.fixture
async def device(db, lan):
    lan.add(HOST)
    row = Device(
        device_id="garage-abc123",
        type="garage",
        name="Garage",
        host=HOST,
        token_encrypted=encrypt_token("board-token-1"),
        entities=[],
        online=True,
    )
    db.add(row)
    await db.flush()
    db.add(DeviceBoot(device_pk=row.id, board_boot_id=BOOT))
    await db.commit()
    return row


async def stored(_db=None) -> list[DeviceEvent]:
    # A session of its own: expiring the test's session would leave its objects needing lazy loads.
    async with get_sessionmaker()() as fresh:
        return list(await fresh.scalars(select(DeviceEvent).order_by(DeviceEvent.id)))


async def boots(_db=None) -> list[DeviceBoot]:
    async with get_sessionmaker()() as fresh:
        return list(await fresh.scalars(select(DeviceBoot).order_by(DeviceBoot.id)))


async def last_seqs() -> list[int]:
    return [b.last_seq for b in await boots()]


# ---- parsing ----


def test_the_log_is_read_oldest_first_and_bad_entries_are_skipped():
    log = parse_log(
        answer(
            90,
            entry(80, "door_open", at="2026-11-27T11:59:50Z"),
            {"t": 70, "event": "x"},  # missing fields
            entry(60, value=True),  # a boolean is not a number
            "nonsense",
            entry(50, "boot", source="none"),
        )
    )

    assert log.boot_id == BOOT
    assert log.entries == [
        Entry(1, 50, None, "boot", "none", "none", 0),
        Entry(5, 80, NOW - timedelta(seconds=10), "door_open", "api", "none", 0),
    ]


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"boot_id": BOOT, "uptime_s": 9, "events": {}},
        {"uptime_s": 9, "events": []},  # firmware before 3.0.0
        {"boot_id": "x", "uptime_s": 9, "events": []},
    ],
)
def test_an_answer_that_is_not_a_log(bad):
    with pytest.raises(DeviceError):
        parse_log(bad)


def test_a_long_source_is_cut_to_its_column():
    (parsed,) = parse_log(answer(1, entry(1, "e" * 32, "s" * 20, "r" * 32))).entries

    assert parsed[3:6] == ("e" * 32, "s" * 16, "r" * 32)


@pytest.mark.parametrize(
    "bad",
    [
        {"seq": None},
        {"seq": -1},
        {"seq": 2**32},
        {"seq": "4"},
        {"at": "2026-02-30T00:00:00Z"},
        {"at": "2026-11-27T11:59:50"},  # of no zone
        {"at": 1798045200},
    ],
)
def test_an_entry_without_a_number_or_with_a_strange_date_is_skipped(bad):
    log = parse_log(answer(100, entry(90, **bad), entry(0, "boot")))

    assert [x.event for x in log.entries] == ["boot"]


# ---- storing ----


async def test_the_first_read_stores_the_log_with_the_board_s_dates(db, device):
    # Read hours later: the dates are the board's, whatever the time of the read.
    log = board_log(100, [e(0, "boot", "none"), e(40, "door_open")], NOW)

    assert await store_log(db, device, log, NOW + timedelta(hours=5)) == 2

    rows = await stored(db)
    assert [(r.seq, r.t, r.event, r.at) for r in rows] == [
        (1, 0, "boot", NOW - timedelta(seconds=100)),
        (2, 40, "door_open", NOW - timedelta(seconds=60)),
    ]
    (boot,) = await boots(db)
    assert boot.last_seq == 2
    assert {r.boot_id for r in rows} == {boot.id}


async def test_overlapping_reads_store_each_event_once(db, device):
    await store(db, device, 100, [e(0), e(40)])

    later = NOW + timedelta(seconds=30)
    assert await store(db, device, 130, [e(0), e(40), e(120, "light_off")], later) == 1
    assert await store(db, device, 130, [e(0), e(40), e(120, "light_off")], later) == 0

    assert [r.event for r in await stored(db)] == ["light_on", "light_on", "light_off"]
    assert await last_seqs() == [3]


async def test_two_reads_at_once_store_each_event_once(db, device):
    async def read():
        async with get_sessionmaker()() as session:
            return await store(session, device, 100, [e(0), e(40)])

    assert sorted(await asyncio.gather(read(), read())) == [0, 2]
    assert len(await stored()) == 2


async def test_a_burst_of_identical_events_is_stored_whole(db, device):
    burst = [e(7, "light_on" if i % 2 == 0 else "light_off") for i in range(100)]

    for end in (30, 64, 100):  # the log always holds the last 64
        first = max(0, end - 64)
        await store(db, device, 10, burst[first:end], first=first + 1)

    assert [r.event for r in await stored()] == [x[1] for x in burst]


async def test_events_lost_between_two_reads_are_logged(db, device, caplog):
    await store(db, device, 100, [e(1)])
    assert "logged more than" not in caplog.text

    await store(db, device, 300, [e(200 + i) for i in range(64)], first=10)

    assert len(await stored(db)) == 65
    assert "Device garage-abc123 logged more than 64 events between two reads" in caplog.text


async def test_a_board_up_for_long_before_its_first_read_lost_nothing(db, device, caplog):
    await store(db, device, 9000, [e(8000), e(8001)], first=500)

    assert len(await stored(db)) == 2
    assert "logged more than" not in caplog.text


async def test_a_restart_starts_the_numbers_again(db, device):
    await store(db, device, 100, [e(0, "boot", "none"), e(40)])
    db.add(DeviceBoot(device_pk=device.id, board_boot_id=BOOT_2))
    await db.commit()

    later = NOW + timedelta(seconds=30)
    await store(db, device, 5, [e(0, "boot", "none")], later, boot=BOOT_2)
    # The log of the previous boot, read before the restart, comes last.
    await store(db, device, 110, [e(0, "boot", "none"), e(40), e(105, "light_off")])

    first, second = await boots(db)
    assert [(r.event, r.boot_id, r.seq) for r in await stored(db)] == [
        ("boot", first.id, 1),
        ("light_on", first.id, 2),
        ("boot", second.id, 1),
        ("light_off", first.id, 3),
    ]


async def test_a_repeated_boot_id_belongs_to_its_newest_boot(db, device):
    await store(db, device, 100, [e(0, "boot", "none"), e(40)])
    db.add(DeviceBoot(device_pk=device.id, board_boot_id=BOOT))
    await db.commit()

    assert await store(db, device, 5, [e(0, "boot", "none")], NOW + timedelta(hours=1)) == 1

    assert await last_seqs() == [2, 1]


async def test_the_log_of_a_boot_not_stored_yet_waits_for_the_poller(db, device, monkeypatch):
    woken = []
    monkeypatch.setattr("app.devices.poller.wake", woken.append)
    log = [e(0, "boot", "none")]

    async with get_sessionmaker()() as other:
        assert await store(other, device, 5, log, boot=BOOT_2) == 0

    assert (woken, await stored(), len(await boots())) == ([device.id], [], 1)
    async with get_sessionmaker()() as other:
        state = garage_state(boot=BOOT_2)
        await store_state(other, device.id, state, NOW, received(), new_boot=True)
        await other.commit()
    assert await store(db, device, 5, log, boot=BOOT_2) == 1


async def test_an_entry_without_a_date_is_stored_by_a_later_read(db, device):
    dated = board_log(100, [e(0, "boot", "none"), e(40), e(50, "light_off")], NOW)
    undated = board_log(100, [e(0, "boot", "none"), e(40), e(50, "light_off")], NOW)
    undated.entries[1] = undated.entries[1]._replace(at=None)

    assert await store_log(db, device, undated, NOW) == 1  # stops there, to keep the order
    assert await last_seqs() == [1]
    assert await store_log(db, device, dated, NOW) == 2

    assert [r.seq for r in await stored()] == [1, 2, 3]


async def test_a_state_and_a_log_stored_at_once_do_not_block_each_other(db, device):
    async def write(state):
        await store_state(db, device.id, state, NOW, received())

    async def write_log():
        async with get_sessionmaker()() as other:
            return await store(other, device, 100, [e(0), e(1)])

    await write(garage_state(rev=1))
    await db.commit()
    # This state holds the device and will write its boot when it commits; the log needs both too.
    await write({**garage_state(rev=2), "booted_at": "2026-11-27T11:00:00Z"})
    log = asyncio.create_task(write_log())
    await asyncio.sleep(0.2)
    assert not log.done()

    await db.commit()

    assert await log == 2


# ---- collector ----


async def test_collect_reads_the_board_log(db, lan, device):
    board = lan.boards[HOST]
    board.state = garage_state(uptime_s=30)
    board.log = [entry(20, "door_opening"), entry(0, "boot", source="none")]

    assert await collect(device.id) == 2
    assert await collect(device.id) == 0
    assert [r.event for r in await stored(db)] == ["boot", "door_opening"]


async def test_a_night_without_the_platform_keeps_its_dates(db, lan, device):
    """An event at 03:00 read at 08:00, from a board whose clock lost 28 s of uptime meanwhile."""
    board, at = lan.boards[HOST], datetime.now(UTC).replace(microsecond=0) - timedelta(hours=5)
    board.state = garage_state(uptime_s=5 * 3600 - 28)
    board.log = [entry(10, "door_opening", source="button", at=iso(at))]

    assert await collect(device.id) == 1

    assert [r.at for r in await stored()] == [at]


async def test_an_old_firmware_is_not_asked_for_its_log(db, lan, device):
    device.state = garage_state(boot=None)
    await db.commit()

    assert await collect(device.id) is None

    assert lan.boards[HOST].requests == []


async def test_collect_skips_a_board_that_does_not_answer(db, lan, device):
    lan.boards[HOST].unreachable = True

    assert await collect(device.id) is None
    assert await stored(db) == []


async def test_collect_skips_a_removed_device(db, device, monkeypatch):
    assert await collect(999) is None

    async def remove(pk):
        from app.core.db import get_sessionmaker

        async with get_sessionmaker()() as other:
            await other.delete(await other.get(Device, pk))
            await other.commit()

    original = history.client_for

    def client_then_remove(snapshot):
        client = original(snapshot)
        real_log = client.log

        async def log():
            answer = await real_log()
            await remove(snapshot.id)
            return answer

        client.log = log
        return client

    monkeypatch.setattr(history, "client_for", client_then_remove)

    assert await collect(device.id) is None


async def test_the_collector_reads_on_a_state_change(db, lan, device):
    collector = Collector()
    collector.last_read[device.id] = asyncio.get_running_loop().time()  # not due by time
    lan.boards[HOST].log = [entry(5, "light_on")]
    try:
        bus.publish(WentOnline(device.id))  # not a reason to read
        await collector.step(0.01)
        assert await stored(db) == []

        bus.publish(StateChanged(device.id, 2))
        await collector.step(0.5)
        assert [r.event for r in await stored(db)] == ["light_on"]
    finally:
        collector.close()


async def test_online_devices_are_read_at_least_every_interval(db, lan, device):
    other = Device(
        device_id="garage-000002", type="garage", name="Off", host="10.1.3.99", online=False
    )
    db.add(other)
    await db.commit()
    collector = Collector()
    try:
        assert await collector.due() == [device.id]  # never read; the offline one is not due
        await collector.step(0.01)
        assert await collector.due() == []
        collector.last_read[device.id] -= get_settings().log_read_every_s
        assert await collector.due() == [device.id]
    finally:
        collector.close()


async def test_the_collector_survives_an_error(monkeypatch, caplog):
    collector = Collector()
    calls = []

    async def step(wait_s):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        raise asyncio.CancelledError

    monkeypatch.setattr(collector, "step", step)
    monkeypatch.setattr(asyncio, "sleep", _no_sleep)
    try:
        with pytest.raises(asyncio.CancelledError):
            await collector.run()
    finally:
        collector.close()

    assert len(calls) == 2
    assert "Event history collection failed" in caplog.text


_real_sleep = asyncio.sleep


async def _no_sleep(_):
    await _real_sleep(0)


async def test_start_and_stop_subscribe_and_unsubscribe():
    task = history.start()
    collector = history._collector
    assert collector.queue in bus._queues

    await history.stop(task)

    assert task.done()
    assert collector.queue not in bus._queues
    assert history._collector is None


# ---- retention ----


async def test_old_events_and_the_boots_they_leave_empty_are_deleted(db, device):
    now = datetime.now(UTC)
    first = (await boots(db))[0]
    await store(db, device, 10, [e(1, "boot", "none")], now)
    db.add(DeviceBoot(device_pk=device.id, board_boot_id=BOOT_2))
    # A latest boot whose events all expired is kept: the next read continues it.
    lone = Device(device_id="garage-000009", type="garage", name="Lone", host="10.1.3.9")
    db.add(lone)
    await db.flush()
    db.add(DeviceBoot(device_pk=lone.id, board_boot_id=BOOT))
    await db.commit()
    await store(db, device, 10, [e(1, "boot", "none")], now, boot=BOOT_2)
    await store(db, lone, 10, [e(1)], now)
    old = now - timedelta(days=400)
    for boot_id in (first.id, first.id + 2):
        await db.execute(update(DeviceEvent).where(DeviceEvent.boot_id == boot_id).values(at=old))
    await db.commit()

    await cleanup(db)

    assert [r.boot_id for r in await stored(db)] == [first.id + 1]
    assert [b.id for b in await boots(db)] == [first.id + 1, first.id + 2]
    assert await store(db, lone, 20, [e(1), e(15, "light_off")], now) == 1


async def test_retention_follows_the_setting(db, device, monkeypatch):
    await store(db, device, 10, [e(1)], datetime.now(UTC) - timedelta(days=3))
    monkeypatch.setenv("EVENT_RETENTION_DAYS", "2")
    get_settings.cache_clear()
    try:
        await cleanup(db)
    finally:
        get_settings.cache_clear()

    assert await stored(db) == []


# ---- API ----


@pytest.fixture
async def as_user(make_user):
    user = await make_user("ana@example.com", role=Role.user, first_name="Ana", last_name="Pérez")
    return auth(create_access_token(user.id, "user")), user


@pytest.fixture
async def history_rows(db, device):
    other = Device(device_id="garage-000002", type="garage", name="Shed", host="10.1.3.99")
    db.add(other)
    await db.flush()
    db.add(DeviceBoot(device_pk=other.id, board_boot_id=BOOT))
    await db.commit()
    await store(db, device, 100, [e(0, "boot", "none"), e(50, "door_open"), e(90)])
    await store(db, other, 100, [e(60, "door_closed")])
    return device, other


async def test_the_history_needs_a_role(client, make_user, device):
    assert (await client.get("/api/events")).status_code == 401
    assert (await client.get(f"/api/devices/{device.id}/events")).status_code == 401
    none = await make_user("none@example.com", role=Role.none)
    headers = auth(create_access_token(none.id, "none"))
    assert (await client.get("/api/events", headers=headers)).status_code == 403
    assert (
        await client.get(f"/api/devices/{device.id}/events", headers=headers)
    ).status_code == 403


async def test_all_events_newest_first_with_their_device(client, as_user, history_rows):
    headers, _ = as_user

    page = (await client.get("/api/events", headers=headers)).json()

    assert (page["total"], page["page"], page["size"]) == (4, 1, 50)
    assert [(i["event"], i["device"]["name"]) for i in page["items"]] == [
        ("light_on", "Garage"),
        ("door_closed", "Shed"),
        ("door_open", "Garage"),
        ("boot", "Garage"),
    ]
    first = page["items"][0]
    assert first["at"] == "2026-11-27T11:59:50Z"
    assert (first["source"], first["reason"], first["value"], first["user"]) == (
        "api",
        "none",
        0,
        None,
    )


async def test_one_device_s_events(client, as_user, history_rows):
    headers, _ = as_user
    _, other = history_rows

    page = (await client.get(f"/api/devices/{other.id}/events", headers=headers)).json()

    assert [i["event"] for i in page["items"]] == ["door_closed"]


async def test_filters(client, as_user, history_rows):
    headers, _ = as_user
    device, _ = history_rows

    def events(query):
        return client.get(f"/api/events?{query}", headers=headers)

    by_device = (await events(f"device={device.id}")).json()
    assert by_device["total"] == 3
    by_type = (await events("event=door_open&event=door_closed")).json()
    assert {i["event"] for i in by_type["items"]} == {"door_open", "door_closed"}
    window = (await events("from=2026-11-27T11:58:30Z&to=2026-11-27T11:59:50Z")).json()
    assert [i["event"] for i in window["items"]] == ["door_closed", "door_open"]  # to is exclusive
    paged = (await events("size=2&page=2")).json()
    assert [i["event"] for i in paged["items"]] == ["door_open", "boot"]


async def test_the_user_who_caused_an_event_is_named(client, db, as_user, history_rows):
    headers, user = as_user
    row = (await stored())[1]
    await db.execute(update(DeviceEvent).where(DeviceEvent.id == row.id).values(user_id=user.id))
    await db.commit()

    items = (await client.get("/api/events", headers=headers)).json()["items"]

    assert [i["user"] for i in items if i["user"]] == [{"id": user.id, "name": "Ana Pérez"}]


async def test_a_user_without_a_name_is_shown_without_one(
    client, db, make_user, as_user, history_rows
):
    headers, _ = as_user
    nameless = await make_user("x@example.com", role=Role.user)
    row = (await stored())[0]
    await db.execute(
        update(DeviceEvent).where(DeviceEvent.id == row.id).values(user_id=nameless.id)
    )
    await db.commit()

    items = (await client.get("/api/events", headers=headers)).json()["items"]

    assert {"id": nameless.id, "name": None} in [i["user"] for i in items]
    assert "x@example.com" not in str(items)


@pytest.mark.parametrize(
    "query",
    [
        "from=2026-11-27T10:00:00",
        "to=yesterday",
        "event=Door",
        "event=" + "a" * 33,
        "size=101",
        "device=0",
    ],
)
async def test_invalid_filters(client, as_user, query):
    headers, _ = as_user

    assert (await client.get(f"/api/events?{query}", headers=headers)).status_code == 422


async def test_events_of_an_unknown_device(client, as_user):
    headers, _ = as_user

    response = await client.get("/api/devices/999/events", headers=headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "device_not_found"


async def test_events_go_with_their_device(client, db, as_user, history_rows):
    _, other = history_rows

    await db.delete(await db.get(Device, other.id))
    await db.commit()

    assert len(await stored(db)) == 3
    assert (await db.scalar(select(func.count()).select_from(DeviceBoot))) == 1


# ---- values out of range ----


@pytest.mark.parametrize(
    "bad",
    [
        entry(-5),  # before its own boot
        entry(10, value=-1),
        entry(10, value=2**32),
        entry(2**31),
        entry(10**12),
    ],
)
def test_entries_out_of_range_are_skipped(bad):
    log = parse_log(answer(100, entry(90, "light_off"), bad, entry(0, "boot")))

    assert [(x.seq, x.event) for x in log.entries] == [(1, "boot"), (3, "light_off")]


def test_the_largest_values_a_board_sends_fit():
    top = entry(2**31 - 1, value=2**32 - 1, seq=2**32 - 1)

    (parsed,) = parse_log(answer(2**31 - 1, top)).entries

    assert (parsed.seq, parsed.t, parsed.value) == (2**32 - 1, 2**31 - 1, 2**32 - 1)


def test_an_event_from_before_the_uptime_fell_behind_is_kept():
    log = parse_log(answer(40, entry(95, "door_opening"), entry(0, "boot")))

    assert [(x.seq, x.t, x.event) for x in log.entries] == [
        (1, 0, "boot"),
        (2, 95, "door_opening"),
    ]


async def test_one_bad_entry_does_not_stop_the_history(db, lan, device):
    board = lan.boards[HOST]
    board.state = garage_state(uptime_s=30)
    board.log = [entry(20, value=2**63), entry(10, "door_open"), entry(0, "boot", source="none")]

    assert await collect(device.id) == 2
    board.log = [entry(25, "light_on"), *board.log]
    assert await collect(device.id) == 1
    assert [r.event for r in await stored()] == ["boot", "door_open", "light_on"]


async def test_a_board_up_for_longer_than_the_retention_gets_nothing_back(db, device, monkeypatch):
    monkeypatch.setenv("EVENT_RETENTION_DAYS", "1")
    get_settings.cache_clear()
    try:
        now, three_days = datetime.now(UTC), 3 * 86_400
        assert await store(db, device, three_days, [e(0, "boot", "none")], now) == 0
        assert await last_seqs() == [1]  # not stored, and yet not to be looked at again
        entries = [e(0, "boot", "none"), e(three_days - 60, "light_on")]
        assert await store(db, device, three_days, entries, now) == 1
        assert await last_seqs() == [2]  # the boot entry is past the retention, and dealt with
        await cleanup(db)
        assert await store(db, device, three_days, entries, now) == 0
    finally:
        get_settings.cache_clear()

    assert [r.event for r in await stored()] == ["light_on"]


# ---- texts the database cannot hold ----


@pytest.mark.parametrize(
    "bad",
    [
        entry(10, "door\x00open"),
        entry(10, source="\ud800"),
        entry(10, reason="Sensor"),
        entry(10, "door opening"),
        entry(10, ""),
        entry(10, "e" * 33),
    ],
)
def test_entries_whose_names_are_not_identifiers_are_skipped(bad):
    log = parse_log(answer(100, bad, entry(0, "boot")))

    assert [x.event for x in log.entries] == ["boot"]


@pytest.mark.parametrize("bad", ["\\u0000", "\\ud800"])
async def test_one_entry_with_an_unstorable_text_does_not_stop_the_history(db, lan, device, bad):
    import httpx

    board = lan.boards[HOST]
    body = (
        '{"boot_id": "0000000a", "uptime_s": 30, "events": [{"seq": 2, "t": 20, "at": null,'
        ' "event": "door' + bad + '", "source": "api", "reason": "none", "value": 0},'
        ' {"seq": 1, "t": 0, "at": "2026-12-24T00:00:00Z", "event": "boot", "source": "none",'
        ' "reason": "none", "value": 0}]}'
    )
    board.raw["log"] = httpx.Response(
        200, content=body.encode(), headers={"Content-Type": "application/json"}
    )

    assert await collect(device.id) == 1
    assert [r.event for r in await stored()] == ["boot"]


async def test_one_device_failing_does_not_stop_the_others(db, lan, device, monkeypatch, caplog):
    other = Device(
        device_id="garage-000002", type="garage", name="Shed", host="10.1.3.99", online=True
    )
    db.add(other)
    await db.commit()
    real_collect = history.collect
    read = []

    async def collect_or_fail(pk):
        read.append(pk)
        if pk == device.id:
            raise RuntimeError("boom")
        return await real_collect(pk)

    monkeypatch.setattr(history, "collect", collect_or_fail)
    collector = Collector()
    try:
        await collector.step(0.01)
    finally:
        collector.close()

    assert sorted(read) == sorted([device.id, other.id])
    assert f"Reading the log of device {device.id} failed" in caplog.text


# ---- migration ----


async def test_the_history_survives_going_back_to_1_2_and_up_again():
    async def run(statement):
        async with get_engine().begin() as conn:
            return await conn.execute(text(statement))

    config = Config("alembic.ini")
    await asyncio.to_thread(command.downgrade, config, "c41f6a8d2e57")  # the head of 1.2.x
    try:
        await run(
            "INSERT INTO devices (id, device_id, type, name, model, host, sw_version, modem_fw,"
            " mode, reset_reason, mac, entities, online) VALUES"
            " (1, 'garage-000001', 'garage', 'A', '', 'h1', '', '', '', '', '', '[]', true)"
        )
        await run(
            "INSERT INTO device_boots (id, device_pk, started_at, last_uptime_s, last_read_at)"
            " VALUES (1, 1, '2026-12-01T10:00:00Z', 50, '2026-12-01T10:00:50Z')"
        )
        await run(
            "INSERT INTO device_events (device_pk, boot_id, t, at, event, source, reason, value)"
            " VALUES (1, 1, 5, '2026-12-01T10:00:05Z', 'boot', 'none', 'none', 0)"
        )
        await asyncio.to_thread(command.upgrade, config, "head")
        await run(
            "INSERT INTO device_boots (id, device_pk, board_boot_id, last_seq)"
            " VALUES (2, 1, '0000000a', 7)"
        )
        await asyncio.to_thread(command.downgrade, config, "c41f6a8d2e57")
        old = (
            await run(
                "SELECT id, started_at < now() - interval '1 day', last_uptime_s,"
                " last_read_at > now() - interval '1 minute' FROM device_boots ORDER BY id"
            )
        ).all()
    finally:
        await asyncio.to_thread(command.upgrade, config, "head")

    # An uptime above any board's: 1.2 opens a new boot instead of going on with one of these.
    assert old == [(1, True, 2**31 - 1, True), (2, False, 2**31 - 1, True)]
    (event,) = await stored()
    assert (event.event, event.seq, event.at) == (
        "boot",
        None,
        datetime(2026, 12, 1, 10, 0, 5, tzinfo=UTC),
    )
    assert [(b.id, b.board_boot_id, b.last_seq) for b in await boots()] == [
        (1, None, 0),
        (2, None, 0),
    ]
