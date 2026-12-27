"""Signing in with the NAS: the trip, who comes in, and linking an account that exists."""

import asyncio
import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, update

from app.auth import oidc, sessions
from app.auth.models import LoginCode, RefreshToken
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.errors import AppError
from app.core.security import create_access_token, read_signed, sign
from app.emails import sender
from app.users import accounts
from app.users.models import AccountState, AuthMethod, ExternalIdentity, Level, Role, User
from tests import test_oidc_core as core
from tests.helpers import auth, last_code

START = "/api/auth/oidc/start"
CALLBACK = "/api/auth/oidc/callback"
EMAIL = "ana@example.com"
PASSWORD = "correct horse battery"
STATES = {
    "active": {"is_active": True},
    "waiting": {"is_active": False, "approval_requested_at": datetime(2026, 12, 1, tzinfo=UTC)},
    "deactivated": {"is_active": False},
    "unfinished": {"is_active": False, "signup_pending": True},
}


@pytest.fixture
def provider(app, monkeypatch):
    """A NAS that is set up, behind `requests`."""
    settings = get_settings()
    monkeypatch.setattr(settings, "oidc_discovery_url", core.CONFIG.discovery_url)
    monkeypatch.setattr(settings, "oidc_client_id", core.CONFIG.client_id)
    monkeypatch.setattr(settings, "oidc_client_secret", core.CONFIG.client_secret)
    monkeypatch.setattr(settings, "oidc_provider_name", "Ana's NAS")
    monkeypatch.setattr(settings, "site_url", "https://home.example.com/")
    oidc._client.cache_clear()
    fake = core.FakeProvider()
    with patch("app.oidc_core.client.requests.request", fake):
        yield fake
    oidc._client.cache_clear()


@pytest.fixture
async def other_browser(app):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


class Nas:
    """What a person does in a browser: leaves for the NAS and comes back."""

    def __init__(self, provider):
        self.provider = provider

    async def leave(self, client) -> dict:
        response = await client.get(START)
        assert response.status_code == 302
        query = parse_qs(urlsplit(response.headers["location"]).query)
        return {name: values[0] for name, values in query.items()}

    def sign(self, query, **claims) -> None:
        signer = SimpleNamespace(provider=self.provider)
        signer.claims = lambda **changes: core.ClientTest.claims(None, **changes)
        core.ClientTest.sign(signer, **{"email": EMAIL, **claims, "nonce": query["nonce"]})

    async def come_back(self, client, query, **claims):
        self.sign(query, **claims)
        return await client.get(CALLBACK, params={"code": "the-code", "state": query["state"]})

    async def sign_in(self, client, **claims):
        return await self.come_back(client, await self.leave(client), **claims)


@pytest.fixture
def nas(provider):
    return Nas(provider)


@pytest.fixture
def member(db, make_user):
    """An SSO account that the claims of `nas.sign_in` belong to."""

    async def make(state="active", email=EMAIL, subject="ana", **fields) -> User:
        user = await make_user(
            email, auth_method=AuthMethod.sso, password=None, **STATES[state], **fields
        )
        db.add(
            ExternalIdentity(user_id=user.id, issuer=core.ISSUER, subject=subject, username="ana.n")
        )
        await db.commit()
        return user

    return make


def _cookies(response) -> dict[str, str]:
    """name → the whole header, for each cookie the answer sets."""
    return {h.split("=", 1)[0]: h for h in response.headers.get_list("set-cookie")}


def _assert_result(response, result: str) -> None:
    assert (response.status_code, response.headers["location"]) == (302, f"/login?sso={result}")
    assert response.headers["cache-control"] == "no-store"
    cookies = _cookies(response)
    assert ("refresh_token" in cookies) == (result == "done")
    # The trip is over; what may remain is to link the account.
    assert ("Max-Age=0" in cookies[oidc.COOKIE]) == (result != "link")


async def _users(db) -> list[User]:
    db.expire_all()
    return list(await db.scalars(select(User).order_by(User.id)))


async def _the_user(db) -> User:
    (user,) = await _users(db)
    return user


async def _identities(db) -> list[ExternalIdentity]:
    db.expire_all()
    return list(await db.scalars(select(ExternalIdentity)))


def _error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


# ---- leaving ----


async def test_start_goes_to_the_provider_with_a_cookie_only_for_the_way_back(client, provider):
    response = await client.get(START)

    assert response.status_code == 302
    assert response.headers["location"].startswith(f"{core.ISSUER}/authorize?")
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query["redirect_uri"] == ["https://home.example.com/api/auth/oidc/callback"]
    assert response.headers["cache-control"] == "no-store"
    attributes = _cookies(response)[oidc.COOKIE].split("; ")[1:]
    assert set(attributes) == {"HttpOnly", "Max-Age=600", "Path=/api/auth/oidc", "SameSite=lax"}


async def test_the_cookie_is_secure_where_the_others_are(client, provider, monkeypatch):
    monkeypatch.setattr(get_settings(), "cookie_secure", True)

    assert "; Secure" in _cookies(await client.get(START))[oidc.COOKIE]


async def test_the_provider_does_not_answer(client, provider):
    await client.get(START)  # it did a moment ago
    provider.answers[core.CONFIG.discovery_url] = requests.ConnectionError()

    _assert_result(await client.get(START), "unavailable")


async def test_too_many_trips_from_one_address(client, provider, monkeypatch):
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    monkeypatch.setattr(ratelimit.OIDC_IP, "limit", 1)

    assert (await client.get(START)).headers["location"].startswith("https")
    _assert_result(await client.get(START), "limited")
    _assert_result(await client.get(CALLBACK), "limited")


@pytest.mark.parametrize("path", [START, CALLBACK])
async def test_there_is_no_trip_without_a_provider(client, path):
    assert _error(await client.get(path)) == (404, "not_found")


async def test_no_trip_when_an_administrator_turned_it_off(client, nas, member, allow):
    await member()
    query = await nas.leave(client)
    await allow(sso="off")

    _assert_result(await client.get(START), "off")
    _assert_result(await nas.come_back(client, query), "off")


async def test_config_names_the_provider_while_it_is_on(client, provider, allow):
    assert (await client.get("/api/auth/config")).json()["sso_name"] == "Ana's NAS"

    await allow(sso="off")

    assert (await client.get("/api/auth/config")).json()["sso_name"] is None


@pytest.mark.parametrize(
    ("env", "setting", "allowed"),
    [("development", False, True), ("production", False, False), ("production", True, True)],
)
def test_http_is_for_development_and_tests(provider, monkeypatch, env, setting, allowed):
    monkeypatch.setattr(get_settings(), "env", env)
    monkeypatch.setattr(get_settings(), "oidc_allow_http", setting)
    assert oidc.client().config.allow_http is allowed


async def test_no_transaction_waits_for_the_provider(client, provider, db):
    """A NAS that takes its time must not hold connections in a transaction."""
    from sqlalchemy import text

    query = text(
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
        " AND state = 'idle in transaction' AND pid <> pg_backend_pid()"
    )
    loop = asyncio.get_running_loop()
    seen = []

    def slow(*args, **kwargs):
        seen.append(asyncio.run_coroutine_threadsafe(db.scalar(query), loop).result(5))
        return provider(*args, **kwargs)

    with patch("app.oidc_core.client.requests.request", slow):
        await Nas(provider).sign_in(client)

    assert seen
    assert set(seen) == {0}


# ---- coming back: what must not be believed. The account exists, so a check that did not run would
# end in a session.


async def test_control_the_same_return_untouched_signs_in(client, nas, member):
    await member()
    _assert_result(await nas.sign_in(client), "done")


async def test_a_return_in_another_browser(client, other_browser, nas, member):
    await member()
    _assert_result(await nas.come_back(other_browser, await nas.leave(client)), "failed")


@pytest.mark.parametrize("swapped", ["state", "nonce"])
async def test_a_return_of_another_sign_in(client, other_browser, nas, member, swapped):
    await member()
    mine, theirs = await nas.leave(client), await nas.leave(other_browser)

    _assert_result(await nas.come_back(client, {**mine, swapped: theirs[swapped]}), "failed")


async def test_a_replayed_return(client, nas, member):
    await member()
    query = await nas.leave(client)
    _assert_result(await nas.come_back(client, query), "done")
    _assert_result(await nas.come_back(client, query), "failed")


def _put_cookie(client, value) -> None:
    client.cookies.delete(oidc.COOKIE, path=oidc.COOKIE_PATH)
    client.cookies.set(oidc.COOKIE, value, domain="test.local", path=oidc.COOKIE_PATH)


def _cookie(client) -> str:
    return client.cookies.get(oidc.COOKIE, path=oidc.COOKIE_PATH)


async def test_control_a_cookie_put_back_as_it_was(client, nas, member):
    await member()
    query = await nas.leave(client)
    _put_cookie(client, _cookie(client))

    _assert_result(await nas.come_back(client, query), "done")


@pytest.mark.parametrize("change", ["altered", "expired", "other purpose"])
async def test_a_cookie_that_is_not_the_one_of_this_trip(client, nas, member, change):
    await member()
    query = await nas.leave(client)
    raw = _cookie(client)
    claims = read_signed(oidc.FLOW, raw)
    head, body, signature = raw.split(".")
    _put_cookie(
        client,
        {
            "altered": f"{head}.{body}.{signature[::-1]}",
            "expired": sign(oidc.FLOW, claims, -1),
            "other purpose": sign(oidc.LINK, claims, 600),
        }[change],
    )

    _assert_result(await nas.come_back(client, query), "failed")


async def test_the_person_cancels(client, nas, member):
    await member()
    query = await nas.leave(client)
    params = {"error": "access_denied", "state": query["state"]}

    _assert_result(await client.get(CALLBACK, params=params), "failed")


async def test_a_return_with_nothing(client, nas):
    await nas.leave(client)
    _assert_result(await client.get(CALLBACK), "failed")


@pytest.mark.parametrize(
    ("answer", "result"),
    [((400, {"error": "invalid_grant"}), "failed"), (requests.Timeout(), "unavailable")],
)
async def test_the_provider_refuses_the_code_or_goes_down(client, nas, member, answer, result):
    await member()
    query = await nas.leave(client)
    nas.provider.answers[core.METADATA["token_endpoint"]] = answer

    _assert_result(await nas.come_back(client, query), result)


# ---- somebody who already has an SSO account ----


async def test_a_member_signs_in(client, db, nas, member):
    await member()

    _assert_result(await nas.sign_in(client), "done")

    assert (await _the_user(db)).last_login_at is not None
    assert sender.outbox == []
    # What the sign-in screen does next: the cookie is a session of that account.
    session = (await client.post("/api/auth/refresh")).json()
    me = await client.get("/api/auth/me", headers=auth(session["access_token"]))
    assert (me.json()["email"], me.json()["auth_method"]) == (EMAIL, "sso")


@pytest.mark.parametrize(("state", "result"), [("waiting", "pending"), ("deactivated", "denied")])
async def test_a_member_by_state(client, nas, member, state, result):
    await member(state)
    _assert_result(await nas.sign_in(client), result)


async def test_an_account_deactivated_while_it_signs_in_keeps_no_session(
    client, db, nas, member, as_admin
):
    """The account is locked from the moment it is found: the deactivation waits, and then ends the
    session that was being opened."""
    user = await member()
    real, held, go_on = oidc.open_session, asyncio.Event(), asyncio.Event()

    async def slowly(*args):
        held.set()
        await go_on.wait()
        return await real(*args)

    with patch.object(oidc, "open_session", slowly):
        signed_in = asyncio.create_task(nas.sign_in(client))
        await asyncio.wait_for(held.wait(), 5)
        change = client.patch(f"/api/users/{user.id}", headers=as_admin, json={"is_active": False})
        deactivated = asyncio.create_task(change)
        await asyncio.sleep(0.3)
        waited = not deactivated.done()
        go_on.set()  # before any assert: what is held would hang the test
        signed_in, deactivated = await signed_in, await deactivated

    assert waited
    _assert_result(signed_in, "done")
    assert deactivated.status_code == 200
    live = select(func.count()).where(
        RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None)
    )
    assert await db.scalar(live) == 0


async def test_the_email_is_compared_without_case(client, nas, member):
    await member()
    _assert_result(await nas.sign_in(client, email=" ANA@Example.com"), "done")


async def test_another_email_is_refused_until_it_changes_here(client, db, nas, member):
    # Also what stops somebody who was given the username of another person.
    await member()
    _assert_result(await nas.sign_in(client, email="new@example.com"), "email_changed")
    assert len(await _users(db)) == 1

    await db.execute(update(User).values(email="new@example.com"))
    await db.commit()

    _assert_result(await nas.sign_in(client, email="new@example.com"), "done")


async def test_the_same_subject_of_another_provider_is_somebody_else(client, db, nas, member):
    await member()
    await db.execute(update(ExternalIdentity).values(issuer="https://other.example.com"))
    await db.commit()

    _assert_result(await nas.sign_in(client), "email_taken")


@pytest.mark.parametrize("method", ["otp", "password"])
async def test_an_account_that_uses_another_method_now(client, db, nas, member, method):
    await member()
    await db.execute(update(User).values(auth_method=method))
    await db.commit()

    _assert_result(await nas.sign_in(client), "link")
    _assert_result(await nas.sign_in(client, email="new@example.com"), "email_taken")


# ---- somebody new ----


@pytest.mark.parametrize(
    ("level", "result", "state"),
    [
        (None, "pending", AccountState.waiting),
        ("signup", "pending", AccountState.waiting),
        ("signup_access", "done", AccountState.active),
    ],
)
async def test_a_new_person_registers(client, db, nas, allow, level, result, state):
    if level:
        await allow(sso=level)

    _assert_result(await nas.sign_in(client, email="Ana@Example.com"), result)

    user = await _the_user(db)
    assert (user.email, user.auth_method, user.state) == (EMAIL, AuthMethod.sso, state)
    assert (user.role, user.password_hash) == (Role.user, None)
    user_id, asked = user.id, user.approval_requested_at
    (identity,) = await _identities(db)
    assert identity.user_id == user_id
    assert (identity.issuer, identity.subject, identity.username) == (core.ISSUER, "ana", "ana")
    assert sender.outbox == []
    # The same person again is known, and asks for nothing new.
    _assert_result(await nas.sign_in(client), result)
    assert (await _the_user(db)).approval_requested_at == asked


async def test_nobody_new_when_registering_is_closed(client, db, nas, allow):
    await allow(sso="login")

    _assert_result(await nas.sign_in(client), "no_account")

    assert await _users(db) == []


@pytest.mark.parametrize("level", ["login", "signup", "signup_access"])
@pytest.mark.parametrize("method", list(AuthMethod))
@pytest.mark.parametrize("state", ["active", "waiting", "deactivated"])
async def test_the_email_of_another_account_opens_and_changes_nothing(
    client, db, nas, allow, make_user, level, method, state
):
    await allow(sso=level)
    user = await make_user(EMAIL, auth_method=method, **STATES[state])

    can_link = state == "active" and method != "sso"
    _assert_result(await nas.sign_in(client), "link" if can_link else "email_taken")

    assert await _identities(db) == []
    after = await _the_user(db)
    assert (after.id, after.auth_method, after.state) == (user.id, method, state)


async def test_an_unproven_registration_does_not_hold_the_email(client, db, nas, allow, make_user):
    squatter = await make_user(
        EMAIL, auth_method=AuthMethod.otp, password=None, **STATES["unfinished"]
    )
    await allow(sso="login")
    _assert_result(await nas.sign_in(client), "no_account")
    assert (await _the_user(db)).id == squatter.id

    await allow(sso="signup")
    _assert_result(await nas.sign_in(client), "pending")

    assert (await _the_user(db)).auth_method is AuthMethod.sso


async def test_an_account_that_waits_for_its_password_holds_the_email(client, nas, make_user):
    await make_user(EMAIL, password=None, **STATES["unfinished"])
    _assert_result(await nas.sign_in(client), "email_taken")


@pytest.mark.parametrize("email", [..., "", "not an email", f"{'a' * 250}@example.com"])
async def test_no_usable_email(client, db, nas, email):
    _assert_result(await nas.sign_in(client, email=email), "no_email")
    assert await _users(db) == []


async def test_an_email_the_column_cannot_hold(monkeypatch):
    monkeypatch.setattr(oidc, "EMAIL_MAX", len(EMAIL) - 1)
    assert oidc._usable_email(EMAIL) is None


async def test_the_account_speaks_the_language_of_the_browser(client, db, nas):
    client.headers["Accept-Language"] = "gl-ES,es;q=0.8"
    await nas.sign_in(client)

    assert (await _the_user(db)).language == "gl"


async def test_a_long_username_is_cut(client, db, nas):
    await nas.sign_in(client, username="ñ" * 5000)
    (identity,) = await _identities(db)
    assert identity.username == "ñ" * 255


async def test_no_code_token_email_or_secret_in_the_logs(client, nas, make_user, caplog):
    await make_user("bea@example.com", auth_method=AuthMethod.otp, password=None)
    caplog.set_level(logging.DEBUG)

    _assert_result(await nas.sign_in(client), "pending")
    token = nas.provider.token
    _assert_result(await nas.sign_in(client, sub="bea", email="bea@example.com"), "link")
    cookie = _cookie(client)
    await client.post("/api/auth/oidc/link/start")
    code = last_code("bea@example.com")
    assert (await client.post("/api/auth/oidc/link", json={"code": code})).status_code == 200
    nas.provider.answers[core.METADATA["token_endpoint"]] = (400, {"error": "invalid_grant"})
    _assert_result(await nas.sign_in(client), "failed")

    # The test client logs the addresses it asks for: not what the platform writes.
    ours = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("app."))
    assert "SSO sign-in: pending" in ours
    assert "SSO linked" in ours
    secrets = ("the-code", token, cookie, code, "@example.com", core.CONFIG.client_secret)
    assert [secret for secret in secrets if secret in ours] == []


# ---- at the same time ----


async def test_the_same_new_person_in_two_tabs(app, client, other_browser, db, nas, allow):
    """Both callbacks really run at once; each tab has its own token."""
    await allow(sso="signup_access")
    for attempt in range(5):
        await db.execute(delete(User))
        await db.commit()
        browsers = (client, other_browser)
        queries = [await nas.leave(browser) for browser in browsers]
        tokens = {}
        for query in queries:
            nas.sign(query)
            tokens[query["state"]] = nas.provider.token

        def answer(method, url, tokens=tokens, **kwargs):
            if url == core.METADATA["token_endpoint"]:
                nas.provider.answers[url] = (200, {"id_token": tokens[kwargs["data"]["code"]]})
                response = nas.provider(method, url, **kwargs)
                del nas.provider.answers[url]
                return response
            return nas.provider(method, url, **kwargs)

        with patch("app.oidc_core.client.requests.request", answer):
            responses = await asyncio.gather(
                *(
                    browser.get(CALLBACK, params={"code": q["state"], "state": q["state"]})
                    for browser, q in zip(browsers, queries, strict=True)
                )
            )

        assert [r.headers["location"] for r in responses] == ["/login?sso=done"] * 2, attempt
        assert len(await _users(db)) == 1
        assert len(await _identities(db)) == 1


def _meanwhile(happen):
    """Something else is saved between the checks of a registration and its writing."""
    real, done = accounts.register_by_sso, []

    async def register(*args):
        if not done:
            done.append(True)
            await happen()
        return await real(*args)

    return patch.object(accounts, "register_by_sso", register)


async def test_registered_a_moment_ago_in_another_tab(client, db, nas, member, allow):
    await allow(sso="signup_access")
    with _meanwhile(member):
        _assert_result(await nas.sign_in(client), "done")
    assert len(await _users(db)) == 1


async def test_registered_before_the_email_is_looked_at(client, db, nas, member, allow):
    await allow(sso="signup_access")
    real, done = oidc._find, []

    async def find(*args):
        found = await real(*args)
        if not done:
            done.append(await member())
        return found

    with patch.object(oidc, "_find", find):
        _assert_result(await nas.sign_in(client), "done")
    assert len(await _users(db)) == 1


async def test_registered_a_moment_ago_with_another_email(client, db, nas, member):
    with _meanwhile(lambda: member(email="old@example.com")):
        _assert_result(await nas.sign_in(client), "email_changed")
    assert len(await _users(db)) == 1


async def test_somebody_else_took_that_email_a_moment_ago(client, db, nas, make_user):
    with _meanwhile(lambda: make_user(EMAIL)):
        _assert_result(await nas.sign_in(client), "link")
    assert len(await _users(db)) == 1


# ---- linking ----


class Linking:
    """An account that uses a code or a password, whose person comes with SSO."""

    def __init__(self, client, db, nas, make_user):
        self.client, self.db, self.nas, self.make_user = client, db, nas, make_user

    async def arrive(self, method="password", **fields) -> int:
        password = PASSWORD if method == "password" else None
        user = await self.make_user(
            EMAIL, auth_method=AuthMethod(method), password=password, **fields
        )
        self.user_id = user.id
        _assert_result(await self.nas.sign_in(self.client), "link")
        return user.id

    async def start(self):
        return await self.client.post("/api/auth/oidc/link/start")

    async def link(self, **proof):
        return await self.client.post("/api/auth/oidc/link", json=proof)

    async def code(self) -> str:
        assert (await self.start()).json() == {"email": EMAIL, "method": "otp"}
        return last_code(EMAIL)

    async def user(self) -> User:
        self.db.expire_all()
        return await self.db.get(User, self.user_id)

    async def assert_refused(self, response, status, code) -> None:
        assert _error(response) == (status, code)
        assert "refresh_token" not in _cookies(response)
        assert (await self.user()).auth_method is not AuthMethod.sso
        assert await _identities(self.db) == []

    async def assert_linked(self, response) -> None:
        assert response.status_code == 200, response.text
        cookies = _cookies(response)
        assert "refresh_token" in cookies
        assert "Max-Age=0" in cookies[oidc.COOKIE]
        assert response.json()["user"]["auth_method"] == "sso"
        user = await self.user()
        assert (user.auth_method, user.state) == (AuthMethod.sso, AccountState.active)
        assert user.password_hash is None
        (identity,) = await _identities(self.db)
        assert (identity.user_id, identity.issuer, identity.subject, identity.username) == (
            self.user_id,
            core.ISSUER,
            "ana",
            "ana",
        )


@pytest.fixture
def linking(client, db, nas, make_user):
    return Linking(client, db, nas, make_user)


async def test_link_with_the_password(client, nas, linking):
    await linking.arrive()
    assert (await linking.start()).json() == {"email": EMAIL, "method": "password"}
    assert sender.outbox == []
    await linking.assert_refused(await linking.link(password="wrong"), 400, "invalid_credentials")

    await linking.assert_linked(await linking.link(password=PASSWORD))

    # From now on, only the button.
    _assert_result(await nas.sign_in(client), "done")
    login = {"email": EMAIL, "password": PASSWORD}
    response = await client.post("/api/auth/login/verify", json=login)
    assert _error(response) == (400, "method_mismatch")


async def test_link_with_the_code(db, linking):
    await linking.arrive("otp")
    older, code = await linking.code(), await linking.code()
    wrong = "000000" if code != "000000" else "111111"
    await linking.assert_refused(await linking.link(code=wrong), 400, "invalid_credentials")

    await linking.assert_linked(await linking.link(code=code))

    assert await db.scalar(select(func.count()).select_from(LoginCode)) == 0
    assert _error(await linking.link(code=older)) == (400, "expired")  # the cookie is spent


async def test_linking_ends_the_other_sessions(client, db, linking):
    user_id = await linking.arrive()
    old = await sessions.issue(db, await db.get(User, user_id))

    await linking.assert_linked(await linking.link(password=PASSWORD))

    with pytest.raises(AppError):
        await sessions.rotate(db, old.refresh_token)
    assert (await client.post("/api/auth/refresh")).status_code == 200


@pytest.mark.parametrize("method", ["otp", "password"])
async def test_link_whatever_is_allowed_to_the_method_it_leaves(linking, allow, method):
    await allow(**{method: "off"}, sso="login")  # nobody new: this person is not
    await linking.arrive(method)
    proof = {"code": await linking.code()} if method == "otp" else {"password": PASSWORD}

    await linking.assert_linked(await linking.link(**proof))


async def test_an_administrator_goes_on_being_one(linking):
    await linking.arrive(role=Role.admin)
    await linking.assert_linked(await linking.link(password=PASSWORD))
    assert (await linking.user()).role is Role.admin


async def test_link_only_with_what_the_account_uses(linking):
    await linking.arrive("otp")
    await linking.code()
    await linking.assert_refused(await linking.link(password=PASSWORD), 400, "invalid_credentials")
    await linking.assert_refused(await linking.link(), 400, "invalid_request")
    both = await linking.link(password=PASSWORD, code="123456")
    await linking.assert_refused(both, 400, "invalid_request")


async def test_a_code_from_before_the_account_used_a_password(db, linking):
    await linking.arrive("otp")
    code = await linking.code()
    await db.execute(update(User).values(auth_method=AuthMethod.password))
    await db.commit()

    await linking.assert_refused(await linking.link(code=code), 400, "invalid_credentials")


async def test_the_cookie_of_a_long_username_fits_in_a_browser(client, nas, make_user):
    await make_user(EMAIL, password=PASSWORD)
    response = await nas.sign_in(client, username="\N{GRINNING FACE}" * 255)

    _assert_result(response, "link")
    assert len(_cookies(response)[oidc.COOKIE]) < 4096


async def test_wrong_passwords_lock_the_account_as_when_signing_in(linking):
    await linking.arrive()
    for _ in range(get_settings().lockout_attempts):
        await linking.link(password="wrong")

    await linking.assert_refused(await linking.link(password=PASSWORD), 429, "locked")


async def test_a_code_wears_out_as_when_signing_in(linking):
    await linking.arrive("otp")
    code = await linking.code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(get_settings().otp_max_attempts):
        await linking.link(code=wrong)

    await linking.assert_refused(await linking.link(code=code), 400, "invalid_credentials")


@pytest.mark.parametrize("cookie", ["none", "altered", "expired", "of a trip"])
async def test_link_needs_the_cookie_of_this_browser(client, nas, linking, cookie):
    await linking.arrive()
    raw = _cookie(client)
    if cookie == "of a trip":
        await nas.leave(client)
    else:
        claims = read_signed(oidc.LINK, raw)
        value = {"none": "", "altered": raw[:-4], "expired": sign(oidc.LINK, claims, -1)}
        _put_cookie(client, value[cookie])

    await linking.assert_refused(await linking.start(), 400, "expired")
    await linking.assert_refused(await linking.link(password=PASSWORD), 400, "expired")


@pytest.mark.parametrize(
    "change",
    [
        {"is_active": False},
        {"email": "new@example.com"},
        {"setup_pending": True},
    ],
)
async def test_an_account_that_changed_since_the_trip(db, linking, change):
    await linking.arrive()
    await db.execute(update(User).values(**change))
    await db.commit()

    await linking.assert_refused(await linking.start(), 400, "expired")
    await linking.assert_refused(await linking.link(password=PASSWORD), 400, "expired")


async def test_an_account_deleted_since_the_trip(db, linking):
    await linking.arrive()
    await db.execute(delete(User))
    await db.commit()

    assert _error(await linking.link(password=PASSWORD)) == (400, "expired")


async def test_the_first_administrator_sets_the_account_up_before(client, nas, make_user):
    await make_user(EMAIL, role=Role.admin, setup_pending=True)
    _assert_result(await nas.sign_in(client), "email_taken")


async def test_the_identity_became_of_another_account(db, linking, member):
    await linking.arrive()
    await member(email="other@example.com")

    assert _error(await linking.link(password=PASSWORD)) == (400, "expired")

    user = await linking.user()
    assert user.auth_method is AuthMethod.password
    assert user.password_hash is not None


async def test_link_with_sso_turned_off_meanwhile(linking, allow):
    await linking.arrive()
    await allow(sso="off")

    await linking.assert_refused(await linking.start(), 403, "method_off")
    await linking.assert_refused(await linking.link(password=PASSWORD), 403, "method_off")


async def test_codes_to_one_address_are_limited(linking, monkeypatch):
    await linking.arrive("otp")
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    monkeypatch.setattr(ratelimit.LOGIN_EMAIL, "limit", 1)

    assert (await linking.start()).status_code == 200
    assert _error(await linking.start()) == (429, "rate_limited")


@pytest.mark.parametrize(
    ("path", "limit"),
    [("/api/auth/oidc/link/start", "LOGIN_START_IP"), ("/api/auth/oidc/link", "LOGIN_VERIFY_IP")],
)
async def test_linking_counts_as_signing_in(client, linking, monkeypatch, path, limit):
    await linking.arrive()
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    monkeypatch.setattr(getattr(ratelimit, limit), "limit", 1)

    first, second = [await client.post(path, json={"password": "wrong"}) for _ in range(2)]

    assert first.status_code != 429
    assert _error(second) == (429, "rate_limited")


@pytest.mark.parametrize("first", ["link", "off"])
async def test_sso_turned_off_while_an_administrator_links(client, db, linking, member, first):
    """Whichever goes first, one administrator can always sign in: the other one uses SSO, and codes
    and passwords are on only for the one that links."""
    boss = await member(email="boss@example.com", subject="boss", role=Role.admin)
    await linking.arrive(role=Role.admin)
    headers = auth(create_access_token(boss.id, "admin"))
    held, go_on = asyncio.Event(), asyncio.Event()

    if first == "link":  # it holds its account's lock while the password is checked
        real = oidc.check_password

        async def slowly(*args):
            await real(*args)
            held.set()
            await go_on.wait()

        with patch.object(oidc, "check_password", slowly):
            linked = asyncio.create_task(linking.link(password=PASSWORD))
            await asyncio.wait_for(held.wait(), 5)
            turned_off = asyncio.create_task(_turn_off(client, headers))
            await asyncio.sleep(0.3)
            waited = not turned_off.done()
            go_on.set()  # before any assert: what is held would hang the test
            linked, turned_off = await linked, await turned_off
        assert waited
        assert linked.status_code == 200
        assert _error(turned_off) == (409, "last_admin")
    else:  # it holds every administrator's lock
        real = accounts._an_administrator_can_sign_in

        async def slowly(session):
            answer = await real(session)
            held.set()
            await go_on.wait()
            return answer

        with patch.object(accounts, "_an_administrator_can_sign_in", slowly):
            turned_off = asyncio.create_task(_turn_off(client, headers))
            await asyncio.wait_for(held.wait(), 5)
            linked = asyncio.create_task(linking.link(password=PASSWORD))
            await asyncio.sleep(0.3)
            waited = not linked.done()
            go_on.set()
            linked, turned_off = await linked, await turned_off
        assert waited
        assert turned_off.status_code == 200
        assert _error(linked) == (403, "method_off")
        assert (await linking.user()).auth_method is AuthMethod.password

    async with get_sessionmaker()() as fresh:
        assert await accounts._an_administrator_can_sign_in(fresh)


async def _turn_off(client, headers):
    return await client.patch("/api/settings/access", headers=headers, json={"sso": "off"})


# ---- an SSO account in the rest of the API ----


async def test_the_email_form_sends_an_sso_account_to_the_button(client, provider, member):
    await member()

    response = await client.post("/api/auth/login/start", json={"email": EMAIL})

    assert (response.status_code, response.json()) == (200, {"method": "sso"})
    assert sender.outbox == []


@pytest.mark.parametrize("proof", [{"code": "123456"}, {"password": PASSWORD}])
async def test_neither_a_code_nor_a_password_opens_an_sso_account(client, provider, member, proof):
    await member()

    response = await client.post("/api/auth/login/verify", json={"email": EMAIL, **proof})

    assert _error(response) == (400, "method_mismatch")


async def test_an_sso_account_has_no_password_to_change(client, provider, member):
    user = await member()

    response = await client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "another long password"},
        headers=auth(create_access_token(user.id, "user")),
    )

    assert _error(response) == (400, "method_mismatch")


async def test_an_sso_account_changes_its_door_pin_with_an_emailed_code(client, provider, member):
    user = await member()
    headers = auth(create_access_token(user.id, "user"))
    await client.put("/api/auth/pin", json={"pin": "1234"}, headers=headers)
    for body, code in (
        ({"pin": "5678"}, (403, "proof_required")),
        ({"pin": "5678", "password": PASSWORD}, (400, "method_mismatch")),
    ):
        response = await client.put("/api/auth/pin", json=body, headers=headers)
        assert _error(response) == code

    assert (await client.post("/api/auth/pin/code", headers=headers)).status_code == 204
    body = {"pin": "5678", "code": last_code(EMAIL)}
    response = await client.put("/api/auth/pin", json=body, headers=headers)

    assert (response.status_code, response.json()["pin"]) == (200, "set")


# ---- administrators ----


@pytest.fixture
async def as_admin(make_user):
    admin = await make_user("admin@example.com", role=Role.admin)
    return auth(create_access_token(admin.id, "admin"))


async def test_the_access_table_has_sso_once_it_is_set_up(client, provider, member, as_admin):
    await member()

    before = (await client.get("/api/settings/access", headers=as_admin)).json()
    after = await client.patch(
        "/api/settings/access", headers=as_admin, json={"sso": "signup_access"}
    )

    assert before == {
        "levels": {"sso": "signup", "otp": "login", "password": "login"},
        "accounts": {"sso": 1, "otp": 0, "password": 1},
        "sso_configured": True,
    }
    assert after.json()["levels"]["sso"] == "signup_access"


async def test_sso_without_connection_data_cannot_be_turned_on(client, allow, as_admin):
    await allow(sso="signup")  # it had them once

    response = await client.patch("/api/settings/access", headers=as_admin, json={"sso": "login"})

    assert _error(response) == (422, "sso_not_configured")
    table = (await client.get("/api/settings/access", headers=as_admin)).json()
    assert (table["levels"]["sso"], table["sso_configured"]) == ("off", False)


async def test_administrators_see_the_name_in_the_provider(client, provider, member, as_admin):
    user = await member("waiting")

    page = (await client.get("/api/users", headers=as_admin)).json()
    one = await client.get(f"/api/users/{user.id}", headers=as_admin)
    approved = await client.post(f"/api/users/{user.id}/approve", headers=as_admin)

    names = {item["email"]: item["external_username"] for item in page["items"]}
    assert names == {"admin@example.com": None, EMAIL: "ana.n"}
    assert one.json()["external_username"] == "ana.n"
    assert (approved.json()["external_username"], approved.json()["state"]) == ("ana.n", "active")
    assert [message["To"] for message in sender.outbox] == [EMAIL]  # told that they can enter


async def test_a_rejected_person_can_ask_again(client, db, nas, as_admin):
    await nas.sign_in(client)
    user = await db.scalar(select(User).where(User.email == EMAIL))

    response = await client.post(f"/api/users/{user.id}/reject", headers=as_admin)

    assert response.status_code == 204
    assert await _identities(db) == []
    _assert_result(await nas.sign_in(client), "pending")


async def test_administrators_do_not_create_sso_accounts(client, db, provider, as_admin):
    body = {"email": EMAIL, "auth_method": "sso"}
    response = await client.post("/api/users", headers=as_admin, json=body)

    assert _error(response) == (409, "method_fixed")
    assert len(await _users(db)) == 1


@pytest.mark.parametrize(("start", "end"), [("sso", "otp"), ("sso", "password"), ("otp", "sso")])
async def test_administrators_do_not_move_accounts_to_or_from_sso(
    client, db, provider, member, make_user, as_admin, start, end
):
    if start == "sso":
        user = await member()
    else:
        user = await make_user(EMAIL, auth_method=AuthMethod(start), password=None)
    user_id = user.id

    response = await client.patch(
        f"/api/users/{user_id}", headers=as_admin, json={"auth_method": end, "first_name": "Ana"}
    )

    assert _error(response) == (409, "method_fixed")
    db.expire_all()
    after = await db.get(User, user_id)
    assert (after.auth_method, after.first_name) == (start, "")


async def test_the_rest_of_an_sso_account_can_be_changed(client, provider, member, as_admin):
    user = await member()

    response = await client.patch(
        f"/api/users/{user.id}",
        headers=as_admin,
        json={"auth_method": "sso", "email": "new@example.com", "role": "admin"},
    )

    assert response.status_code == 200
    assert response.json()["email"] == "new@example.com"
    assert response.json()["external_username"] == "ana.n"


async def test_an_sso_account_gets_no_link_to_choose_a_password(client, provider, member, as_admin):
    user = await member()
    response = await client.post(f"/api/users/{user.id}/send-link", headers=as_admin)
    assert _error(response) == (409, "no_link")


@pytest.mark.parametrize("known", [True, False])
async def test_an_sso_administrator_counts_only_with_an_identity(
    client, db, provider, member, make_user, known
):
    boss = await make_user("boss@example.com", role=Role.admin)
    await member(role=Role.admin)
    if not known:
        await db.execute(delete(ExternalIdentity))
        await db.commit()

    headers = auth(create_access_token(boss.id, "admin"))
    response = await client.patch("/api/settings/access", headers=headers, json={"password": "off"})

    assert response.status_code == (200 if known else 409)


async def test_an_sso_administrator_cannot_turn_sso_off_alone(client, provider, member):
    boss = await member(role=Role.admin)
    response = await _turn_off(client, auth(create_access_token(boss.id, "admin")))
    assert _error(response) == (409, "last_admin")


async def test_restoring_an_sso_administrator_forgets_the_identity(client, db, nas, member):
    boss = await member(role=Role.admin)
    session = await sessions.issue(db, boss)

    async with get_sessionmaker()() as fresh:
        restored = await accounts.restore_administrator(fresh, EMAIL)

    assert (restored.auth_method, restored.state) == (
        AuthMethod.password,
        AccountState.unfinished,
    )
    assert await _identities(db) == []
    with pytest.raises(AppError):
        await sessions.rotate(db, session.refresh_token)
    _assert_result(await nas.sign_in(client), "email_taken")  # until they choose the password


async def test_levels_are_by_method(db, provider):
    levels = await accounts.sign_in_levels(db)
    assert levels == {
        AuthMethod.sso: Level.signup,
        AuthMethod.otp: Level.login,
        AuthMethod.password: Level.login,
    }


async def test_deleting_an_account_forgets_its_identity(client, db, provider, member, as_admin):
    user = await member()
    await sessions.issue(db, user)

    assert (await client.delete(f"/api/users/{user.id}", headers=as_admin)).status_code == 204

    assert await _identities(db) == []
    assert await db.scalar(select(func.count()).select_from(RefreshToken)) == 0
