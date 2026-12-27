"""The first administrator: from ADMIN_EMAIL and ADMIN_PASSWORD to an account of their own."""

import asyncio

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import verify_password
from app.users.bootstrap import ensure_admin
from app.users.models import AuthMethod, Language, Role, User
from tests.helpers import cookie_header

ENV_EMAIL = "admin@example.com"
ENV_PASSWORD = "from the environment"
BODY = {
    "email": ENV_EMAIL,
    "password": ENV_PASSWORD,
    "new_email": "Ada@Example.com",
    "new_password": "a password of my own",
    "first_name": "Ada",
    "last_name": "Lovelace",
}


@pytest.fixture
async def first(db, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "admin_email", ENV_EMAIL)
    monkeypatch.setattr(settings, "admin_password", ENV_PASSWORD)
    return await ensure_admin(db)


async def _setup(client, **changes):
    return await client.post(
        "/api/auth/setup", json=BODY | changes, headers={"Accept-Language": "gl"}
    )


async def _login(client, email, password):
    return await client.post("/api/auth/login/verify", json={"email": email, "password": password})


def _code(response) -> str:
    return response.json()["error"]["code"]


async def test_its_password_only_opens_the_setup(client, first):
    response = await _login(client, ENV_EMAIL, ENV_PASSWORD)

    assert (response.status_code, _code(response)) == (403, "setup_required")
    assert cookie_header(response) == ""
    assert _code(await _login(client, ENV_EMAIL, "something else")) == "invalid_credentials"


async def test_the_setup_makes_a_normal_administrator(client, db, first):
    response = await _setup(client)

    assert response.status_code == 200
    assert "refresh_token=" in cookie_header(response)
    body = response.json()
    assert (body["is_new"], body["user"]["email"]) == (False, "ada@example.com")
    db.expire_all()
    [user] = (await db.scalars(select(User))).all()
    assert (user.id, user.role, user.setup_pending) == (first.id, Role.admin, False)
    assert (user.first_name, user.last_name, user.language) == ("Ada", "Lovelace", Language.gl)
    assert verify_password(BODY["new_password"], user.password_hash)
    assert (await _login(client, "ada@example.com", BODY["new_password"])).status_code == 200


async def test_the_password_of_the_environment_opens_nothing_after_it(client, db, first):
    await _setup(client, new_email=ENV_EMAIL)
    assert await ensure_admin(db) is None  # a restart

    assert _code(await _login(client, ENV_EMAIL, ENV_PASSWORD)) == "invalid_credentials"
    assert _code(await _setup(client)) == "invalid_credentials"


async def test_two_setups_at_once_make_one(client, first):
    responses = await asyncio.gather(
        *(_setup(client, new_email=f"ada{n}@example.com") for n in range(3))
    )

    assert sorted(r.status_code for r in responses) == [200, 400, 400]


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"email": "nobody@example.com"}, "invalid_credentials"),
        ({"password": "wrong password!"}, "invalid_credentials"),
        ({"new_password": ENV_PASSWORD}, "same_password"),
        ({"new_password": "short"}, "weak_password"),
        ({"new_password": "ada@example.com"}, "weak_password"),
    ],
)
async def test_what_it_refuses(client, db, first, changes, code):
    response = await _setup(client, **changes)

    assert (response.status_code, _code(response)) == (400, code)
    await db.refresh(first)
    assert (first.setup_pending, first.email) == (True, ENV_EMAIL)


async def test_it_needs_a_name(client, first):
    assert (await _setup(client, first_name=" ")).status_code == 422


async def test_the_email_of_another_account_is_taken(client, db, first, make_user):
    await make_user("ada@example.com")

    response = await _setup(client)

    assert (response.status_code, _code(response)) == (409, "email_taken")
    await db.refresh(first)
    assert first.setup_pending is True


async def test_a_registration_nobody_proved_does_not_hold_the_email(client, db, first, make_user):
    await make_user(
        "ada@example.com",
        auth_method=AuthMethod.otp,
        password=None,
        is_active=False,
        signup_pending=True,
    )

    assert (await _setup(client)).status_code == 200

    assert (await db.scalars(select(User.email))).all() == ["ada@example.com"]


async def test_an_email_taken_while_it_saves(client, first):
    async with get_sessionmaker()() as other:
        other.add(User(email="ada@example.com"))
        await other.flush()  # not visible yet, but the address is taken
        request = asyncio.create_task(_setup(client))
        await asyncio.sleep(0.4)
        await other.commit()

    assert _code(await request) == "email_taken"


async def test_it_does_nothing_while_passwords_are_off(client, allow, first):
    await allow(password="off")

    response = await _setup(client)

    assert (response.status_code, _code(response)) == (403, "method_off")


async def test_wrong_passwords_lock_it_as_they_lock_the_sign_in(client, first):
    for _ in range(3):
        await _setup(client, password="wrong password!")
    for _ in range(2):
        await _login(client, ENV_EMAIL, "wrong password!")

    response = await _setup(client)

    assert (response.status_code, _code(response)) == (429, "locked")


async def test_it_shares_the_limit_of_the_sign_in(client, monkeypatch, first):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    for _ in range(10):
        await _login(client, "nobody@example.com", "whatever it is")

    assert _code(await _setup(client)) == "rate_limited"


async def test_an_administrator_already_set_up_signs_in_as_before(client, make_user):
    await make_user("boss@example.com", role=Role.admin)

    assert (await _login(client, "boss@example.com", "correct horse battery")).status_code == 200
    assert _code(await _setup(client, email="boss@example.com")) == "invalid_credentials"
