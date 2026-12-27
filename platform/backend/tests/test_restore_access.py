"""`python -m app.users.restore_access`: the way back in for an administrator."""

from datetime import UTC, datetime

import pytest

from app.auth import sessions
from app.core.config import get_settings
from app.core.errors import AppError
from app.users import accounts, restore_access
from app.users.models import AccountState, AuthMethod, Level, Role, User

EMAIL = "boss@example.com"
PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def no_email(app, db, monkeypatch):
    """It is the last resort: neither a mail server nor SITE_URL is needed."""
    monkeypatch.setattr(get_settings(), "email_backend", "smtp")
    monkeypatch.setattr(get_settings(), "env", "production")


async def _open(client, path):
    prefix, token = path.split("#")
    assert prefix == "/activate"
    return await client.post(
        "/api/auth/password-link", json={"token": token, "password": "a brand new password"}
    )


async def _login(client, password):
    return await client.post("/api/auth/login/verify", json={"email": EMAIL, "password": password})


@pytest.mark.parametrize(
    "fields",
    [
        {},
        {"is_active": False},
        {"is_active": False, "approval_requested_at": datetime.now(UTC)},
        {"setup_pending": True},
    ],
)
async def test_with_a_password_it_is_active_and_the_password_still_works(
    client, db, allow, make_user, fields
):
    user = await make_user(EMAIL, role=Role.admin, **fields)
    user_id = user.id
    session = await sessions.issue(db, user)
    await allow(password="off")

    path = await restore_access._main(" Boss@Example.com ")

    db.expire_all()
    assert (await db.get(User, user_id)).state is AccountState.active
    assert (await accounts.sign_in_levels(db))["password"] is Level.login
    with pytest.raises(AppError):
        await sessions.rotate(db, session.refresh_token)
    expected = 403 if "setup_pending" in fields else 200  # setup_required
    assert (await _login(client, PASSWORD)).status_code == expected
    path = await restore_access._main(EMAIL)  # signing in spent the first link
    assert (await _open(client, path)).status_code == 200


async def test_without_a_password_it_waits_for_the_link(client, db, make_user):
    fields = {"auth_method": AuthMethod.otp, "password": None}
    user_id = (await make_user(EMAIL, role=Role.admin, **fields)).id

    path = await restore_access._main(EMAIL)

    db.expire_all()
    stored = await db.get(User, user_id)
    assert (stored.auth_method, stored.state) == (AuthMethod.password, AccountState.unfinished)
    assert (await _open(client, path)).status_code == 200
    assert (await _login(client, "a brand new password")).status_code == 200


@pytest.mark.parametrize("role", [None, Role.user])
async def test_only_for_an_administrator(db, allow, make_user, role):
    await allow(password="off")
    if role:
        await make_user(EMAIL, role=role)

    assert await restore_access._main(EMAIL) is None

    assert (await accounts.sign_in_levels(db))["password"] is Level.off


def test_the_command_line(monkeypatch, capsys):
    async def fake_main(email):
        return "/activate#token" if email == EMAIL else None

    monkeypatch.setattr(restore_access, "_main", fake_main)

    restore_access.main([EMAIL])
    assert capsys.readouterr().out.splitlines() == [
        "Signing in with a password is on. Open this on the platform's address, within 3 days:",
        "/activate#token",
    ]
    with pytest.raises(SystemExit) as exit_:
        restore_access.main(["nobody@example.com"])
    assert exit_.value.code == "No administrator has that email."
