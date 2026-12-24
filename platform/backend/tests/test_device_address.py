"""A new address for the boards: written on them, proved by their pushes, needed by updates."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.core.security import create_access_token
from app.devices import link, network, poller, provision, push, updating
from app.devices.crypto import encrypt_token
from app.devices.models import Device, DeviceCommand
from app.devices.network import NetworkConfig
from app.devices.poller import DevicePoller, Supervisor
from app.firmware import updates
from app.firmware.models import FirmwareFile, Source
from app.users.models import Role
from tests.fakeboard import BOOT_2, ENTITIES, FakeBoard, error, garage_state
from tests.helpers import auth
from tests.test_firmware_updates import content

HOST, HOST_2 = "10.1.3.50", "10.1.3.51"
OLD, NEW = "http://10.1.0.10:9100", "http://10.1.0.11:9100"
OTHER = "http://10.1.1.9:8000/api/devices/push/00000000deadbeef"
URL = "/api/settings/devices"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def monotonic(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(link, "time", SimpleNamespace(monotonic=clock.monotonic))
    return clock


@pytest.fixture
async def admin(make_user):
    user = await make_user("admin@example.com", role=Role.admin)
    return auth(create_access_token(user.id, "admin"))


def state(rev=1, push_state="ok", fails=0, **kw):
    return {**garage_state(rev=rev, **kw), "push": {"state": push_state, "fails": fails}}


async def register(db, lan, host=HOST, device_id="garage-abc123", **values):
    board = lan.add(host, FakeBoard(device_id=device_id, push=True))
    board.settings["hub_url"] = f"{OLD}/api/devices/push/{await push.instance_id()}"
    board.state = state()
    row = Device(
        **{
            "device_id": device_id,
            "type": "garage",
            "name": device_id,
            "host": host,
            "token_encrypted": encrypt_token("board-token-1"),
            "entities": ENTITIES,
            "sw_version": "3.0.0",
            "online": True,
            "push_capable": True,
            "push_state": "ok",
            "push_target": "own",
        }
        | values
    )
    db.add(row)
    await db.commit()
    return row, board


@pytest.fixture
async def garage(db, lan, network, clock):
    """A board that pushes here through the imported address, and its poller, already settled."""
    await network(device_base_url=OLD)
    row, board = await register(db, lan)
    p = DevicePoller(row.id)
    await p.poll_once()
    assert writes(board) == []
    return SimpleNamespace(pk=row.id, board=board, poller=p, poll=p.poll_once)


async def save(client, admin, address=NEW):
    response = await client.patch(URL, json={"device_base_url": address}, headers=admin)
    assert response.status_code == 200
    async with get_sessionmaker()() as db:
        return await network.load(db)


async def push_from(client, board, body=None, url=None, token="board-token-1"):
    """The board pushes to the address it holds (or `url`)."""
    path = (url or board.settings["hub_url"]).split("9100", 1)[1]
    return await client.post(
        path,
        json={"device_id": board.device_id, "state": body or board.state},
        headers={"Authorization": f"Bearer {token}"},
    )


async def stored(pk) -> Device:
    async with get_sessionmaker()() as db:
        return await db.get(Device, pk)


async def commands() -> list[tuple]:
    async with get_sessionmaker()() as db:
        rows = await db.scalars(select(DeviceCommand).order_by(DeviceCommand.id))
        return [(r.command, r.params["hub_url"], r.result) for r in rows]


def writes(board) -> list:
    return [
        r
        for r in board.requests
        if r.method == "POST" and r.url.path == "/api/v1/settings" and b"hub_url" in r.content
    ]


def urls(board) -> list[str]:
    return [json.loads(r.content)["hub_url"] for r in writes(board)]


def reads(board) -> int:
    return sum(r.method == "GET" and r.url.path == "/api/v1/settings" for r in board.requests)


async def status(client, admin) -> dict[str, str]:
    boards = (await client.get(URL, headers=admin)).json()["boards"]
    return {b["name"]: b["status"] for b in boards}


async def failing(client, admin) -> int:
    body = (await client.get("/api/system/status", headers=admin)).json()
    return body["devices"]["push_failing"]


# ---- a new address ----


async def test_the_url_carries_the_revision_and_fits_the_board():
    instance = await push.instance_id()
    long = "http://192.168.100.100:65535"

    assert await push.push_url(NetworkConfig(base_url=OLD)) == f"{OLD}/api/devices/push/{instance}"
    url = await push.push_url(NetworkConfig(base_url=long, revision=1_800_000_000))
    assert url == f"{long}/r/1800000000/api/devices/push/{instance}"
    assert push.is_own(url, instance)
    assert len(url) <= 95  # the firmware's limit


async def test_a_saved_address_reaches_the_board_and_is_confirmed(client, admin, garage):
    config = await save(client, admin)
    assert await garage.poll() == poller.get_settings().poll_interval_s  # read fast until proved

    assert garage.board.settings["hub_url"] == await push.push_url(config)
    row = await stored(garage.pk)
    assert (row.hub_evaluated, row.hub_confirmed) == (config.revision, 0)
    assert not (await device_out(client, admin, garage.pk))["push_confirmed"]

    assert (await push_from(client, garage.board, state(rev=2))).status_code == 204
    assert (await stored(garage.pk)).hub_confirmed == config.revision
    assert (await device_out(client, admin, garage.pk))["push_confirmed"]
    assert await garage.poll() == poller.get_settings().heartbeat_s
    assert len(writes(garage.board)) == 1


async def device_out(client, admin, pk) -> dict:
    return (await client.get(f"/api/devices/{pk}", headers=admin)).json()


async def test_a_push_through_the_old_address_proves_nothing(client, admin, garage):
    old = garage.board.settings["hub_url"]
    first = await save(client, admin)
    await push_from(client, garage.board, url=old)
    assert (await stored(garage.pk)).hub_confirmed == 0

    await garage.poll()
    previous = garage.board.settings["hub_url"]
    await save(client, admin)
    response = await push_from(client, garage.board, state(rev=3), url=previous)

    assert response.status_code == 204  # what it says is still true
    row = await stored(garage.pk)
    assert (row.rev, row.hub_confirmed) == (3, 0)
    assert first.revision != 0


async def test_a_refused_push_proves_nothing(client, admin, garage):
    await save(client, admin)
    await garage.poll()

    assert (await push_from(client, garage.board, token="wrong-token-9")).status_code == 401
    bad = garage.board.settings["hub_url"].replace("/r/", "/r/x")
    assert (await push_from(client, garage.board, url=bad)).status_code == 422
    other = garage.board.settings["hub_url"][:-1] + "z"
    assert (await push_from(client, garage.board, url=other)).status_code == 404
    assert (await stored(garage.pk)).hub_confirmed == 0


async def test_a_push_during_an_update_confirms(client, admin, garage):
    config = await save(client, admin)
    await garage.poll()
    updating.claim(garage.pk)
    try:
        response = await push_from(client, garage.board, state(rev=9))
    finally:
        updating.release(garage.pk)

    assert response.status_code == 202
    row = await stored(garage.pk)
    assert (row.hub_confirmed, row.rev) == (config.revision, 1)


async def test_a_push_of_another_run_confirms(client, admin, garage):
    config = await save(client, admin)
    await garage.poll()

    response = await push_from(client, garage.board, state(rev=1, boot=BOOT_2))

    assert response.status_code == 202  # stored only once /info is read again
    assert (await stored(garage.pk)).hub_confirmed == config.revision


async def test_a_lost_answer_and_back_to_the_first_address(client, admin, garage):
    """The board took the URL but its answer never arrived."""
    garage.board.lose.add("settings")
    await save(client, admin)
    await garage.poll()
    garage.board.lose.clear()

    config = await save(client, admin, OLD)
    await garage.poll()

    assert garage.board.settings["hub_url"] == await push.push_url(config)
    await push_from(client, garage.board)
    assert (await stored(garage.pk)).hub_confirmed == config.revision


async def test_two_saves_while_the_board_answers(client, admin, garage, monkeypatch):
    first = await save(client, admin)
    later = []
    real = provision._write

    async def slow(*args):
        later.append(await save(client, admin, OLD))
        monkeypatch.setattr(provision, "_write", real)
        await real(*args)

    monkeypatch.setattr(provision, "_write", slow)
    await garage.poll()
    assert garage.board.settings["hub_url"] == await push.push_url(first)

    await garage.poll()

    assert garage.board.settings["hub_url"] == await push.push_url(later[0])
    assert (await stored(garage.pk)).hub_evaluated == later[0].revision


async def test_a_save_while_a_poll_reads_the_board_writes_once(
    client, admin, garage, clock, monkeypatch
):
    await save(client, admin, OLD)
    ask, saved = poller._ask, []

    async def slow(snapshot):
        answer = await ask(snapshot)
        if not saved:
            saved.append(await save(client, admin))
        return answer

    monkeypatch.setattr(poller, "_ask", slow)
    for _ in range(4):  # the first one goes on with the address it had loaded
        await garage.poll()
        clock.now += 5

    assert urls(garage.board) == [await push.push_url(saved[0])]


async def test_a_board_confirmed_while_its_url_is_taken_off_gets_it_back(
    client, admin, garage, clock, monkeypatch
):
    config = await save(client, admin)
    mine = await push.push_url(config)
    garage.board.settings["hub_url"] = mine  # held from before, with nothing new to send
    write, pushed = provision._write, []

    async def racing(db, device, entry, url, *args):
        if url == "":  # its door moves right now
            pushed.append(await push_from(client, garage.board, state(rev=2)))
        await write(db, device, entry, url, *args)

    monkeypatch.setattr(provision, "_write", racing)
    await garage.poll()
    assert (pushed[0].status_code, garage.board.settings["hub_url"]) == (204, "")
    assert (await stored(garage.pk)).hub_confirmed == config.revision

    garage.board.state = state(rev=2, push_state="off")
    await garage.poll()

    assert urls(garage.board) == ["", mine]


@pytest.mark.parametrize("confirmed", [False, True])
async def test_a_failed_take_over_is_seen_to_by_the_poller(
    client, admin, garage, clock, monkeypatch, confirmed
):
    config = await save(client, admin)
    await garage.poll()
    if confirmed:
        await push_from(client, garage.board)
    garage.board.settings["hub_url"] = ""  # taken off, to be written again
    take = garage.board.post_settings
    monkeypatch.setattr(garage.board, "post_settings", lambda body: error(500, "save_failed"))
    answer = await client.post(f"/api/devices/{garage.pk}/push/take-over", headers=admin)
    assert answer.status_code == 502
    assert link.confirmed(await stored(garage.pk), config) is confirmed
    monkeypatch.setattr(garage.board, "post_settings", take)

    clock.now += link.FIRST_PAUSE_S
    await garage.poll()

    assert garage.board.settings["hub_url"] == await push.push_url(config)


async def test_saving_wakes_the_pollers(client, admin, garage, monkeypatch):
    supervisor = Supervisor()
    supervisor.pollers[garage.pk] = garage.poller
    monkeypatch.setattr(poller, "_supervisor", supervisor)

    await client.patch(URL, json={"scan_ranges": ["10.1.3.0/24"]}, headers=admin)
    assert not garage.poller.woken.is_set()
    await save(client, admin)
    assert garage.poller.woken.is_set()


# ---- trying again ----


async def test_the_pauses_grow_and_only_the_first_failure_is_recorded(
    client, admin, garage, clock, monkeypatch
):
    real = garage.board.post_settings
    monkeypatch.setattr(garage.board, "post_settings", lambda body: error(500, "save_failed"))
    config = await save(client, admin)
    await garage.poll()

    pauses = []
    for _ in range(8):
        before = len(writes(garage.board))
        start = clock.now
        while len(writes(garage.board)) == before:
            clock.now += 5
            await garage.poll()
        pauses.append(clock.now - start)

    assert pauses == [5, 10, 20, 40, 80, 160, 300, 300]
    assert [result for *_, result in await commands()] == ["save_failed"]

    monkeypatch.setattr(garage.board, "post_settings", real)
    clock.now += 300
    await garage.poll()
    assert garage.board.settings["hub_url"] == await push.push_url(config)
    assert [result for *_, result in await commands()] == ["save_failed", "ok"]


async def test_a_new_address_does_not_wait_for_the_pause(client, admin, garage, clock, monkeypatch):
    real = garage.board.post_settings
    monkeypatch.setattr(garage.board, "post_settings", lambda body: error(500, "save_failed"))
    await save(client, admin)
    for _ in range(9):
        await garage.poll()
        clock.now += 300
    await garage.poll()
    monkeypatch.setattr(garage.board, "post_settings", real)

    config = await save(client, admin)
    await garage.poll()

    assert garage.board.settings["hub_url"] == await push.push_url(config)


async def test_a_url_the_board_does_not_take_is_not_tried_again(
    client, admin, garage, clock, monkeypatch
):
    real = garage.board.post_settings
    monkeypatch.setattr(garage.board, "post_settings", lambda body: error(400, "invalid_hub_url"))
    await save(client, admin)
    for _ in range(5):
        await garage.poll()
        clock.now += 1000
    assert len(writes(garage.board)) == 1

    monkeypatch.setattr(garage.board, "post_settings", real)
    config = await save(client, admin)
    await garage.poll()
    assert garage.board.settings["hub_url"] == await push.push_url(config)


async def test_the_first_write_on_a_new_board_is_retried(db, lan, network, clock, monkeypatch):
    await network(device_base_url=OLD)
    row, board = await register(db, lan, push_target="none", push_state="off")
    board.settings["hub_url"] = ""
    board.state = state(push_state="off")
    real = board.post_settings
    monkeypatch.setattr(board, "post_settings", lambda body: error(500, "save_failed"))
    p = DevicePoller(row.id)
    await p.poll_once()
    monkeypatch.setattr(board, "post_settings", real)
    await p.poll_once()
    assert board.settings["hub_url"] == ""  # not before the pause

    clock.now += 5
    await p.poll_once()

    assert board.settings["hub_url"] == f"{OLD}/api/devices/push/{await push.instance_id()}"
    reads_then = reads(board)
    clock.now += 1000
    await p.poll_once()
    assert reads(board) == reads_then  # settled: nothing left to do


async def test_a_wrong_address_is_written_once(client, admin, garage, clock):
    """The board reports "ok" from before, then fails: it tries by itself, whatever we do."""
    await save(client, admin)
    for n in range(60):
        await garage.poll()
        clock.now += 60
        garage.board.state = state(rev=2 + n, push_state="failing", fails=n)

    assert len(writes(garage.board)) == 1
    assert reads(garage.board) < 30


async def test_a_refused_token_fixed_later(client, admin, garage):
    garage.board.token = "another-token-1"
    garage.board.firmware3 = True
    config = await save(client, admin)
    await garage.poll()
    assert await status(client, admin) == {"garage-abc123": "refused"}

    garage.board.token = "board-token-1"
    await garage.poll()

    assert garage.board.settings["hub_url"] == await push.push_url(config)


async def test_a_board_removed_and_added_again_is_made_to_push_once(
    client, db, admin, garage, clock, lan
):
    config = await save(client, admin)
    await garage.poll()
    await db.delete(await db.get(Device, garage.pk))
    await db.commit()
    mine = garage.board.settings["hub_url"]
    row, _ = await register(db, lan, push_target="none", push_state=None)
    board = lan.boards[HOST]
    board.settings["hub_url"] = mine
    p = DevicePoller(row.id)

    await p.poll_once()
    assert board.settings["hub_url"] == ""
    await p.poll_once()
    assert board.settings["hub_url"] == mine
    for _ in range(10):
        clock.now += 300
        await p.poll_once()
    assert len(writes(board)) == 2

    await push_from(client, board)
    assert (await stored(row.id)).hub_confirmed == config.revision


async def test_a_board_taken_by_another_platform_while_unconfirmed(client, admin, garage, clock):
    await save(client, admin)
    await garage.poll()
    garage.board.settings["hub_url"] = OTHER
    clock.now += 5
    await garage.poll()
    assert (await stored(garage.pk)).push_target == "elsewhere"

    asked = reads(garage.board)
    for _ in range(5):
        clock.now += 300
        await garage.poll()

    assert reads(garage.board) == asked  # asked once, not on every read
    assert garage.board.settings["hub_url"] == OTHER


async def test_a_take_over_writes_the_new_address(client, admin, garage, clock):
    garage.board.settings["hub_url"] = OTHER
    config = await save(client, admin)
    await garage.poll()
    assert await status(client, admin) == {"garage-abc123": "elsewhere"}

    response = await client.post(f"/api/devices/{garage.pk}/push/take-over", headers=admin)

    assert (response.json()["push_target"], response.json()["push_confirmed"]) == ("own", False)
    assert garage.board.settings["hub_url"] == await push.push_url(config)


async def test_a_take_over_makes_a_quiet_board_push(client, admin, garage, clock):
    config = await save(client, admin)
    await garage.poll()

    await client.post(f"/api/devices/{garage.pk}/push/take-over", headers=admin)
    assert garage.board.settings["hub_url"] == ""
    await garage.poll()

    assert garage.board.settings["hub_url"] == await push.push_url(config)


# ---- no address ----


async def test_emptying_takes_the_address_off_the_boards(client, db, lan, admin, garage, clock):
    row, other = await register(db, lan, HOST_2, "garage-def456", push_target="elsewhere")
    other.settings["hub_url"] = OTHER
    p = DevicePoller(row.id)
    await p.poll_once()

    await save(client, admin, "")
    for _ in range(3):
        await garage.poll()
        await p.poll_once()
        clock.now += 60

    assert garage.board.settings["hub_url"] == ""
    assert len(writes(garage.board)) == 1
    assert other.settings["hub_url"] == OTHER and writes(other) == []
    assert (await stored(garage.pk)).push_target == "none"
    assert await status(client, admin) == {"garage-abc123": "off", "garage-def456": "off"}
    assert await failing(client, admin) == 0


async def test_an_upgrade_writes_nothing_even_without_an_address(db, lan, network, clock):
    await network(device_base_url="")
    row, board = await register(db, lan)
    p = DevicePoller(row.id)
    for _ in range(3):
        await p.poll_once()
        clock.now += 300

    assert reads(board) == 0 and writes(board) == []
    assert (await stored(row.id)).push_target == "none"


async def test_after_a_downgrade_the_board_gets_the_imported_url(db, lan, network, clock):
    """1.4.0 and back: the revision starts again at 0 while the board holds an older one."""
    await network(device_base_url=OLD)
    row, board = await register(db, lan)
    instance = await push.instance_id()
    board.settings["hub_url"] = f"{NEW}/r/1800000000/api/devices/push/{instance}"

    await DevicePoller(row.id).poll_once()

    assert board.settings["hub_url"] == f"{OLD}/api/devices/push/{instance}"


# ---- what the page shows ----


async def test_a_stale_failure_wakes_the_poller(client, garage, monkeypatch):
    woken = []
    monkeypatch.setattr(poller, "wake", woken.append)

    await push_from(client, garage.board, state(rev=2, push_state="failing", fails=1))
    await push_from(client, garage.board, state(rev=3))

    assert woken == [garage.pk]


async def test_checking_then_failing_then_sending(client, admin, garage, clock):
    await save(client, admin)
    assert await status(client, admin) == {"garage-abc123": "checking"}  # not read yet
    clock.now += 100
    await garage.poll()
    clock.now += 29
    assert (await status(client, admin), await failing(client, admin)) == (
        {"garage-abc123": "checking"},
        0,
    )
    clock.now += 1
    assert (await status(client, admin), await failing(client, admin)) == (
        {"garage-abc123": "failing"},
        1,
    )

    await push_from(client, garage.board, state(rev=2))

    assert (await status(client, admin), await failing(client, admin)) == (
        {"garage-abc123": "sending"},
        0,
    )
    body = (await client.get("/api/system/status", headers=admin)).json()
    assert body["devices"]["push"] == 1


async def test_a_board_back_after_a_while_is_checking(client, admin, garage, clock):
    await save(client, admin)
    await garage.poll()
    garage.board.unreachable = True
    for _ in range(poller.get_settings().poll_offline_after):
        await garage.poll()
    assert await status(client, admin) == {"garage-abc123": "offline"}
    clock.now += 3600
    garage.board.unreachable = False

    await garage.poll()

    assert await status(client, admin) == {"garage-abc123": "checking"}


SAVED = NetworkConfig(base_url=NEW, revision=7)


@pytest.mark.parametrize(
    ("values", "config", "expected"),
    [
        ({"online": False}, NetworkConfig(), "offline"),
        ({}, NetworkConfig(), "off"),
        ({"push_capable": False}, NetworkConfig(), "polled"),
        ({"push_capable": False, "online": False}, SAVED, "polled"),
        ({"push_target": "elsewhere", "online": False}, SAVED, "elsewhere"),
        ({}, NetworkConfig(base_url="http://nas.lan:80"), "off"),
        ({"push_capable": False, "token_refused": True}, SAVED, "polled"),
        ({"token_refused": True, "push_target": "elsewhere"}, SAVED, "refused"),
        (
            {"push_target": "elsewhere", "push_state": "failing", "push_fails": 9},
            SAVED,
            "elsewhere",
        ),
        ({"push_state": "failing", "push_fails": 3}, SAVED, "failing"),
        ({"push_state": "failing", "push_fails": 2}, SAVED, "sending"),
        ({"hub_confirmed": 6}, SAVED, "checking"),
        ({"push_target": "none"}, SAVED, "checking"),
        ({"push_state": "off"}, SAVED, "checking"),
        ({}, SAVED, "sending"),
        ({"hub_confirmed": 0}, NetworkConfig(base_url=OLD), "sending"),
    ],
)
def test_the_status_of_a_board(values, config, expected):
    device = Device(
        **{
            "id": 1,
            "online": True,
            "push_capable": True,
            "token_refused": False,
            "push_target": "own",
            "push_state": "ok",
            "hub_evaluated": config.revision,
            "hub_confirmed": 7,
        }
        | values
    )

    assert link.status(device, config) == expected


# ---- updates ----


@pytest.fixture
async def file(db, monkeypatch):
    monkeypatch.setattr(updates, "POLL_EVERY_S", 0.01)
    monkeypatch.setattr(updates, "BACK_WITHIN_S", 1.0)
    data = content("3.0.1")
    db.add(
        FirmwareFile(
            device_type="garage",
            version="3.0.1",
            source=Source.release,
            test=False,
            sha256="0" * 64,
            size=len(data),
            data=data,
            release_url="",
            notes="",
        )
    )
    await db.commit()


async def install(client, admin, pk, **extra):
    response = await client.post(
        f"/api/devices/{pk}/firmware", json={"version": "3.0.1", **extra}, headers=admin
    )
    if response.status_code == 202:
        await asyncio.wait_for(asyncio.shield(updates._tasks[response.json()["id"]]), 5)
    return response


def refused(response) -> dict:
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "device_base_url_unconfirmed"
    return error


async def test_no_update_until_the_board_proves_the_address(client, admin, garage, file):
    config = await save(client, admin)
    assert refused(await install(client, admin, garage.pk))["can_accept"] is False  # not written
    await garage.poll()
    refused(await install(client, admin, garage.pk))
    refused(await install(client, admin, garage.pk, unconfirmed_address=True))
    assert garage.board.firmware_urls == []

    await push_from(client, garage.board)
    assert (await install(client, admin, garage.pk)).status_code == 202
    (url,) = garage.board.firmware_urls
    assert url.startswith(f"{config.base_url}/api/firmware/download/")


@pytest.mark.parametrize(("fails", "code"), [(1, 202), (2, 202), (3, 409)])
async def test_one_failed_push_refuses_nothing(client, db, admin, garage, file, fails, code):
    device = await db.get(Device, garage.pk, populate_existing=True)
    device.push_state, device.push_fails = "failing", fails
    await db.commit()

    assert (await install(client, admin, garage.pk)).status_code == code


@pytest.mark.parametrize(
    "values", [{"push_capable": False, "push_target": "none"}, {"push_target": "elsewhere"}]
)
async def test_a_board_that_cannot_prove_it(client, db, lan, admin, garage, file, values):
    config = await save(client, admin)
    row, board = await register(
        db, lan, HOST_2, "garage-def456", hub_evaluated=config.revision, **values
    )

    assert refused(await install(client, admin, row.id))["can_accept"] is True
    assert (await install(client, admin, row.id, unconfirmed_address=True)).status_code == 202

    await garage.poll()
    await push_from(client, garage.board)  # another board proves the address
    assert (await install(client, admin, row.id)).status_code == 202
    assert len(board.firmware_urls) == 2


@pytest.mark.parametrize("address", [OLD, "http://nas.lan:9100"])
async def test_an_imported_address_needs_no_proof(client, db, lan, admin, network, file, address):
    await network(device_base_url=address)
    row, _ = await register(db, lan, push_capable=False, push_target="none")

    assert (await install(client, admin, row.id)).status_code == 202


async def test_a_running_update_keeps_its_address(client, admin, garage, file):
    garage.board.flash_polls = 20
    response = await client.post(
        f"/api/devices/{garage.pk}/firmware", json={"version": "3.0.1"}, headers=admin
    )
    await save(client, admin)
    await garage.poll()
    assert writes(garage.board) == []  # it flashes: left alone
    await asyncio.wait_for(asyncio.shield(updates._tasks[response.json()["id"]]), 5)

    assert [url.startswith(OLD) for url in garage.board.firmware_urls] == [True]
