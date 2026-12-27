"""What administrators decide: who comes in, with which method, and never nobody in charge."""

import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select

from app.auth import otp, sessions
from app.auth.models import LoginCode, RefreshToken
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import create_access_token
from app.emails import sender
from app.users import accounts
from app.users.models import AccountState, AuthMethod, Level, Role, User
from tests.helpers import auth, link_token

PASSWORD = "correct horse battery"
CODE = {"auth_method": AuthMethod.otp, "password": None}
WAITING = {"is_active": False, "approval_requested_at": datetime(2026, 12, 1, tzinfo=UTC)}
UNFINISHED = {"is_active": False, "signup_pending": True}


@pytest.fixture
async def admin(make_user):
    return await make_user("admin@example.com", role=Role.admin)


def _headers(user) -> dict:
    return auth(create_access_token(user.id, "admin"))


@pytest.fixture
def as_admin(admin):
    return _headers(admin)


def _error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


async def _stored(db, user_id) -> User | None:
    db.expire_all()
    return await db.get(User, user_id)


async def _live_sessions(db, user_id) -> int:
    query = select(func.count()).where(
        RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None)
    )
    return await db.scalar(query)


# ---- the access table ----


async def test_the_table_starts_with_its_defaults_and_counts(client, make_user, as_admin):
    await make_user("ana@example.com", **CODE)
    await make_user("bea@example.com", **CODE, **WAITING)
    await make_user("off@example.com", **CODE, is_active=False)

    response = await client.get("/api/settings/access", headers=as_admin)

    assert response.json() == {
        "levels": {"sso": "off", "otp": "login", "password": "login"},
        "accounts": {"sso": 0, "otp": 2, "password": 1},
        "sso_configured": False,
    }


async def test_a_change_touches_only_the_methods_it_carries(client, db, as_admin):
    first = await client.patch(
        "/api/settings/access", headers=as_admin, json={"otp": "signup_access"}
    )
    second = await client.patch("/api/settings/access", headers=as_admin, json={"otp": "off"})

    assert first.json()["levels"]["otp"] == "signup_access"
    assert second.json()["levels"] == {"sso": "off", "otp": "off", "password": "login"}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"otp": None},
        {"otp": "always"},
        {"password": "signup"},
        {"password": "signup_access"},
        {"sso": "login"},
    ],
)
async def test_a_level_a_method_cannot_have_is_refused(client, as_admin, body):
    response = await client.patch("/api/settings/access", headers=as_admin, json=body)

    assert response.status_code == 422


async def test_open_sessions_go_on_when_their_method_is_turned_off(client, db, make_user, as_admin):
    user = await make_user("ana@example.com", **CODE)
    session = await sessions.issue(db, user)

    await client.patch("/api/settings/access", headers=as_admin, json={"otp": "off"})

    client.cookies.set("refresh_token", session.refresh_token, path="/api/auth")
    assert (await client.post("/api/auth/refresh")).status_code == 200


# ---- the last administrator ----


async def _other_admin(make_user, **fields):
    return await make_user("other@example.com", role=Role.admin, **fields)


async def test_the_table_cannot_leave_the_administrators_out(client, db, make_user, as_admin):
    await _other_admin(make_user, **CODE, is_active=False)

    response = await client.patch(
        "/api/settings/access", headers=as_admin, json={"password": "off"}
    )

    assert _error(response) == (409, "last_admin")
    assert (await accounts.sign_in_levels(db))["password"] is Level.login


async def test_the_table_can_when_another_administrator_uses_another_method(
    client, make_user, as_admin
):
    await _other_admin(make_user, **CODE)

    response = await client.patch(
        "/api/settings/access", headers=as_admin, json={"password": "off"}
    )

    assert response.status_code == 200


async def test_an_administrator_without_a_password_yet_does_not_count(client, make_user, as_admin):
    await _other_admin(make_user, password=None, **UNFINISHED)

    response = await client.patch(
        "/api/settings/access", headers=as_admin, json={"password": "off"}
    )

    assert _error(response) == (409, "last_admin")


@pytest.mark.parametrize("change", [{"role": "user"}, {"is_active": False}])
async def test_the_only_one_able_to_sign_in_is_kept(client, allow, make_user, change):
    """The one who acts has a session, but could not sign in again: codes are off."""
    acting = await make_user("acting@example.com", role=Role.admin, **CODE)
    able = await make_user("able@example.com", role=Role.admin)
    await allow(otp="off")

    response = await client.patch(f"/api/users/{able.id}", headers=_headers(acting), json=change)

    assert _error(response) == (409, "last_admin")


async def test_the_only_one_cannot_be_left_without_a_password(client, db, make_user):
    only = await make_user("only@example.com", role=Role.admin, **CODE)
    only_id = only.id

    response = await client.patch(
        f"/api/users/{only_id}", headers=_headers(only), json={"auth_method": "password"}
    )

    assert _error(response) == (409, "last_admin")
    assert (await _stored(db, only_id)).auth_method is AuthMethod.otp
    assert sender.outbox == []


async def test_the_only_one_able_to_sign_in_is_not_deleted(client, db, allow, make_user):
    acting = await make_user("acting@example.com", role=Role.admin, **CODE)
    able = await make_user("able@example.com", role=Role.admin)
    await allow(otp="off")
    able_id = able.id

    response = await client.delete(f"/api/users/{able_id}", headers=_headers(acting))

    assert _error(response) == (409, "last_admin")
    assert await _stored(db, able_id) is not None


REMOVALS = {
    "role": lambda other: ("patch", f"/api/users/{other}", {"role": "user"}),
    "active": lambda other: ("patch", f"/api/users/{other}", {"is_active": False}),
    "method": lambda other: ("patch", f"/api/users/{other}", {"auth_method": "password"}),
}


async def _at_once(client, a, change_a, b, change_b) -> None:
    """Both administrators act at the same moment: whatever wins, one can still sign in."""
    responses = await asyncio.gather(
        *(
            client.request(method, path, headers=_headers(who), json=body)
            for who, (method, path, body) in ((a, change_a), (b, change_b))
        )
    )

    assert {r.status_code for r in responses} <= {200, 403, 409}
    async with get_sessionmaker()() as fresh:
        assert await accounts._an_administrator_can_sign_in(fresh)


@pytest.mark.parametrize("second", list(REMOVALS))
@pytest.mark.parametrize("first", list(REMOVALS))
async def test_two_administrators_at_once_leave_one_able(client, make_user, first, second):
    """Both use codes; each takes the other out."""
    a = await make_user("a@example.com", role=Role.admin, **CODE)
    b = await make_user("b@example.com", role=Role.admin, **CODE)

    await _at_once(client, a, REMOVALS[first](b.id), b, REMOVALS[second](a.id))


def _turn_off(method):
    return "patch", "/api/settings/access", {method: "off"}


# What the one with a code (a) and the one with a password (b) do. Each change alone leaves somebody
# able to sign in; both together would leave nobody.
WITH_THE_TABLE = {
    "role, table": lambda a, b: (REMOVALS["role"](b), _turn_off("otp")),
    "active, table": lambda a, b: (REMOVALS["active"](b), _turn_off("otp")),
    "method, table": lambda a, b: (
        ("patch", f"/api/users/{b}", {"auth_method": "otp"}),
        _turn_off("otp"),
    ),
    "table, role": lambda a, b: (_turn_off("password"), REMOVALS["role"](a)),
    "table, active": lambda a, b: (_turn_off("password"), REMOVALS["active"](a)),
    "table, method": lambda a, b: (_turn_off("password"), REMOVALS["method"](a)),
    "table, table": lambda a, b: (_turn_off("password"), _turn_off("otp")),
}


@pytest.mark.parametrize("pair", list(WITH_THE_TABLE))
async def test_a_method_turned_off_while_the_other_changes_leaves_one_able(client, make_user, pair):
    a = await make_user("a@example.com", role=Role.admin, **CODE)
    b = await make_user("b@example.com", role=Role.admin)
    change_a, change_b = WITH_THE_TABLE[pair](a.id, b.id)

    await _at_once(client, a, change_a, b, change_b)


@pytest.mark.parametrize("who", ["a", "b"])
@pytest.mark.parametrize("pair", list(WITH_THE_TABLE))
async def test_each_of_those_changes_alone_is_accepted(client, make_user, pair, who):
    a = await make_user("a@example.com", role=Role.admin, **CODE)
    b = await make_user("b@example.com", role=Role.admin)
    changes = dict(zip("ab", WITH_THE_TABLE[pair](a.id, b.id), strict=True))
    method, path, body = changes[who]

    acting = {"a": a, "b": b}[who]
    response = await client.request(method, path, headers=_headers(acting), json=body)

    assert response.status_code == 200


# ---- approving and rejecting ----


async def test_approving_lets_the_person_in_and_tells_them(client, db, make_user, as_admin):
    user = await make_user("ana@example.com", first_name="Ana", language="gl", **CODE, **WAITING)

    response = await client.post(f"/api/users/{user.id}/approve", headers=as_admin)

    body = response.json()
    assert (body["state"], body["requested_at"], body["link_sent"]) == ("active", None, None)
    [message] = sender.outbox
    assert (message["To"], message["Subject"]) == ("ana@example.com", "Xa podes usar nexusHome")


async def test_approving_a_password_account_without_one_sends_the_link(client, make_user, as_admin):
    user = await make_user("ana@example.com", password=None, **WAITING)

    response = await client.post(f"/api/users/{user.id}/approve", headers=as_admin)

    assert (response.json()["state"], response.json()["link_sent"]) == ("unfinished", True)
    assert link_token(sender.outbox[0])


async def test_a_mail_server_that_fails_does_not_undo_an_approval(
    client, db, make_user, as_admin, broken_mail, caplog
):
    user_id = (await make_user("ana@example.com", **CODE, **WAITING)).id

    response = await client.post(f"/api/users/{user_id}/approve", headers=as_admin)

    assert response.status_code == 200
    assert (await _stored(db, user_id)).state is AccountState.active
    assert f"user {user_id}" in caplog.text
    assert "ana@example.com" not in caplog.text


async def test_rejecting_deletes_the_account(client, db, make_user, as_admin):
    user_id = (await make_user("ana@example.com", **CODE, **WAITING)).id

    response = await client.post(f"/api/users/{user_id}/reject", headers=as_admin)

    assert response.status_code == 204
    assert await _stored(db, user_id) is None


@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize("fields", [{}, UNFINISHED, {"is_active": False}])
async def test_only_a_waiting_account_is_approved_or_rejected(
    client, db, make_user, as_admin, action, fields
):
    user_id = (await make_user("ana@example.com", **CODE, **fields)).id

    response = await client.post(f"/api/users/{user_id}/{action}", headers=as_admin)

    assert _error(response) == (404, "user_not_found")
    assert await _stored(db, user_id) is not None


async def test_approving_and_rejecting_at_once_do_one_of_them(client, db, make_user, as_admin):
    user_id = (await make_user("ana@example.com", **CODE, **WAITING)).id

    approved, rejected = await asyncio.gather(
        client.post(f"/api/users/{user_id}/approve", headers=as_admin),
        client.post(f"/api/users/{user_id}/reject", headers=as_admin),
    )

    assert (approved.status_code, rejected.status_code) in ((200, 404), (404, 204))
    assert (await _stored(db, user_id) is not None) is (approved.status_code == 200)


# ---- changing an account ----


async def _patch(client, user_id, headers, **changes):
    return await client.patch(f"/api/users/{user_id}", headers=headers, json=changes)


async def test_another_email_voids_the_codes_sent_to_the_old_one(client, db, make_user, as_admin):
    user = await make_user("ana@example.com", **CODE)
    code = await otp.issue_code(db, user)

    response = await _patch(client, user.id, as_admin, email=" New@Example.com ")

    assert response.json()["email"] == "new@example.com"
    assert await db.scalar(select(func.count()).select_from(LoginCode)) == 0
    refused = await client.post(
        "/api/auth/login/verify", json={"email": "new@example.com", "code": code}
    )
    assert _error(refused) == (400, "invalid_credentials")


async def test_the_email_of_another_account_is_taken_and_nothing_is_saved(
    client, db, make_user, as_admin
):
    await make_user("bea@example.com")
    user_id = (await make_user("ana@example.com", first_name="Ana")).id

    response = await _patch(client, user_id, as_admin, first_name="Other", email="bea@example.com")

    assert _error(response) == (409, "email_taken")
    assert (await _stored(db, user_id)).first_name == "Ana"


async def test_the_email_of_a_registration_nobody_proved_is_free(client, make_user, as_admin):
    await make_user("bea@example.com", **CODE, **UNFINISHED)
    user = await make_user("ana@example.com")

    response = await _patch(client, user.id, as_admin, email="bea@example.com")

    assert response.json()["email"] == "bea@example.com"


async def test_a_new_email_of_an_account_without_a_password_gets_another_link(
    client, make_user, as_admin
):
    user = await make_user("ana@example.com", password=None, **UNFINISHED)

    response = await _patch(client, user.id, as_admin, email="new@example.com")
    again = await _patch(client, user.id, as_admin, first_name="Ana")

    assert (response.json()["link_sent"], again.json()["link_sent"]) == (True, None)
    assert [m["To"] for m in sender.outbox] == ["new@example.com"]


@pytest.mark.parametrize(
    ("fields", "state", "link_sent"),
    [
        ({}, "unfinished", True),
        (UNFINISHED, "unfinished", True),
        (WAITING, "waiting", None),
        ({"is_active": False}, "deactivated", None),
    ],
)
async def test_moving_to_a_password(client, db, make_user, as_admin, fields, state, link_sent):
    user = await make_user("ana@example.com", **CODE, **fields)
    await sessions.issue(db, user)

    response = await _patch(client, user.id, as_admin, auth_method="password")

    body = response.json()
    assert (body["auth_method"], body["state"], body["link_sent"]) == (
        "password",
        state,
        link_sent,
    )
    assert len(sender.outbox) == (1 if link_sent else 0)
    assert await _live_sessions(db, user.id) == 0


@pytest.mark.parametrize("fields", [{}, UNFINISHED | {"password": None}])
async def test_moving_to_a_code_works_at_once(client, db, make_user, as_admin, fields):
    user = await make_user("ana@example.com", setup_pending=True, **fields)
    user_id = user.id
    await sessions.issue(db, user)

    response = await _patch(client, user_id, as_admin, auth_method="otp")

    assert (response.json()["state"], response.json()["link_sent"]) == ("active", None)
    stored = await _stored(db, user_id)
    assert (stored.password_hash, stored.setup_pending) == (None, False)
    assert await _live_sessions(db, user_id) == 0


async def test_the_same_method_changes_nothing(client, db, make_user, as_admin):
    user_id = (await make_user("ana@example.com")).id

    await _patch(client, user_id, as_admin, auth_method="password")

    assert (await _stored(db, user_id)).password_hash is not None


async def test_moving_to_a_method_that_is_off(client, db, allow, make_user, as_admin):
    await allow(otp="off")
    user_id = (await make_user("ana@example.com")).id

    response = await _patch(client, user_id, as_admin, auth_method="otp")

    assert _error(response) == (409, "method_off")
    assert (await _stored(db, user_id)).password_hash is not None


async def test_without_a_mail_server_nothing_changes(client, db, make_user, as_admin, no_mail):
    user_id = (await make_user("ana@example.com", **CODE)).id

    response = await _patch(client, user_id, as_admin, auth_method="password", first_name="Ana")

    assert _error(response) == (503, "email_not_configured")
    stored = await _stored(db, user_id)
    assert (stored.auth_method, stored.first_name) == (AuthMethod.otp, "")


@pytest.mark.parametrize(
    ("fields", "state", "link_sent"),
    [
        (CODE, "active", None),
        ({}, "active", None),
        ({"password": None}, "unfinished", True),
    ],
)
@pytest.mark.parametrize("start", [WAITING, {"is_active": False}])
async def test_activating(client, make_user, as_admin, fields, state, link_sent, start):
    user = await make_user("ana@example.com", **fields, **start)

    response = await _patch(client, user.id, as_admin, is_active=True)

    assert (response.json()["state"], response.json()["link_sent"]) == (state, link_sent)
    told = start is WAITING or link_sent
    assert len(sender.outbox) == (1 if told else 0)


@pytest.mark.parametrize("start", [WAITING, UNFINISHED])
async def test_deactivating_somebody_not_in_yet(client, make_user, as_admin, start):
    user = await make_user("ana@example.com", **CODE, **start)

    response = await _patch(client, user.id, as_admin, is_active=False)

    assert (response.json()["state"], response.json()["requested_at"]) == ("deactivated", None)


# ---- sending the link again ----


@pytest.mark.parametrize("fields", [{}, UNFINISHED | {"password": None}])
async def test_send_link(client, make_user, as_admin, fields):
    user = await make_user("ana@example.com", **fields)

    response = await client.post(f"/api/users/{user.id}/send-link", headers=as_admin)

    assert response.status_code == 204
    used = await client.post(
        "/api/auth/password-link",
        json={"token": link_token(sender.outbox[0]), "password": "a brand new one"},
    )
    assert used.status_code == 200


@pytest.mark.parametrize("fields", [CODE, WAITING, {"is_active": False}])
async def test_there_is_no_link_for_an_account_that_cannot_use_it(
    client, make_user, as_admin, fields
):
    user = await make_user("ana@example.com", **fields)

    response = await client.post(f"/api/users/{user.id}/send-link", headers=as_admin)

    assert _error(response) == (409, "no_link")


async def test_send_link_refusals(client, allow, make_user, as_admin, broken_mail):
    user = await make_user("ana@example.com")
    path = f"/api/users/{user.id}/send-link"

    assert _error(await client.post(path, headers=as_admin)) == (503, "email_failed")
    await allow(password="off")
    assert _error(await client.post(path, headers=as_admin)) == (409, "method_off")
    missing = await client.post("/api/users/999999/send-link", headers=as_admin)
    assert _error(missing) == (404, "user_not_found")


async def test_send_link_needs_a_mail_server(client, make_user, as_admin, no_mail):
    user = await make_user("ana@example.com")

    response = await client.post(f"/api/users/{user.id}/send-link", headers=as_admin)

    assert _error(response) == (503, "email_not_configured")


async def test_send_link_is_limited(client, make_user, as_admin, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    user = await make_user("ana@example.com")
    path = f"/api/users/{user.id}/send-link"
    for _ in range(20):
        await client.post(path, headers=as_admin)

    assert _error(await client.post(path, headers=as_admin)) == (429, "rate_limited")
