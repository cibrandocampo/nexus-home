import asyncio
import logging
from datetime import UTC, datetime

import aiosmtplib
import pytest
from sqlalchemy import func, select

from app.auth import sessions
from app.auth.models import FailedLogin
from app.core import security
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.security import create_access_token, sign, verify_password
from app.emails import sender
from app.emails import settings as email_settings
from app.users import password_link
from app.users.models import AuthMethod, User
from tests.helpers import cookie_header

EMAIL = "ana@example.com"
PASSWORD = "correct horse battery"
NEW = "a brand new password"
UNFINISHED = {"password": None, "is_active": False, "signup_pending": True}


def _token(user: User) -> str:
    return password_link.link_path(user).removeprefix("/activate#")


async def _use(client, token, password=NEW):
    return await client.post("/api/auth/password-link", json={"token": token, "password": password})


async def _stored(db, user_id) -> User:
    db.expire_all()
    return await db.get(User, user_id)


# ---- using it ----


async def test_an_unfinished_account_chooses_its_password_and_is_in(client, db, make_user):
    user = await make_user(EMAIL, **UNFINISHED)

    response = await _use(client, _token(user))

    assert response.status_code == 200
    assert response.json()["is_new"] is True
    assert response.json()["user"]["email"] == EMAIL
    assert "refresh_token=" in cookie_header(response)
    stored = await _stored(db, user.id)
    assert (stored.is_active, stored.signup_pending) == (True, False)
    assert verify_password(NEW, stored.password_hash)
    assert stored.last_login_at is not None


async def test_a_new_password_ends_the_sessions_and_the_lockout(client, db, make_user):
    user = await make_user(EMAIL)
    old = await sessions.issue(db, user)
    db.add_all([FailedLogin(user_id=user.id) for _ in range(5)])
    await db.commit()

    assert (await _use(client, _token(user))).status_code == 200

    with pytest.raises(AppError) as refused:
        await sessions.rotate(db, old.refresh_token)
    assert refused.value.status == 401
    assert await db.scalar(select(func.count()).select_from(FailedLogin)) == 0


async def test_it_finishes_the_first_administrator_too(client, db, make_user):
    user = await make_user(EMAIL, setup_pending=True)

    await _use(client, _token(user))

    assert (await _stored(db, user.id)).setup_pending is False


async def test_it_works_once(client, make_user):
    token = _token(await make_user(EMAIL, **UNFINISHED))
    await _use(client, token)

    response = await _use(client, token, "another good password")

    assert (response.status_code, response.json()["error"]["code"]) == (400, "invalid_link")


async def test_two_uses_at_once_set_one_password(client, make_user):
    token = _token(await make_user(EMAIL, **UNFINISHED))

    responses = await asyncio.gather(*(_use(client, token, f"{NEW} {n}") for n in range(3)))

    assert sorted(r.status_code for r in responses) == [200, 400, 400]


@pytest.mark.parametrize(
    "change",
    [
        {"email": "other@example.com"},
        {"last_login_at": datetime.now(UTC)},
        {"password_hash": "changed"},
        {"is_active": False},
        {"is_active": False, "approval_requested_at": datetime.now(UTC)},
        {"auth_method": AuthMethod.otp},
    ],
)
async def test_it_is_void_after_a_change_of_the_account(client, db, make_user, change):
    user = await make_user(EMAIL)
    token = _token(user)
    for name, value in change.items():
        setattr(user, name, value)
    await db.commit()

    response = await _use(client, token)

    assert response.json()["error"]["code"] == "invalid_link"


async def test_it_is_void_for_a_deleted_account(client, db, make_user):
    user = await make_user(EMAIL)
    token = _token(user)
    await db.delete(user)
    await db.commit()

    assert (await _use(client, token)).json()["error"]["code"] == "invalid_link"


@pytest.mark.parametrize("kind", ["expired", "altered", "rubbish", "a session"])
async def test_a_token_that_is_not_a_live_link_is_refused(client, make_user, kind, monkeypatch):
    user = await make_user(EMAIL)
    if kind == "expired":
        monkeypatch.setattr(password_link, "VALID_SECONDS", -1)
    token = {
        "expired": _token(user),
        "altered": _token(user)[:-6] + "AAAAAA",
        "rubbish": "rubbish",
        "a session": create_access_token(user.id, "user"),
    }[kind]

    response = await _use(client, token)

    assert (response.status_code, response.json()["error"]["code"]) == (400, "invalid_link")


async def test_a_weak_password_leaves_the_link_alive(client, make_user):
    token = _token(await make_user(EMAIL, **UNFINISHED))

    weak = await _use(client, token, "short")

    assert weak.json()["error"]["code"] == "weak_password"
    assert (await _use(client, token)).status_code == 200


async def test_it_does_nothing_while_passwords_are_off(client, allow, make_user):
    token = _token(await make_user(EMAIL, **UNFINISHED))
    await allow(password="off")

    response = await _use(client, token)

    assert (response.status_code, response.json()["error"]["code"]) == (403, "method_off")


async def test_it_is_limited_per_ip(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    for _ in range(10):
        await _use(client, "rubbish")

    assert (await _use(client, "rubbish")).status_code == 429


# ---- sending it ----


async def test_the_email_carries_a_link_that_works(client, db, make_user, monkeypatch):
    monkeypatch.setattr(get_settings(), "site_url", "https://home.example.com/")
    user = await make_user(EMAIL, **UNFINISHED)

    assert await password_link.send_link(db, user) is True

    [message] = sender.outbox
    text = message.get_payload()[0].get_content()
    start = "https://home.example.com/activate#"
    [line] = [line for line in text.splitlines() if start in line]
    assert (await _use(client, line.partition(start)[2])).status_code == 200


@pytest.mark.parametrize(
    ("fields", "subject"),
    [
        (UNFINISHED, "Your nexusHome account is ready"),
        ({}, "A new password for nexusHome"),
    ],
)
async def test_the_email_says_what_it_is_for(db, make_user, fields, subject):
    await password_link.send_link(db, await make_user(EMAIL, **fields))

    assert sender.outbox[0]["Subject"] == subject


@pytest.mark.parametrize("error", [aiosmtplib.SMTPException(EMAIL), OSError("down")])
async def test_a_server_that_fails_is_told_and_logged_without_secrets(
    db, make_user, monkeypatch, caplog, error
):
    async def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(password_link, "send_email", fail)
    user = await make_user(EMAIL, **UNFINISHED)

    with caplog.at_level(logging.DEBUG):
        assert await password_link.send_link(db, user) is False

    assert f"user {user.id}" in caplog.text
    assert EMAIL not in caplog.text


async def test_no_token_reaches_the_log(client, db, make_user, caplog):
    user = await make_user(EMAIL, **UNFINISHED)
    token = _token(user)

    with caplog.at_level(logging.DEBUG):
        await password_link.send_link(db, user)
        await _use(client, token, "short")
        await _use(client, token)
        await _use(client, token)

    ours = "".join(r.getMessage() for r in caplog.records)
    assert token not in ours
    assert token.rpartition(".")[2] not in ours
    assert NEW not in ours


@pytest.mark.parametrize(
    ("env", "site_url", "refused"),
    [
        ("production", None, True),
        ("production", "https://home.example.com", False),
        ("dev", None, False),
    ],
)
async def test_a_link_needs_the_address_of_the_platform(db, monkeypatch, env, site_url, refused):
    settings = get_settings()
    monkeypatch.setattr(settings, "env", env)
    monkeypatch.setattr(settings, "site_url", site_url or Settings.model_fields["site_url"].default)

    if refused:
        with pytest.raises(AppError) as error:
            await password_link.require_can_send(db)
        assert (error.value.status, error.value.code) == (409, "no_site_url")
    else:
        await password_link.require_can_send(db)


async def test_a_link_needs_a_mail_server(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "email_backend", "smtp")
    with pytest.raises(AppError) as error:
        await password_link.require_can_send(db)
    assert (error.value.status, error.value.code) == (503, "email_not_configured")

    await email_settings.save(
        db,
        host="smtp.test",
        port=25,
        security="none",
        username=None,
        password=None,
        sender="a@b.test",
        user_id=None,
    )
    await password_link.require_can_send(db)


# ---- signed values ----


def test_a_signed_value_is_read_only_for_its_purpose():
    token = sign("one", {"a": 1}, 60)

    assert security.read_signed("one", token)["a"] == 1
    assert security.read_signed("two", token) is None


def test_a_link_never_opens_a_session():
    with pytest.raises(AppError) as error:
        security.decode_access_token(sign(password_link.PURPOSE, {"sub": "1", "iat": 0}, 60))

    assert error.value.status == 401
