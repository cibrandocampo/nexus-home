"""The networks to scan and the address for the boards, stored in the database (Settings)."""

import asyncio
import logging

import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import create_access_token
from app.devices import network as net
from app.devices.models import DeviceNetwork
from app.main import lifespan
from app.users.models import Role
from tests.helpers import auth

URL = "/api/settings/devices"
BASE = "http://10.1.0.10:9100"


@pytest.fixture
async def as_admin(make_user):
    admin = await make_user("admin@example.com", role=Role.admin)
    return auth(create_access_token(admin.id, "admin"))


@pytest.fixture
def env(monkeypatch):
    def put(ranges="10.1.2.0/23", address=BASE):
        monkeypatch.setenv("SCAN_RANGES", ranges)
        monkeypatch.setenv("DEVICE_BASE_URL", address)
        get_settings.cache_clear()

    yield put
    monkeypatch.undo()
    get_settings.cache_clear()


# ---- import ----


async def test_an_empty_table_is_filled_from_the_environment_once(db, env):
    env(" 10.1.2.0/23 ,192.168.1.5")
    assert await net.import_from_env(db) is True

    config = await net.load(db)
    assert (config.scan_ranges, config.base_url, config.revision) == (
        ("10.1.2.0/23", "192.168.1.5"),
        BASE,
        0,
    )

    env("10.9.9.0/24", "http://10.9.9.9:80")
    assert await net.import_from_env(db) is False
    assert await net.load(db) == config


async def test_the_app_imports_them_when_it_starts(app, db, env):
    env()
    async with lifespan(app):
        assert (await net.load(db)).base_url == BASE


@pytest.mark.parametrize("ranges", ["10.1.3.0/24,not-a-range", "10.0.0.0/8", "fd00::/120"])
async def test_ranges_that_cannot_be_scanned_are_imported_as_none(db, env, caplog, ranges):
    env(ranges)
    with caplog.at_level(logging.WARNING):
        await net.import_from_env(db)

    config = await net.load(db)
    assert (config.scan_ranges, config.base_url) == ((), BASE)
    assert "SCAN_RANGES not imported" in caplog.text


@pytest.mark.parametrize(
    ("address", "kept", "blocked", "problem"),
    [
        ("", True, "device_base_url_missing", "device_base_url_missing"),
        ("http://nas.lan:80", True, "device_base_url_not_ipv4", "device_base_url_not_ipv4"),
        ("http://8.8.8.8:80", True, None, "device_base_url_not_private"),
        ("http://10.1.1.20", True, None, None),
        ("http://10.1.1.20:0", False, "device_base_url_missing", "device_base_url_missing"),
        ("http://10.1.1.20:99999", False, "device_base_url_missing", "device_base_url_missing"),
    ],
)
async def test_imported_addresses(db, env, address, kept, blocked, problem):
    env(address=address)
    await net.import_from_env(db)

    config = await net.load(db)
    assert config.base_url == (address if kept else "")
    assert (config.push_blocked, config.address_problem) == (blocked, problem)


# ---- the API ----


async def test_without_anything_stored(client, as_admin):
    assert (await client.get(URL, headers=as_admin)).json() == {
        "scan_ranges": [],
        "device_base_url": None,
        "address_problem": "device_base_url_missing",
        "boards": [],
        "updated_at": None,
    }


async def test_only_admins(client, make_user):
    user = auth(create_access_token((await make_user("ana@example.com")).id, "user"))

    assert (await client.get(URL)).status_code == 401
    assert (await client.get(URL, headers=user)).status_code == 403
    body = {"device_base_url": BASE}
    assert (await client.patch(URL, json=body, headers=user)).status_code == 403


async def test_a_change_counts_at_once_and_keeps_the_other_field(client, db, as_admin, network):
    await network(scan_ranges="10.1.2.0/23", device_base_url="http://10.1.0.9:80")

    ranges = {"scan_ranges": [" 10.1.3.0/24 ", "10.1.4.7"]}
    changed = (await client.patch(URL, json=ranges, headers=as_admin)).json()
    assert changed["scan_ranges"] == ["10.1.3.0/24", "10.1.4.7"]
    assert changed["device_base_url"] == "http://10.1.0.9:80"
    assert (await net.load(db)).revision == 0  # the address is still the imported one

    changed = (
        await client.patch(URL, json={"device_base_url": "10.1.0.10:9100"}, headers=as_admin)
    ).json()
    assert (changed["device_base_url"], changed["address_problem"]) == (BASE, None)
    assert changed["scan_ranges"] == ["10.1.3.0/24", "10.1.4.7"]
    assert changed["updated_at"] is not None

    used = (await client.get("/api/devices/scan-ranges", headers=as_admin)).json()
    status = (await client.get("/api/system/status", headers=as_admin)).json()["admin"]
    assert used["ranges"] == status["scan_ranges"] == changed["scan_ranges"]
    assert status["device_base_url"] == BASE
    assert (await db.scalar(select(DeviceNetwork.updated_by))) is not None


async def test_two_admins_changing_different_fields_at_once(client, as_admin):
    """No row yet: both would insert it without the lock."""
    await asyncio.gather(
        client.patch(URL, json={"scan_ranges": ["10.1.3.0/24"]}, headers=as_admin),
        client.patch(URL, json={"device_base_url": BASE}, headers=as_admin),
    )

    body = (await client.get(URL, headers=as_admin)).json()
    assert (body["scan_ranges"], body["device_base_url"]) == (["10.1.3.0/24"], BASE)


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("http://10.1.0.10:9100", BASE),
        (" 10.1.0.10:9100/ ", BASE),
        ("172.16.0.1:1", "http://172.16.0.1:1"),
        ("192.168.1.2:65535", "http://192.168.1.2:65535"),
        ("", None),
    ],
)
async def test_addresses_accepted(client, as_admin, typed, stored):
    response = await client.patch(URL, json={"device_base_url": typed}, headers=as_admin)

    assert (response.status_code, response.json()["device_base_url"]) == (200, stored)


@pytest.mark.parametrize(
    ("typed", "reason"),
    [
        ("http://nas.lan:9100", "not_ipv4"),
        ("https://10.1.0.10:9100", "not_ipv4"),
        ("10.1.0:9100", "not_ipv4"),
        ("[fd00::1]:9100", "not_ipv4"),
        ("100.1.0.10:9100", "not_private"),
        ("127.0.0.1:9100", "not_private"),
        ("169.254.1.1:9100", "not_private"),
        ("0.0.0.0:9100", "not_private"),
        ("172.32.0.1:9100", "not_private"),
        ("10.1.0.10", "port"),
        ("10.1.0.10:", "port"),
        ("10.1.0.10:0", "port"),
        ("10.1.0.10:65536", "port"),
        ("10.1.0.10:9100/app", "port"),
        ("10.1.0.10:²", "port"),
    ],
)
async def test_addresses_refused(client, db, as_admin, typed, reason):
    response = await client.patch(URL, json={"device_base_url": typed}, headers=as_admin)

    assert response.status_code == 422
    error = response.json()["error"]
    assert (error["code"], error["reason"]) == ("invalid_device_address", reason)
    assert await db.scalar(select(func.count()).select_from(DeviceNetwork)) == 0


@pytest.mark.parametrize(
    ("ranges", "status", "code"),
    [
        (["10.1.3.0/24", "nope"], 400, "invalid_scan_ranges"),
        ([""], 400, "invalid_scan_ranges"),
        (["10.1.0.0/21"], 400, "scan_too_large"),
        ([], 422, "validation_error"),
        (["10.1.3.1"] * 17, 422, "validation_error"),
    ],
)
async def test_ranges_refused(client, as_admin, ranges, status, code):
    response = await client.patch(URL, json={"scan_ranges": ranges}, headers=as_admin)

    assert (response.status_code, response.json()["error"]["code"]) == (status, code)


@pytest.mark.parametrize("body", [{}, {"scan_ranges": None}, {"other": 1}])
async def test_a_patch_changes_something(client, as_admin, body):
    assert (await client.patch(URL, json=body, headers=as_admin)).status_code == 422


async def test_every_save_of_the_address_is_a_new_revision(db, monkeypatch):
    monkeypatch.setattr(net.time, "time", lambda: 1_800_000_000.9)
    first = await net.save(db, base_url=BASE, user_id=None)
    again = await net.save(db, base_url=BASE, user_id=None)
    monkeypatch.setattr(net.time, "time", lambda: 1_700_000_000.0)  # the clock went back
    third = await net.save(db, base_url="", user_id=None)

    assert [c.revision for c in (first, again, third)] == [1_800_000_000 + n for n in range(3)]


async def test_a_session_that_already_read_the_row_sees_a_change(db):
    await net.save(db, base_url=BASE, user_id=None)
    async with get_sessionmaker()() as other:
        await net.save(other, base_url="http://10.1.0.11:80", user_id=None)

    assert (await net.load(db)).base_url == "http://10.1.0.11:80"
