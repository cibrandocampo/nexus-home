"""/api/settings/email: roles, validation, the stored password and the test email."""

import asyncio
import logging
import re
import ssl
from email import message_from_bytes
from email.policy import default as email_policy

import aiosmtplib
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.core.db import get_session
from app.core.security import create_access_token
from app.emails import router, sender
from app.emails import settings as email_settings
from app.users.models import AuthMethod, Language, Role

URL = "/api/settings/email"
SERVER = {
    "host": "smtp.mail.test",
    "port": 587,
    "security": "starttls",
    "username": "mailer",
    "sender": "nexusHome <no-reply@mail.test>",
    "subject_prefix": "[nexus-home]",
}


@pytest.fixture
async def admin(make_user):
    user = await make_user("admin@example.com", role=Role.admin, language=Language.es)
    return {"Authorization": f"Bearer {create_access_token(user.id, 'admin')}"}


@pytest.fixture
def smtp(monkeypatch):
    """The emails handed to aiosmtplib, with the options; `smtp.error` is raised instead."""

    class Smtp(list):
        error = None

    sent = Smtp()

    async def fake_send(message, **options):
        if sent.error:
            raise sent.error
        sent.append((message, options))

    monkeypatch.setattr(sender.aiosmtplib, "send", fake_send)
    return sent


async def stored(db):
    db.expire_all()
    return await email_settings.load(db)


@pytest.fixture
async def saved(db):
    await email_settings.save(db, **SERVER, password="s3cret", user_id=None)


def error(response, status):
    assert response.status_code == status, response.text
    return response.json()["error"]


# Who ----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("method", "url"), [("GET", URL), ("PUT", URL), ("POST", URL + "/test")])
async def test_only_admins(client, make_user, method, url):
    body = None if method == "GET" else SERVER
    assert (await client.request(method, url, json=body)).status_code == 401
    user = await make_user("user@example.com", role=Role.user)
    headers = {"Authorization": f"Bearer {create_access_token(user.id, 'user')}"}
    assert (await client.request(method, url, json=body, headers=headers)).status_code == 403


# Read and save ------------------------------------------------------------------------------------


async def test_nothing_set_reads_as_an_empty_form(client, admin):
    response = await client.get(URL, headers=admin)

    assert response.status_code == 200
    assert response.json() == {
        "host": "",
        "port": 587,
        "security": "starttls",
        "username": "",
        "sender": "",
        "subject_prefix": "",
        "password_set": False,
        "password_unreadable": False,
        "updated_at": None,
    }


async def test_saving_and_reading_never_show_the_password(client, db, admin):
    saved = await client.put(URL, json=SERVER | {"password": "s3cret"}, headers=admin)
    read = await client.get(URL, headers=admin)

    assert saved.status_code == 200
    assert saved.json() == read.json()
    assert {k: read.json()[k] for k in SERVER} == SERVER
    assert read.json()["password_set"] is True
    assert "s3cret" not in saved.text + read.text
    assert (await stored(db)).password == "s3cret"
    status = (await client.get("/api/system/status", headers=admin)).json()
    assert status["admin"]["email_configured"] is True


async def test_an_unreadable_password_is_reported_and_asked_again(
    client, admin, saved, smtp, monkeypatch
):
    from cryptography.fernet import Fernet

    monkeypatch.setattr(get_settings(), "device_token_key", Fernet.generate_key().decode())

    body = (await client.get(URL, headers=admin)).json()
    tested = await client.post(URL + "/test", json=SERVER, headers=admin)

    assert (body["password_set"], body["password_unreadable"]) == (True, True)
    assert error(tested, 422)["code"] == "password_required"
    assert smtp == []


@pytest.mark.parametrize(
    "host", ["mailpit", "smtp.mail.test", "10.1.2.3", "fd00::1", "fe80::1%eth0", "  mailpit\n"]
)
async def test_valid_hosts(client, admin, host):
    response = await client.put(URL, json=SERVER | {"host": host}, headers=admin)

    assert response.status_code == 200
    assert response.json()["host"] == host.strip()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("host", "smtp://mail.test"),
        ("host", "mail.test:587"),
        ("host", "mail test"),
        ("host", "-mail.test"),
        ("host", "mail..test"),
        ("host", "mail\n.test"),
        ("host", "fe80::1%a\nb"),
        ("host", "fe80::1%a b"),
        ("host", "a" * 254),
        ("port", 0),
        ("port", 65536),
        ("port", ""),
        ("security", "tls"),
        ("username", "a\nb"),
        ("username", "a" * 255),
        ("password", "a" * 257),
        ("password", "a\x00b"),
        ("sender", ""),
        ("sender", "nexusHome"),
        ("sender", "a@b.test\r\nBcc: x@y.test"),
        ("subject_prefix", "[nexus]\r\nBcc: x@y.test"),
        ("subject_prefix", "x" * 51),
        ("subject_prefix", "[a\u2028b]"),
        ("subject_prefix", "[a\u2029b]"),
        ("subject_prefix", "[a\x85b]"),
        ("subject_prefix", "=?utf-8?q?a=0ABcc=3A_x=40evil.test?="),
        ("sender", "a\u2028b <x@mail.test>"),
        ("sender", "a\x85b <x@mail.test>"),
        ("sender", "=?utf-8?q?a=0ABcc=3A_x=40evil.test?= <x@mail.test>"),
        ("sender", "=?utf-8?q?Casa?= <x@mail.test>"),
        ("other", 1),
    ],
)
async def test_invalid_values(client, db, admin, field, value):
    for method, url in [("PUT", URL), ("POST", URL + "/test")]:
        response = await client.request(method, url, json=SERVER | {field: value}, headers=admin)
        found = error(response, 422)
        assert found["code"] == "validation_error"
        assert [d["loc"][-1] for d in found["details"]] == [field]
    assert await stored(db) is None


async def test_a_missing_sender_is_refused_too(client, admin):
    body = {k: v for k, v in SERVER.items() if k != "sender"}

    found = error(await client.put(URL, json=body, headers=admin), 422)

    assert found["details"][0]["loc"][-1] == "sender"


async def test_an_empty_host_turns_email_off_and_keeps_the_rest(client, db, admin, saved):
    body = SERVER | {"host": "", "port": 25, "sender": "half typed"}

    response = await client.put(URL, json=body, headers=admin)

    assert response.status_code == 200
    config = await stored(db)
    assert (config.host, config.sender, config.password) == ("", "half typed", "s3cret")
    status = (await client.get("/api/system/status", headers=admin)).json()
    assert status["admin"]["email_configured"] is False
    # Back to a server: the kept password is not sent anywhere without being typed.
    again = await client.put(URL, json=SERVER, headers=admin)
    assert error(again, 422)["code"] == "password_required"


# The stored password ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sent", "expected"), [({}, "s3cret"), ({"password": ""}, None), ({"password": "new"}, "new")]
)
async def test_keep_remove_and_replace_the_password(client, db, admin, saved, sent, expected):
    body = SERVER | {"sender": "Other <other@mail.test>"} | sent

    assert (await client.put(URL, json=body, headers=admin)).status_code == 200

    config = await stored(db)
    assert (config.password, config.sender) == (expected, "Other <other@mail.test>")


@pytest.mark.parametrize(
    "change",
    [
        {"host": "evil.test"},
        {"port": 25},
        {"security": "none"},
        {"username": "x"},
        {"username": ""},
    ],
)
async def test_the_stored_password_only_goes_to_its_server(client, db, admin, saved, smtp, change):
    body = SERVER | change

    for method, url in [("PUT", URL), ("POST", URL + "/test")]:
        response = await client.request(method, url, json=body, headers=admin)
        assert error(response, 422)["code"] == "password_required"
    assert smtp == []
    assert (await stored(db)).host == SERVER["host"]

    typed = await client.put(URL, json=body | {"password": "typed"}, headers=admin)
    assert typed.status_code == 200
    assert (await stored(db)).password == "typed"


async def test_without_a_stored_password_the_server_changes_freely(client, db, admin):
    await email_settings.save(db, **SERVER | {"username": None}, password=None, user_id=None)
    body = SERVER | {"host": "other.test", "username": ""}

    response = await client.put(URL, json=body, headers=admin)

    assert (response.status_code, response.json()["password_set"]) == (200, False)


async def test_a_password_is_never_saved_for_a_server_it_was_not_typed_for(client, db, admin):
    # Both requests are fine on their own, one after the other. At once, the one without a password
    # must not find itself keeping the one just typed for the other server.
    evil = SERVER | {"host": "evil.test"}
    for _ in range(15):
        await email_settings.save(db, **evil, password=None, user_id=None)
        await asyncio.gather(
            *(client.put(URL, json=evil, headers=admin) for _ in range(3)),
            client.put(URL, json=SERVER | {"password": "typed"}, headers=admin),
            *(client.put(URL, json=evil, headers=admin) for _ in range(3)),
        )
        config = await stored(db)
        assert (config.host, config.password) in [(SERVER["host"], "typed"), ("evil.test", None)]


async def test_first_saves_at_once_all_work(client, db, admin):
    answers = await asyncio.gather(
        *(client.put(URL, json=SERVER | {"port": n}, headers=admin) for n in range(1, 9))
    )

    assert [a.status_code for a in answers] == [200] * 8


async def test_a_save_says_who_did_it_and_logs_no_values(client, db, admin, caplog):
    with caplog.at_level(logging.DEBUG, logger="app"):
        await client.put(URL, json=SERVER | {"password": "s3cret"}, headers=admin)

    row = await email_settings.get_row(db)
    assert row.updated_by is not None
    assert f"Email settings saved by user {row.updated_by}" in caplog.text
    for private in ("s3cret", SERVER["host"], SERVER["username"], "no-reply@mail.test"):
        assert private not in caplog.text


async def test_the_database_is_free_while_the_mail_server_answers(client, admin, monkeypatch):
    returned = []

    async def slow_send(message, **options):
        returned.append(engine.pool.checkedout())

    engine = create_async_engine(get_settings().database_url)  # a real pool, unlike the tests'
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    async def pooled():
        async with sessions() as session:
            yield session

    monkeypatch.setattr(sender.aiosmtplib, "send", slow_send)
    monkeypatch.setitem(client._transport.app.dependency_overrides, get_session, pooled)
    response = await client.post(URL + "/test", json=SERVER, headers=admin)
    await engine.dispose()

    assert response.status_code == 200
    assert returned == [0]


# The test email -----------------------------------------------------------------------------------


async def test_the_test_email_goes_to_the_admin_with_the_values_sent(
    client, db, admin, saved, smtp
):
    body = SERVER | {"sender": "Casa Piñeiro <casa@mail.test>", "subject_prefix": "[casa]"}

    response = await client.post(URL + "/test", json=body, headers=admin)

    assert (response.status_code, response.json()) == (200, {"ok": True})
    [(message, options)] = smtp
    assert message["To"] == "admin@example.com"
    assert message["Subject"] == "[casa] Correo de prueba de " + get_settings().app_name
    assert (options["hostname"], options["username"]) == ("smtp.mail.test", "mailer")
    assert options["password"] == "s3cret"  # the stored one: the same server
    # What travels is encoded, what was typed is not.
    read = message_from_bytes(bytes(message), policy=email_policy)["From"]
    assert read.addresses[0].display_name == "Casa Piñeiro"
    assert (await stored(db)).sender == SERVER["sender"]  # nothing saved


async def test_the_test_needs_a_server(client, admin):
    found = error(await client.post(URL + "/test", json=SERVER | {"host": ""}, headers=admin), 422)

    assert found["details"][0]["loc"][-1] == "host"


def chained():
    exc = aiosmtplib.SMTPConnectError("failed for admin@example.com")
    exc.__cause__ = ssl.SSLCertVerificationError("self-signed certificate")
    return exc


refused = aiosmtplib.SMTPRecipientRefused(550, "no admin@example.com here", "admin@example.com")


@pytest.mark.parametrize(
    ("raised", "expected"),
    [
        (chained(), {"reason": "tls"}),
        (ssl.SSLError("bad handshake"), {"reason": "tls"}),
        (
            aiosmtplib.SMTPException("SMTP STARTTLS extension not supported by server."),
            {"reason": "tls"},
        ),
        (
            aiosmtplib.SMTPAuthenticationError(535, "admin@example.com?"),
            {"reason": "auth", "smtp_code": 535},
        ),
        (
            aiosmtplib.SMTPException(
                "The SMTP AUTH extension is not supported by this server. Try connecting via TLS"
                " (or STARTTLS)."
            ),
            {"reason": "auth"},
        ),
        (
            aiosmtplib.SMTPSenderRefused(553, "admin@example.com", "x@y.test"),
            {"reason": "sender_refused", "smtp_code": 553},
        ),
        (
            aiosmtplib.SMTPRecipientsRefused([refused]),
            {"reason": "recipient_refused", "smtp_code": 550},
        ),
        (aiosmtplib.SMTPConnectError("admin@example.com"), {"reason": "connect"}),
        (aiosmtplib.SMTPConnectTimeoutError("slow"), {"reason": "connect"}),
        (ConnectionRefusedError(), {"reason": "connect"}),
        (
            aiosmtplib.SMTPDataError(554, "spam from admin@example.com"),
            {"reason": "other", "smtp_code": 554},
        ),
        (UnicodeError("label empty or too long"), {"reason": "other"}),
    ],
)
async def test_why_the_test_failed(client, admin, smtp, raised, expected, caplog):
    smtp.error = raised

    response = await client.post(URL + "/test", json=SERVER, headers=admin)

    found = error(response, 400)
    assert found == {
        "code": "email_test_failed",
        "message": "The test email could not be sent",
        **expected,
    }
    assert "admin@example.com" not in response.text + caplog.text


async def test_a_server_that_never_answers_is_cut(client, admin, monkeypatch):
    async def never(message, **options):
        await asyncio.sleep(60)

    monkeypatch.setattr(sender.aiosmtplib, "send", never)
    monkeypatch.setattr(router, "TEST_MAX_S", 0.05)

    response = await client.post(URL + "/test", json=SERVER, headers=admin)

    assert error(response, 400)["reason"] == "connect"


async def test_tests_are_rate_limited(client, admin, make_user, smtp, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)

    codes = [
        (await client.post(URL + "/test", json=SERVER, headers=admin)).status_code for _ in range(6)
    ]

    assert codes == [200] * 5 + [429]
    other = await make_user("other@example.com", role=Role.admin)  # a limit of their own
    headers = {"Authorization": f"Bearer {create_access_token(other.id, 'admin')}"}
    assert (await client.post(URL + "/test", json=SERVER, headers=headers)).status_code == 200


# The subject --------------------------------------------------------------------------------------


@pytest.mark.parametrize(("prefix", "start"), [("[nexus-home]", "[nexus-home] "), ("", "")])
@pytest.mark.parametrize("backend", ["smtp", "memory"])
async def test_every_subject_starts_with_the_prefix(
    client, db, make_user, smtp, monkeypatch, backend, prefix, start
):
    monkeypatch.setattr(get_settings(), "email_backend", backend)
    sender.outbox.clear()
    await email_settings.save(
        db, **SERVER | {"subject_prefix": prefix}, password=None, user_id=None
    )
    await make_user("ana@example.com", auth_method=AuthMethod.otp, password=None)

    response = await client.post("/api/auth/login/start", json={"email": "ana@example.com"})

    assert response.status_code == 200
    message = smtp[0][0] if backend == "smtp" else sender.outbox[0]
    welcome = f"{start}Welcome to {get_settings().app_name}: your code is "
    assert re.fullmatch(re.escape(welcome) + "[0-9]{6}", message["Subject"])
