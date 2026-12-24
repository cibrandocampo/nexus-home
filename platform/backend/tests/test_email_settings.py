"""Email server settings stored in the database (Settings → Email): encryption, import, recovery."""

import logging

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from app.auth.models import LoginCode
from app.core import crypto
from app.core.config import get_settings
from app.core.errors import AppError
from app.devices.crypto import decrypt_token, encrypt_token
from app.emails import sender
from app.emails import settings as email_settings
from app.emails.models import EmailSettings
from app.emails.validation import validate_sender
from app.users.models import AuthMethod, User

SERVER = {
    "host": "smtp.mail.test",
    "port": 587,
    "security": "starttls",
    "username": "mailer",
    "password": "s3cret",
    "sender": "nexusHome <no-reply@mail.test>",
}


async def save(db, **values):
    return await email_settings.save(db, user_id=None, **(SERVER | values))


def new_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "device_token_key", Fernet.generate_key().decode())


# Encryption ---------------------------------------------------------------------------------------


def test_core_crypto_round_trip_and_a_changed_key(monkeypatch):
    encrypted = crypto.encrypt("s3cret")
    assert "s3cret" not in encrypted
    assert crypto.decrypt(encrypted) == "s3cret"

    new_key(monkeypatch)
    with pytest.raises(crypto.Unreadable):
        crypto.decrypt(encrypted)


def test_device_tokens_keep_their_own_error(monkeypatch):
    encrypted = encrypt_token("device-token")
    assert decrypt_token(encrypted) == "device-token"

    new_key(monkeypatch)
    with pytest.raises(AppError) as raised:
        decrypt_token(encrypted)
    assert raised.value.code == "device_token_unreadable"


# Storage ------------------------------------------------------------------------------------------


async def test_nothing_stored_means_no_server(db):
    assert await email_settings.load(db) is None
    assert email_settings.usable(None) is False


async def test_the_password_is_stored_encrypted(db):
    row = await save(db)

    assert row.password_encrypted and "s3cret" not in row.password_encrypted
    config = await email_settings.load(db)
    assert config.password == "s3cret"
    assert email_settings.usable(config) is True


async def test_password_keep_remove_replace(db):
    await save(db)
    await save(db, sender="Other <other@mail.test>", password=email_settings.KEEP)
    assert (await email_settings.load(db)).password == "s3cret"

    await save(db, password="n3w")
    assert (await email_settings.load(db)).password == "n3w"

    await save(db, password="")
    assert (await email_settings.load(db)).password is None


async def test_an_empty_host_turns_email_off(db):
    await save(db, host="")

    assert email_settings.usable(await email_settings.load(db)) is False


async def test_an_unreadable_password_is_reported_not_raised(db, monkeypatch, caplog):
    await save(db)
    new_key(monkeypatch)

    with caplog.at_level(logging.WARNING, logger="app.emails.settings"):
        config = await email_settings.load(db)

    assert (config.password, config.password_unreadable) == (None, True)
    assert email_settings.usable(config) is False
    assert "s3cret" not in caplog.text


async def test_require_refuses_without_a_usable_server(db):
    with pytest.raises(AppError) as raised:
        await email_settings.require(db)
    assert (raised.value.status, raised.value.code) == (503, "email_not_configured")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("nexusHome <no-reply@mail.test>", "nexusHome <no-reply@mail.test>"),
        ("no-reply@mail.test", "no-reply@mail.test"),
        ("  Ana <ana@mail.test>  ", "Ana <ana@mail.test>"),
        ("Casa Piñeiro <casa@mail.test>", "Casa Piñeiro <casa@mail.test>"),
        ('" Ana " <ana@mail.test>', "Ana <ana@mail.test>"),
        ("J. Smith <a@mail.test>", '"J. Smith" <a@mail.test>'),
        ('"Home, sweet" <a@mail.test>', '"Home, sweet" <a@mail.test>'),
    ],
)
def test_valid_senders(value, expected):
    assert validate_sender(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "nexusHome",
        "Name <not-an-address>",
        "Name <a@@mail.test>",
        "x@-bad-.test",
        "a@b.test\r\nBcc: x@y.test",
        "x" * 255,
        "J." + "x" * 238 + " <a@mail.test>",  # 254, longer once its name is quoted
    ],
)
def test_invalid_senders(value):
    with pytest.raises(ValueError):
        validate_sender(value)


# Import from the environment ----------------------------------------------------------------------


@pytest.fixture
def env(monkeypatch):
    settings = get_settings()

    def set_env(**values):
        defaults = {
            "smtp_host": "mailpit",
            "smtp_port": 1025,
            "smtp_tls": "none",
            "smtp_user": None,
            "smtp_password": None,
            "email_from": "nexusHome <no-reply@example.com>",
        }
        for name, value in (defaults | values).items():
            monkeypatch.setattr(settings, name, value)

    return set_env


async def test_an_empty_table_is_seeded_from_the_environment(db, env, caplog):
    env(smtp_user="mailer", smtp_password="s3cret", smtp_tls="starttls")

    with caplog.at_level(logging.INFO, logger="app.emails.settings"):
        assert await email_settings.import_from_env(db) is True

    config = await email_settings.load(db)
    assert (config.host, config.port, config.security) == ("mailpit", 1025, "starttls")
    assert (config.username, config.password) == ("mailer", "s3cret")
    assert config.sender == "nexusHome <no-reply@example.com>"
    assert "imported from the environment" in caplog.text
    assert "s3cret" not in caplog.text


async def test_stored_settings_are_never_overwritten(db, env):
    await save(db)
    env()

    assert await email_settings.import_from_env(db) is False
    assert (await email_settings.load(db)).host == "smtp.mail.test"


@pytest.mark.parametrize("host", ["", "  ", "localhost", "smtp.example.com"])
async def test_nothing_to_import(db, env, host):
    env(smtp_host=host)

    assert await email_settings.import_from_env(db) is False
    assert await email_settings.load(db) is None


async def test_an_invalid_sender_is_not_imported(db, env, caplog):
    env(email_from="not an address")

    with caplog.at_level(logging.WARNING, logger="app.emails.settings"):
        assert await email_settings.import_from_env(db) is False
    assert "EMAIL_FROM is not a valid sender" in caplog.text


async def test_the_lifespan_imports_once(db, env):
    from app.main import create_app, lifespan

    env()
    async with lifespan(create_app()):
        pass
    await save(db, host="changed.mail.test", password=email_settings.KEEP)
    async with lifespan(create_app()):
        pass

    assert (await email_settings.load(db)).host == "changed.mail.test"


# Recovery command ---------------------------------------------------------------------------------


async def rows(db):
    return await db.scalar(select(func.count()).select_from(EmailSettings))


async def test_clear_turns_email_off(db, env):
    await save(db)
    env()

    message = await email_settings.clear(db)

    assert "email is off" in message
    assert await rows(db) == 0


async def test_clear_from_env_imports_at_once(db, env):
    await save(db, host="wrong.mail.test")
    env()

    message = await email_settings.clear(db, from_env=True)

    assert "imported" in message
    assert (await email_settings.load(db)).host == "mailpit"


async def test_clear_from_env_with_nothing_to_import(db, env):
    await save(db)
    env(smtp_host="")

    assert "nothing to import" in await email_settings.clear(db, from_env=True)
    assert await rows(db) == 0


def test_the_command_line(monkeypatch, capsys):
    calls = []

    async def fake_main(from_env):
        calls.append(from_env)
        return "done"

    monkeypatch.setattr(email_settings, "_main", fake_main)
    email_settings.main(["clear", "--from-env"])
    email_settings.main(["clear"])

    assert calls == [True, False]
    assert capsys.readouterr().out == "done\ndone\n"


# Sign-in without email ----------------------------------------------------------------------------


@pytest.fixture
def smtp(monkeypatch):
    monkeypatch.setattr(get_settings(), "email_backend", "smtp")
    sent = []

    async def fake_send(message, **kwargs):
        sent.append(message)

    monkeypatch.setattr(sender.aiosmtplib, "send", fake_send)
    return sent


async def start(client, email):
    return await client.post("/api/auth/login/start", json={"email": email})


async def test_a_code_sign_in_without_email_is_refused_before_spending_anything(
    client, db, make_user, smtp, monkeypatch
):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    await make_user("ana@example.com", auth_method=AuthMethod.otp, password=None)

    for _ in range(3):  # LOGIN_EMAIL allows three emails an hour per address
        response = await start(client, "ana@example.com")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "email_not_configured"
    assert await db.scalar(select(func.count()).select_from(LoginCode)) == 0

    await save(db)  # an admin sets the server: the address's emails were never spent
    response = await start(client, "ana@example.com")

    assert response.status_code == 200
    assert len(smtp) == 1


async def test_a_sign_up_without_email_creates_no_account(client, db, smtp, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_self_signup", True)

    response = await start(client, "new@example.com")

    assert response.status_code == 503
    assert await db.scalar(select(func.count()).select_from(User)) == 0


async def test_password_users_still_sign_in_without_email(client, make_user, smtp):
    await make_user("ana@example.com")

    response = await start(client, "ana@example.com")

    assert response.status_code == 200
    assert response.json() == {"method": "password"}


async def test_the_command_runs_against_the_database(db, env):
    """The real path of `python -m app.emails.settings clear --from-env`: its own session."""
    await save(db, host="wrong.mail.test")
    env()

    message = await email_settings._main(from_env=True)

    assert "imported" in message
    db.expire_all()
    assert (await email_settings.load(db)).host == "mailpit"


def test_the_config_never_shows_its_password():
    config = email_settings.EmailConfig("h", 25, "none", "u", "s3cret", "a@b.test")

    assert "s3cret" not in repr(config)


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
    db, monkeypatch, host, username, readable, configured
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
        monkeypatch.setattr(get_settings(), "device_token_key", Fernet.generate_key().decode())

    assert email_settings.usable(await email_settings.load(db)) is configured
