"""GET /api/system/status: the platform's state for the Settings page."""

from datetime import UTC, datetime

import pytest

from app import system
from app.core.config import get_settings
from app.core.security import create_access_token
from app.emails import settings as email_settings
from app.firmware.models import FirmwareFile, FirmwareSync, Source
from app.users.models import Role
from tests.fakeboard import ENTITIES
from tests.helpers import auth


@pytest.fixture
async def user_headers(make_user):
    user = await make_user("ana@example.com", role=Role.user, first_name="Ana")
    return auth(create_access_token(user.id, "user"))


@pytest.fixture
async def admin_headers(make_user):
    admin = await make_user("admin@example.com", role=Role.admin)
    return auth(create_access_token(admin.id, "admin"))


def device(n: int, online: bool):
    from app.devices.models import Device

    return Device(
        device_id=f"garage-{n:06x}",
        type="garage",
        name=f"Garage {n}",
        host=f"10.1.3.{n}",
        entities=ENTITIES,
        online=online,
    )


def firmware(version: str, *, test: bool = False, source: Source = Source.release):
    return FirmwareFile(
        device_type="garage",
        version=version,
        source=source,
        test=test,
        sha256="0" * 64,
        size=1,
        filename=f"garage/{source.value}-{version}.ota",
    )


async def status(client, headers):
    response = await client.get("/api/system/status", headers=headers)
    assert response.status_code == 200
    return response.json()


async def test_status_needs_a_user_role(client, make_user):
    assert (await client.get("/api/system/status")).status_code == 401
    none = await make_user("none@example.com", role=Role.none)

    response = await client.get(
        "/api/system/status", headers=auth(create_access_token(none.id, "none"))
    )

    assert response.status_code == 403


async def test_a_user_sees_the_platform_without_its_configuration(client, db, user_headers):
    db.add_all([device(1, True), device(2, True), device(3, False)])
    await db.commit()
    system.mark_started()

    body = await status(client, user_headers)

    assert body["version"] == get_settings().app_version
    assert datetime.fromisoformat(body["started_at"]) <= datetime.now(UTC)
    assert body["devices"] == {"total": 3, "online": 2, "push": 0}
    assert body["poll_interval_s"] == get_settings().poll_interval_s
    assert body["heartbeat_s"] == get_settings().heartbeat_s
    assert body["admin"] is None


async def test_before_any_check_the_firmware_block_is_empty(client, user_headers):
    body = await status(client, user_headers)

    assert body["firmware"] == {
        "checked_at": None,
        "ok": None,
        "error": None,
        "latest": {"garage": None},
    }


async def test_the_firmware_block_shows_the_last_check_and_the_newest_stable_release(
    client, db, user_headers
):
    checked = datetime(2026, 12, 10, 6, 0, tzinfo=UTC)
    db.add_all(
        [
            FirmwareSync(id=1, checked_at=checked, ok=False, error="github_unreachable"),
            firmware("2.0.6"),
            firmware("2.0.10"),
            firmware("2.1.0-rc1", test=True),
            firmware("9.9.9", test=True, source=Source.upload),
        ]
    )
    await db.commit()

    body = await status(client, user_headers)

    assert body["firmware"] == {
        "checked_at": "2026-12-10T06:00:00Z",
        "ok": False,
        "error": "github_unreachable",
        "latest": {"garage": "2.0.10"},
    }


async def test_an_admin_also_sees_the_configuration(client, admin_headers, db, monkeypatch):
    await email_settings.save(
        db,
        host="smtp.mail.test",
        port=587,
        security="starttls",
        username=None,
        password=None,
        sender="nexusHome <no-reply@mail.test>",
        user_id=None,
    )
    monkeypatch.setenv("SCAN_RANGES", "10.1.2.0/23, 192.168.1.0/24")
    monkeypatch.setenv("DEVICE_BASE_URL", "http://10.1.1.20:8000")
    get_settings.cache_clear()
    try:
        body = await status(client, admin_headers)
    finally:
        get_settings.cache_clear()

    assert body["admin"] == {
        "email_configured": True,
        "scan_ranges": ["10.1.2.0/23", "192.168.1.0/24"],
        "device_base_url": "http://10.1.1.20:8000",
        "push_ready": True,
        "push_blocked": None,
    }


async def test_email_is_not_configured_without_a_server(client, admin_headers, monkeypatch):
    monkeypatch.setenv("DEVICE_BASE_URL", "")
    get_settings.cache_clear()
    try:
        body = await status(client, admin_headers)
    finally:
        get_settings.cache_clear()

    assert body["admin"]["email_configured"] is False
    assert body["admin"]["device_base_url"] is None


@pytest.mark.parametrize(
    ("host", "username", "readable", "configured"),
    [
        ("", None, True, False),  # email turned off
        ("smtp.mail.test", "mailer", False, False),  # its password no longer decrypts
        ("smtp.mail.test", None, False, True),  # no user: no password needed
        ("smtp.mail.test", "mailer", True, True),
    ],
)
async def test_email_is_configured_with_a_usable_server(
    client, admin_headers, db, monkeypatch, host, username, readable, configured
):
    await email_settings.save(
        db,
        host=host,
        port=587,
        security="starttls",
        username=username,
        password="secret" if username else None,
        sender="nexusHome <no-reply@mail.test>",
        user_id=None,
    )
    if not readable:
        from cryptography.fernet import Fernet

        monkeypatch.setattr(get_settings(), "device_token_key", Fernet.generate_key().decode())

    body = await status(client, admin_headers)

    assert body["admin"]["email_configured"] is configured


async def test_the_lifespan_records_the_start(monkeypatch):
    from app.main import create_app, lifespan

    monkeypatch.setattr(system, "_started_at", None)
    async with lifespan(create_app()):
        assert system._started_at is not None
