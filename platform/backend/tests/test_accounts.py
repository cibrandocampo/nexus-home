"""What each account gets when it tries to sign in, by its method, its state and the level."""

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.auth import otp, sessions
from app.auth.models import LoginCode, RefreshToken
from app.core.db import get_sessionmaker
from app.emails import sender
from app.users import accounts
from app.users.models import AccountState, AuthMethod, User
from tests.helpers import cookie_header, last_code

EMAIL = "ana@example.com"
PASSWORD = "correct horse battery"
STATES = {
    "active": {"is_active": True},
    "unfinished": {"is_active": False, "signup_pending": True},
    "waiting": {"is_active": False, "approval_requested_at": datetime.now(UTC)},
    "deactivated": {"is_active": False},
}


@pytest.fixture
def account(make_user):
    async def make(method: str, state: str) -> User:
        # A password that was never set, only where that is what the state means.
        has_password = method == "password" and state != "unfinished"
        return await make_user(
            EMAIL,
            auth_method=AuthMethod(method),
            password=PASSWORD if has_password else None,
            **STATES[state],
        )

    return make


async def _start(client):
    return await client.post("/api/auth/login/start", json={"email": EMAIL})


async def _verify(client, **proof):
    return await client.post("/api/auth/login/verify", json={"email": EMAIL, **proof})


def _answer(response):
    return "session" if response.status_code == 200 else response.json()["error"]["code"]


async def _stored(db) -> User | None:
    db.expire_all()
    return await db.scalar(select(User).where(User.email == EMAIL))


START = [
    # method, state, {level: answer}
    ("otp", "active", {"off": "method_off", "login": "otp", "signup": "otp"}),
    (
        "otp",
        "unfinished",
        {
            "off": "user_not_found",
            "login": "user_not_found",
            "signup": "otp",
            "signup_access": "otp",
        },
    ),
    ("otp", "waiting", {"off": "approval_pending", "login": "approval_pending"}),
    ("otp", "deactivated", {"login": "user_not_found", "signup": "user_not_found"}),
    ("password", "active", {"off": "method_off", "login": "password"}),
    ("password", "unfinished", {"off": "method_off", "login": "not_activated"}),
    ("password", "waiting", {"off": "approval_pending", "login": "approval_pending"}),
    ("password", "deactivated", {"off": "user_not_found", "login": "user_not_found"}),
]


@pytest.mark.parametrize(
    ("method", "state", "level", "expected"),
    [(m, s, level, answer) for m, s, by in START for level, answer in by.items()],
)
async def test_start(client, allow, account, method, state, level, expected):
    await account(method, state)
    await allow(**{method: level})

    response = await _start(client)

    answer = response.json().get("method") or response.json()["error"]["code"]
    assert answer == expected
    assert len(sender.outbox) == (1 if expected == "otp" else 0)


@pytest.mark.parametrize(
    ("code", "status"), [("user_not_found", 404), ("approval_pending", 403), ("method_off", 403)]
)
async def test_start_statuses(client, allow, account, code, status):
    if code == "approval_pending":
        await account("otp", "waiting")
    elif code == "method_off":
        await account("otp", "active")
        await allow(otp="off")

    response = await _start(client)

    assert (response.status_code, _answer(response)) == (status, code)


VERIFY = [
    ("otp", "active", {"off": "method_off", "login": "session", "signup": "session"}),
    (
        "otp",
        "unfinished",
        {
            "off": "method_off",
            "login": "invalid_credentials",
            "signup": "approval_pending",
            "signup_access": "session",
        },
    ),
    ("otp", "waiting", {"login": "invalid_credentials", "signup_access": "invalid_credentials"}),
    ("otp", "deactivated", {"login": "invalid_credentials"}),
    ("password", "active", {"off": "method_off", "login": "session"}),
    ("password", "unfinished", {"off": "method_off", "login": "invalid_credentials"}),
    ("password", "waiting", {"login": "invalid_credentials"}),
    ("password", "deactivated", {"login": "invalid_credentials"}),
]


@pytest.mark.parametrize(
    ("method", "state", "level", "expected"),
    [(m, s, level, answer) for m, s, by in VERIFY for level, answer in by.items()],
)
async def test_verify(client, db, allow, account, method, state, level, expected):
    user = await account(method, state)
    proof = {"code": await otp.issue_code(db, user)} if method == "otp" else {"password": PASSWORD}
    await allow(**{method: level})

    response = await _verify(client, **proof)

    assert _answer(response) == expected
    entered = expected == "session"
    assert bool(cookie_header(response)) is entered
    assert (await db.scalar(select(RefreshToken)) is not None) is entered


@pytest.mark.parametrize("proof", [{"code": "123456"}, {"password": PASSWORD}])
async def test_the_proof_of_the_other_method_is_a_mismatch(client, account, proof):
    await account("password" if "code" in proof else "otp", "active")

    assert _answer(await _verify(client, **proof)) == "method_mismatch"


# ---- registration ----


async def test_a_registration_waits_for_an_administrator(client, db, allow):
    await allow(otp="signup")
    await _start(client)

    response = await _verify(client, code=last_code(EMAIL))

    assert (response.status_code, _answer(response)) == (403, "approval_pending")
    user = await _stored(db)
    assert user.state is AccountState.waiting
    assert user.last_login_at is None
    assert (datetime.now(UTC) - user.approval_requested_at).total_seconds() < 60
    assert _answer(await _start(client)) == "approval_pending"


async def test_a_registration_with_access_enters_at_once(client, db, allow):
    await allow(otp="signup_access")
    await _start(client)

    response = await _verify(client, code=last_code(EMAIL))

    assert response.json()["is_new"] is True
    user = await _stored(db)
    assert (user.state, user.signup_pending) == (AccountState.active, False)


async def test_registration_closed_before_the_code_is_entered(client, db, allow):
    await allow(otp="signup_access")
    await _start(client)
    await allow(otp="login")

    response = await _verify(client, code=last_code(EMAIL))

    assert _answer(response) == "invalid_credentials"
    assert (await _stored(db)).state is AccountState.unfinished


async def test_the_same_first_code_twice_at_once_registers_once(client, db, allow):
    await allow(otp="signup")
    await _start(client)
    code = last_code(EMAIL)

    answers = await asyncio.gather(*(_verify(client, code=code) for _ in range(4)))

    assert sorted(_answer(r) for r in answers) == ["approval_pending"] + ["invalid_credentials"] * 3
    assert (await _stored(db)).state is AccountState.waiting


async def test_a_right_code_spends_the_older_ones(client, db, account):
    user = await account("otp", "active")
    older = await otp.issue_code(db, user)
    while (
        newest := await otp.issue_code(db, user)
    ) == older:  # pragma: no cover - one in a million
        pass

    assert _answer(await _verify(client, code=newest)) == "session"

    assert _answer(await _verify(client, code=older)) == "invalid_credentials"
    assert await db.scalar(select(LoginCode).where(LoginCode.consumed_at.is_(None))) is None


# ---- an email somebody else started to register ----


async def test_release_email_deletes_only_the_registration_nobody_proved(db, account):
    user_id = (await account("otp", "unfinished")).id

    await accounts.release_email(db, " ANA@example.com ")
    await db.commit()

    db.expire_all()
    assert await db.get(User, user_id) is None


@pytest.mark.parametrize(
    ("method", "state"),
    [("otp", "active"), ("otp", "waiting"), ("otp", "deactivated"), ("password", "unfinished")],
)
async def test_release_email_keeps_every_other_account(db, account, method, state):
    await account(method, state)

    await accounts.release_email(db, EMAIL)
    await db.commit()

    assert await _stored(db) is not None


async def test_release_email_keeps_a_registration_finished_while_it_waits(db, account):
    user = await account("otp", "unfinished")

    async def release():
        async with get_sessionmaker()() as own:
            await accounts.release_email(own, EMAIL)
            await own.commit()

    async with get_sessionmaker()() as holder:  # the request that enters the code
        locked = await sessions.lock_user(holder, user.id)
        task = asyncio.create_task(release())
        await asyncio.sleep(0.2)  # the release now waits for the row
        await accounts.finish_registration(holder, locked)
        await holder.commit()
    await task

    assert (await _stored(db)).state is AccountState.waiting
