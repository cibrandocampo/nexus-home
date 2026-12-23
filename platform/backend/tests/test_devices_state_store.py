"""The one conditional write of a board's state (app/devices/state.py) and its callers."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.core.db import get_engine, get_sessionmaker
from app.core.security import create_access_token
from app.devices.bus import Rebooted, StateChanged, WentOnline
from app.devices.crypto import encrypt_token
from app.devices.models import Device
from app.devices.poller import Answer, _answered
from app.devices.state import REBOOT_SLACK_S, Stored, store_state
from app.users.models import Role
from tests.fakeboard import ENTITIES, FakeBoard, garage_state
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


async def write(pk, state, read_at, *, restart=False) -> Stored | None:
    """store_state in its own session and transaction, as each caller does."""
    async with get_sessionmaker()() as db:
        stored = await store_state(db, pk, state, read_at, restart=restart)
        await db.commit()
    return stored


async def stored(pk) -> Device:
    async with get_sessionmaker()() as fresh:
        return await fresh.get(Device, pk)


# ---- rev ----


async def test_an_older_rev_is_rejected_and_writes_nothing_but_last_seen(device):
    later = T0 + timedelta(seconds=10)

    result = await write(device.id, garage_state(rev=4, uptime_s=1010, door="closed"), later)

    assert result == Stored(accepted=False, changed_rev=False, restarted=False)
    row = await stored(device.id)
    assert (row.rev, row.state["door"]["state"], row.uptime_s, row.state_at) == (
        5,
        "open",
        1000,
        T0,
    )
    assert row.last_seen_at == later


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
    device.rev, device.state, device.uptime_s, device.state_at = None, None, None, None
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


async def test_a_restart_with_a_lower_uptime_is_stored(device):
    read_at = T0 + timedelta(seconds=30)

    result = await write(device.id, garage_state(rev=1, uptime_s=20), read_at, restart=True)

    assert result == Stored(accepted=True, changed_rev=True, restarted=True)
    row = await stored(device.id)
    assert (row.rev, row.uptime_s, row.state_at) == (1, 20, read_at)


async def test_a_restart_while_offline_longer_than_the_previous_uptime_is_stored(device):
    # An hour offline; it restarted 50 minutes ago, so its uptime (3000) is above the stored 1000.
    read_at = T0 + timedelta(hours=1)

    result = await write(device.id, garage_state(rev=1, uptime_s=3000), read_at, restart=True)

    assert result.accepted and result.restarted


@pytest.mark.parametrize("state_at", ["last_seen_at", None])
async def test_the_first_restart_after_the_migration_is_stored(db, device, state_at):
    # The migration fills state_at from last_seen_at; a device that never had a state has none.
    device.state_at = device.last_seen_at if state_at else None
    await db.commit()

    result = await write(
        device.id, garage_state(rev=1, uptime_s=5), T0 + timedelta(minutes=1), restart=True
    )

    assert result.accepted and result.restarted


@pytest.mark.parametrize("before_boot_s", [2, 1, -(REBOOT_SLACK_S - 1)])
async def test_a_restart_right_after_a_state_read_is_stored(device, before_boot_s):
    # The stored state was read just before the boot (or just after, within the clocks' slack).
    boot = T0 + timedelta(seconds=before_boot_s)
    read_at = boot + timedelta(seconds=3)

    result = await write(device.id, garage_state(rev=1, uptime_s=3), read_at, restart=True)

    assert result.accepted


async def test_a_second_writer_of_the_same_restart_is_rejected(device):
    boot = T0 + timedelta(seconds=60)
    first = await write(
        device.id, garage_state(rev=1, uptime_s=10), boot + timedelta(seconds=10), restart=True
    )
    # Another path saw the same restart from an older read (uptime 3), and stores it later.
    second = await write(
        device.id, garage_state(rev=1, uptime_s=3), boot + timedelta(seconds=3), restart=True
    )

    assert first.restarted
    assert second == Stored(accepted=False, changed_rev=False, restarted=False)
    assert (await stored(device.id)).uptime_s == 10


# ---- a long gap without reads (the platform switched off for the night) ----

NIGHT = timedelta(hours=7)


@pytest.mark.parametrize("behind_s", [REBOOT_SLACK_S + 1, 16, 600])
async def test_a_slow_board_clock_over_a_long_gap_is_not_a_restart(device, behind_s):
    # The restart check saw the uptime fall behind the time since the stored read: the board's
    # clock drifted, it did not restart. Its state is stored as an ordinary read, and the row
    # moves on, so the next read is not taken for a restart again (the platform froze otherwise).
    read_at = T0 + NIGHT
    uptime = 1000 + int(NIGHT.total_seconds()) - behind_s
    state = garage_state(rev=8, uptime_s=uptime, door="closed")

    result = await write(device.id, state, read_at, restart=True)

    assert result == Stored(accepted=True, changed_rev=True, restarted=False)
    row = await stored(device.id)
    assert (row.rev, row.uptime_s, row.state_at) == (8, uptime, read_at)
    assert row.state["door"]["state"] == "closed"


async def test_the_same_boot_after_a_long_gap_keeps_the_rev_order(device):
    uptime = 1000 + int(NIGHT.total_seconds()) - 16
    older = garage_state(rev=4, uptime_s=uptime)

    result = await write(device.id, older, T0 + NIGHT, restart=True)

    assert result == Stored(accepted=False, changed_rev=False, restarted=False)
    assert (await stored(device.id)).rev == 5


@pytest.mark.parametrize("fast", [0.0, 0.005, 0.0099])
async def test_a_real_restart_during_a_long_gap_is_stored(device, fast):
    # It restarted a minute after the stored read; its clock runs fast (up to CLOCK_DRIFT), so
    # its uptime places the boot earlier than it was: still after the stored read.
    read_at = T0 + NIGHT
    uptime = int((NIGHT - timedelta(minutes=1)).total_seconds() * (1 + fast))

    result = await write(device.id, garage_state(rev=1, uptime_s=uptime), read_at, restart=True)

    assert result == Stored(accepted=True, changed_rev=True, restarted=True)
    assert (await stored(device.id)).rev == 1


async def test_a_long_gap_publishes_the_change_and_no_restart(db, device):
    uptime = 1000 + int(NIGHT.total_seconds()) - 16
    state = garage_state(rev=8, uptime_s=uptime, door="closed")
    async with get_sessionmaker()() as session:
        info = FakeBoard(sw_version="2.0.7").info()
        _, events = await _answered(session, device.id, Answer(state, T0 + NIGHT, True, info))
        await session.commit()

    assert events == [StateChanged(device.id, 8)]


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
    async def answered(state, read_at, *, rebooted=False):
        async with get_sessionmaker()() as session:
            info = FakeBoard(sw_version="2.0.7").info() if rebooted else None
            _, events = await _answered(session, device.id, Answer(state, read_at, rebooted, info))
            await session.commit()
        return events

    t = T0 + timedelta(seconds=1)
    assert await answered(garage_state(rev=4, uptime_s=1001), t) == []  # older: nothing
    assert await answered(garage_state(rev=5, uptime_s=1001), t) == []  # same rev: stored, quiet
    assert await answered(garage_state(rev=6, uptime_s=1002), t) == [StateChanged(device.id, 6)]
    reboot_at = t + timedelta(seconds=20)
    assert await answered(garage_state(rev=1, uptime_s=10), reboot_at, rebooted=True) == [
        Rebooted(device.id, 10),
        StateChanged(device.id, 1),
    ]
    # A second detection of that restart (an older read stored late): no second Rebooted.
    late = await answered(garage_state(rev=1, uptime_s=2), t + timedelta(seconds=12), rebooted=True)
    assert late == []
    assert (await stored(device.id)).sw_version == "2.0.7"


async def test_an_offline_device_comes_back_even_with_an_older_answer(db, device):
    device.online = False
    await db.commit()

    async with get_sessionmaker()() as session:
        row, events = await _answered(
            session, device.id, Answer(garage_state(rev=4), T0, False, None)
        )
        await session.commit()

    assert events == [WentOnline(device.id)]
    assert row.online


async def test_answered_for_a_removed_device(db, device):
    pk = device.id
    await db.delete(device)
    await db.commit()

    async with get_sessionmaker()() as session:
        assert await _answered(session, pk, Answer(garage_state(), T0, False, None)) == (None, [])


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
