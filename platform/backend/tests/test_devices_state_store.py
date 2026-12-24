"""The one conditional write of a board's state (app/devices/state.py) and its callers."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text

from app.core.db import get_engine, get_sessionmaker
from app.core.security import create_access_token
from app.devices.bus import Rebooted, StateChanged, WentOnline
from app.devices.crypto import encrypt_token
from app.devices.models import Device, DeviceBoot
from app.devices.poller import Answer, _answered
from app.devices.state import LATE, SUSPECT, Stored, boot_id, received, store_state
from app.users.models import Role
from tests.fakeboard import BOOT, BOOT_2, ENTITIES, FakeBoard, garage_state
from tests.helpers import auth

HOST = "10.1.3.50"
T0 = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
async def device(db, lan):
    lan.add(HOST)
    row = Device(
        device_id="garage-abc123",
        type="garage",
        name="Garage",
        host=HOST,
        token_encrypted=encrypt_token("board-token-1"),
        entities=ENTITIES,
        state=garage_state(rev=5, uptime_s=1000, door="open"),
        rev=5,
        boot_id=BOOT,
        uptime_s=1000,
        state_at=T0,
        last_seen_at=T0,
        online=True,
    )
    db.add(row)
    await db.commit()
    return row


@pytest.fixture
async def ana(make_user):
    user = await make_user("ana@example.com", role=Role.user, first_name="Ana")
    return user, auth(create_access_token(user.id, "user"))


async def write(pk, state, read_at, *, number=None, new_boot=False) -> Stored | None:
    """store_state in its own session and transaction, as each caller does."""
    async with get_sessionmaker()() as db:
        stored = await store_state(db, pk, state, read_at, number or received(), new_boot=new_boot)
        await db.commit()
    return stored


async def stored(pk) -> Device:
    async with get_sessionmaker()() as fresh:
        return await fresh.get(Device, pk)


# ---- rev ----


async def test_an_answer_that_arrived_before_the_stored_one_is_dropped(device):
    first, second = received(), received()
    later = T0 + timedelta(seconds=10)
    await write(device.id, garage_state(rev=7, uptime_s=1010, door="closing"), later, number=second)

    # Handled last, whatever it says: also a restart that somebody confirmed.
    for state, new_boot in [
        (garage_state(rev=6), False),
        (garage_state(rev=9), False),
        (garage_state(rev=1, boot=BOOT_2), True),
    ]:
        at = later + timedelta(seconds=1)
        assert await write(device.id, state, at, number=first, new_boot=new_boot) == LATE

    row = await stored(device.id)
    assert (row.rev, row.boot_id, row.state["door"]["state"]) == (7, BOOT, "closing")
    assert (row.state_at, row.last_seen_at) == (later, later + timedelta(seconds=1))


async def test_the_same_rev_is_stored_so_counters_move(device):
    later = T0 + timedelta(seconds=2)

    result = await write(device.id, garage_state(rev=5, uptime_s=1002, door="open"), later)

    assert result == Stored(accepted=True, changed_rev=False, restarted=False)
    row = await stored(device.id)
    assert (row.uptime_s, row.state_at, row.last_seen_at) == (1002, later, later)


async def test_a_newer_rev_is_stored(device):
    later = T0 + timedelta(seconds=2)

    result = await write(device.id, garage_state(rev=6, uptime_s=1002, door="closing"), later)

    assert result == Stored(accepted=True, changed_rev=True, restarted=False)
    row = await stored(device.id)
    assert (row.rev, row.state["door"]["state"], row.state_at) == (6, "closing", later)


async def test_the_first_state_of_a_device_is_stored(db, device):
    device.rev = device.state = device.boot_id = device.uptime_s = device.state_at = None
    await db.commit()

    result = await write(device.id, garage_state(rev=1, uptime_s=10), T0)

    assert result == Stored(accepted=True, changed_rev=True, restarted=False)


async def test_last_seen_never_goes_back(device):
    await write(device.id, garage_state(rev=4), T0 - timedelta(seconds=5))

    assert (await stored(device.id)).last_seen_at == T0


async def test_a_removed_device_stores_nothing(db, device):
    pk = device.id
    await db.delete(device)
    await db.commit()

    assert await write(pk, garage_state(rev=9), T0) is None


async def test_an_invalid_uptime_is_stored_as_unknown(device):
    await write(device.id, {**garage_state(rev=6), "uptime_s": -1}, T0 + timedelta(seconds=1))

    assert (await stored(device.id)).uptime_s is None


# ---- restarts ----


@pytest.mark.parametrize(
    "state",
    [
        garage_state(rev=1, uptime_s=3, boot=BOOT_2),
        garage_state(rev=9, uptime_s=2000, boot=BOOT_2),  # it ran for longer than before
        garage_state(rev=4, uptime_s=1001),  # the same boot_id, but rev went back
        garage_state(rev=1, uptime_s=3, boot=None),  # back to an old firmware
    ],
)
async def test_another_run_is_stored_only_once_confirmed(device, state):
    later = T0 + timedelta(seconds=30)

    assert await write(device.id, state, later) == SUSPECT

    row = await stored(device.id)
    assert (row.rev, row.boot_id, row.uptime_s, row.state_at) == (5, BOOT, 1000, T0)
    assert row.last_seen_at == later

    confirmed = await write(device.id, state, later, new_boot=True)

    assert confirmed == Stored(accepted=True, changed_rev=True, restarted=True)
    row = await stored(device.id)
    assert (row.rev, row.boot_id) == (state["rev"], state.get("boot_id"))
    assert (row.uptime_s, row.state_at) == (state["uptime_s"], later)
    assert row.firmware_outdated is ("boot_id" not in state)


async def test_two_writers_of_one_restart_make_one_restart(device):
    results = await asyncio.gather(
        *(
            write(device.id, garage_state(rev=1, uptime_s=3, boot=BOOT_2), T0, new_boot=True)
            for _ in range(2)
        )
    )

    assert sorted(r.restarted for r in results) == [False, True]


async def test_after_the_platform_restarts_the_board_still_tells_what_is_old(device, monkeypatch):
    monkeypatch.setattr("app.devices.state._last_stored", {})  # nothing is remembered

    assert await write(device.id, garage_state(rev=4), T0) == SUSPECT  # not taken for a new one
    assert await write(device.id, garage_state(rev=1, boot=BOOT_2), T0) == SUSPECT
    assert (await write(device.id, garage_state(rev=5), T0)).accepted


async def test_a_night_with_a_slow_clock_and_no_reads_keeps_storing(device):
    """2026-12-23: 7 h without a read, by a board whose clock loses 0.11 %. Its uptime ended 28 s
    short, was taken for a restart, and nothing was stored any more."""
    night = timedelta(hours=7)
    uptime = 1000 + int(night.total_seconds() * (1 - 0.0011))

    for i in range(3):
        read_at = T0 + night + timedelta(seconds=60 * i)
        state = garage_state(rev=5 + i, uptime_s=uptime + 60 * i)
        result = await write(device.id, state, read_at)
        assert (result.accepted, result.restarted) == (True, False)

    assert (await stored(device.id)).state_at == read_at


async def test_an_uptime_that_falls_behind_is_not_a_restart(device):
    result = await write(device.id, garage_state(rev=5, uptime_s=900), T0 + timedelta(seconds=60))

    assert result == Stored(accepted=True, changed_rev=False, restarted=False)


# ---- the boots ----


async def boots() -> list[tuple]:
    async with get_sessionmaker()() as fresh:
        rows = await fresh.scalars(select(DeviceBoot).order_by(DeviceBoot.id))
        return [(b.board_boot_id, b.started_at, b.last_seq) for b in rows]


def dated(state, booted_at):
    return {**state, "booted_at": booted_at}


async def test_a_new_run_has_its_boot_also_with_a_repeated_id(device):
    await write(device.id, garage_state(rev=1, boot=BOOT_2), T0)  # suspect: none
    assert await boots() == []

    for rev in (5, 6):  # the current run, from before the boots were kept: one, once
        await write(device.id, garage_state(rev=rev), T0)
    assert await boots() == [(BOOT, None, 0)]

    for rev in (2, 1):  # the second: the same id, but rev went back
        await write(device.id, garage_state(rev=rev, boot=BOOT_2), T0, new_boot=True)
    assert [b[0] for b in await boots()] == [BOOT, BOOT_2, BOOT_2]


async def test_the_first_state_ever_has_its_boot(db, device):
    device.rev = device.state = device.boot_id = None
    await db.commit()

    await write(device.id, dated(garage_state(), "2026-12-15T11:00:00Z"), T0)

    assert await boots() == [(BOOT, datetime(2026, 12, 15, 11, 0, tzinfo=UTC), 0)]


async def test_the_start_of_a_boot_is_filled_in_once(device):
    for booted_at in (None, "yesterday", "2026-02-30T00:00:00Z"):
        await write(device.id, dated(garage_state(rev=5), booted_at), T0)
        assert await boots() == [(BOOT, None, 0)]
    for booted_at in ("2026-12-15T11:00:00Z", "2026-12-15T11:00:07Z"):
        await write(device.id, dated(garage_state(rev=5), booted_at), T0)
        assert await boots() == [(BOOT, datetime(2026, 12, 15, 11, 0, tzinfo=UTC), 0)]


async def test_an_old_firmware_has_no_boots(db, device):
    device.state, device.boot_id = garage_state(rev=5, boot=None), None
    await db.commit()

    await write(device.id, garage_state(rev=6, boot=None), T0)

    assert await boots() == []


# ---- firmware before 3.0.0 ----


async def test_an_old_firmware_is_stored_as_it_comes(db, device):
    device.state, device.boot_id = garage_state(rev=5, boot=None), None
    await db.commit()
    assert device.firmware_outdated

    result = await write(device.id, garage_state(rev=2, uptime_s=3, boot=None), T0)

    assert result == Stored(accepted=True, changed_rev=True, restarted=False)
    # ... and the update to 3.0.0 is a restart.
    new = garage_state(rev=1, uptime_s=3)
    assert await write(device.id, new, T0) == SUSPECT
    assert (await write(device.id, new, T0, new_boot=True)).restarted
    row = await stored(device.id)
    assert (row.boot_id, row.firmware_outdated) == (BOOT, False)


@pytest.mark.parametrize("value", [None, 7, "", "0000000", "0000000A", "0000000a\n", "0000000aa"])
def test_only_a_boot_id_of_the_boards_counts(value):
    assert boot_id({"boot_id": value}) is None
    assert boot_id({"boot_id": BOOT}) == BOOT


# ---- a newer state stored while a command waits for its board ----


async def test_a_push_during_a_command_is_not_overwritten(client, lan, device, ana):
    _, headers = ana
    board = lan.boards[HOST]
    board.state = garage_state(rev=5, uptime_s=1000, door="closed")
    board.delay_s = 0.3
    push = garage_state(rev=8, uptime_s=1300, door="opening")

    async def push_meanwhile():
        await asyncio.sleep(0.1)  # the command is waiting for the board
        await write(device.id, push, datetime.now(UTC))

    response, _ = await asyncio.gather(
        client.post(f"/api/devices/{device.id}/entities/light/on", headers=headers),
        push_meanwhile(),
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["state"]["rev"], body["state_age_s"]) == (8, 0)  # the newer state, kept
    row = await stored(device.id)
    assert (row.rev, row.uptime_s, row.state["door"]["state"]) == (8, 1300, "opening")


# ---- events ----


async def test_events_only_for_what_really_changed(db, device):
    async def answered(state, *, number=None, new_boot=False):
        async with get_sessionmaker()() as session:
            info = FakeBoard(sw_version="2.0.7").info() if new_boot else None
            answer = Answer(state, T0, number or received(), new_boot, info)
            _, events, _ = await _answered(session, device.id, answer)
            await session.commit()
        return events

    early = received()
    assert await answered(garage_state(rev=5, uptime_s=1001)) == []  # same rev: stored, quiet
    assert await answered(garage_state(rev=6, uptime_s=1002)) == [StateChanged(device.id, 6)]
    assert await answered(garage_state(rev=5), number=early) == []  # late: nothing
    assert await answered(garage_state(rev=1, boot=BOOT_2)) == []  # not confirmed: nothing
    late = received()
    assert await answered(garage_state(rev=1, boot=BOOT_2), new_boot=True) == [
        Rebooted(device.id),
        StateChanged(device.id, 1),
    ]
    # A second detection of that restart (an older read stored late): no second Rebooted.
    assert await answered(garage_state(rev=1, boot=BOOT_2), number=late, new_boot=True) == []
    assert (await stored(device.id)).sw_version == "2.0.7"


async def test_an_offline_device_comes_back_even_with_an_older_answer(db, device):
    device.online = False
    await db.commit()

    async with get_sessionmaker()() as session:
        row, events, _ = await _answered(
            session, device.id, Answer(garage_state(rev=4), T0, received(), False, None)
        )
        await session.commit()

    assert events == [WentOnline(device.id)]
    assert row.online


async def test_answered_for_a_removed_device(db, device):
    pk = device.id
    await db.delete(device)
    await db.commit()

    async with get_sessionmaker()() as session:
        answer = Answer(garage_state(), T0, received(), False, None)
        assert await _answered(session, pk, answer) == (None, [], None)


# ---- state_age_s ----


async def test_device_out_has_the_age_of_its_state(client, db, device, ana):
    _, headers = ana
    device.state_at = datetime.now(UTC) - timedelta(seconds=10)
    await db.commit()

    body = (await client.get(f"/api/devices/{device.id}", headers=headers)).json()

    assert 10 <= body["state_age_s"] < 15


async def test_a_device_without_a_state_has_no_age(client, db, device, ana):
    _, headers = ana
    device.state_at = None
    await db.commit()

    body = (await client.get(f"/api/devices/{device.id}", headers=headers)).json()

    assert body["state_age_s"] is None


# ---- migration ----


async def test_the_migration_fills_state_at_from_last_seen():
    config = Config("alembic.ini")
    await asyncio.to_thread(command.downgrade, config, "1804c5f3d8b8")
    try:
        async with get_engine().begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO devices (device_id, type, name, model, host, sw_version,"
                    " modem_fw, mode, reset_reason, mac, entities, state, rev, online,"
                    " last_seen_at) VALUES"
                    " ('garage-000001', 'garage', 'A', '', 'h1', '', '', '', '', '', '[]',"
                    "  '{\"rev\": 1}', 1, true, '2026-12-01T10:00:00Z'),"
                    " ('garage-000002', 'garage', 'B', '', 'h2', '', '', '', '', '', '[]',"
                    "  NULL, NULL, true, '2026-12-01T10:00:00Z')"
                )
            )
    finally:
        await asyncio.to_thread(command.upgrade, config, "head")
    async with get_engine().connect() as conn:
        rows = (
            await conn.execute(text("SELECT device_id, state_at FROM devices ORDER BY device_id"))
        ).all()

    assert rows == [
        ("garage-000001", datetime(2026, 12, 1, 10, 0, tzinfo=UTC)),
        ("garage-000002", None),
    ]
