"""Test setup: a dedicated Postgres database, migrated once, emptied between tests."""

import os

# Point the app at the test database before anything reads the settings.
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["ENV"] = "test"
os.environ["BCRYPT_ROUNDS"] = "4"  # fast hashing in tests
os.environ["SECRET_KEY"] = "test-secret-key-with-enough-length-for-hs256"
os.environ["EMAIL_BACKEND"] = "memory"
# The dev and CI containers set SMTP_HOST=mailpit: without this every lifespan test would seed
# email_settings from it. Tests that import set the variables they need.
os.environ["SMTP_HOST"] = ""
# The same for the networks and the address for the boards: tests use the `network` fixture.
os.environ["SCAN_RANGES"] = ""
os.environ["DEVICE_BASE_URL"] = ""
# No NAS to sign in with, whatever the dev stack or .env says: its tests set one up.
os.environ["OIDC_DISCOVERY_URL"] = ""
os.environ["OIDC_CLIENT_ID"] = ""
os.environ["OIDC_CLIENT_SECRET"] = ""
os.environ["OIDC_PROVIDER_NAME"] = ""
os.environ["OIDC_ALLOW_HTTP"] = "false"
os.environ["RATE_LIMIT_ENABLED"] = "false"  # enabled explicitly by the rate-limit tests
os.environ["COOKIE_SECURE"] = "false"  # the test client talks plain http

from collections.abc import AsyncIterator

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import Base, get_engine, get_sessionmaker
from app.core.security import hash_password
from app.main import create_app
from app.users import password_link, service
from app.users.models import AuthMethod, Level, Role, SignInMethod, User


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
async def clean_tables() -> AsyncIterator[None]:
    yield
    tables = ", ".join(f'"{t.name}"' for t in reversed(Base.metadata.sorted_tables))
    if tables:
        async with get_engine().begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def fresh_state():
    """Rate-limit counters and the email outbox are process globals: reset them per test."""
    from app.auth.disposable import blocked_domains
    from app.core import ratelimit
    from app.emails import sender

    for limit in ratelimit.ALL:
        limit.reset()
    sender.outbox.clear()
    from app.devices.bus import bus

    bus.reset()
    from app.devices import updating
    from app.firmware import download, updates

    updating.reset()
    from app.devices import link, push

    push.reset()
    link.reset()
    download.reset()
    updates._tasks.clear()
    blocked_domains.cache_clear()
    ratelimit._trusted_networks.cache_clear()
    yield
    blocked_domains.cache_clear()
    ratelimit._trusted_networks.cache_clear()


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture
async def db() -> AsyncIterator[AsyncSession]:
    async with get_sessionmaker()() as session:
        yield session


@pytest.fixture
def make_user(db):
    """Create a user; password users get `password` hashed. Returns the User."""

    async def make(
        email: str = "user@example.com",
        *,
        role: Role = Role.user,
        is_active: bool = True,
        auth_method: AuthMethod = AuthMethod.password,
        password: str | None = "correct horse battery",
        **fields,
    ) -> User:
        user = User(
            email=email,
            role=role,
            is_active=is_active,
            auth_method=auth_method,
            password_hash=hash_password(password) if password else None,
            **fields,
        )
        db.add(user)
        await db.commit()
        return user

    return make


@pytest.fixture
def allow(db):
    """Set what sign-in methods allow: `await allow(otp="signup")`."""

    async def put(**levels: str) -> None:
        for method, level in levels.items():
            await db.merge(SignInMethod(method=method, level=Level(level)))
        await db.commit()

    return put


@pytest.fixture
def network(db):
    """Set the networks to scan or the address for the boards, as imported ones (revision 0)."""
    from app.devices.models import DeviceNetwork

    async def put(**values) -> None:
        row = await db.get(DeviceNetwork, 1, populate_existing=True)
        if row is None:
            row = DeviceNetwork(id=1, scan_ranges="", device_base_url="")
            db.add(row)
        for name, value in values.items():
            setattr(row, name, value)
        await db.commit()

    return put


@pytest.fixture(autouse=True)
def lan(monkeypatch):
    """The boards the backend can reach: none until a test adds one (tests/fakeboard.py)."""
    from app.devices import client
    from tests.fakeboard import Lan

    network = Lan()
    monkeypatch.setattr(client, "transport", network.transport())
    client.reset_locks()
    yield network
    client.reset_locks()


@pytest.fixture(autouse=True)
def no_github(monkeypatch):
    """No test reaches GitHub (tests that need it set a transport)."""
    import httpx

    from app.core.config import get_settings
    from app.firmware import sync

    def refuse(request):
        raise httpx.ConnectError("no network in tests", request=request)

    monkeypatch.setattr(sync, "transport", httpx.MockTransport(refuse))
    monkeypatch.setattr(sync, "_etag", {})
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def no_mail(app, monkeypatch):
    """A platform without a mail server."""
    monkeypatch.setattr(get_settings(), "email_backend", "smtp")


@pytest.fixture
def broken_mail(monkeypatch):
    """A mail server that is set up and does not answer."""

    async def fail(*args, **kwargs):
        raise OSError("down")

    monkeypatch.setattr(password_link, "send_email", fail)
    monkeypatch.setattr(service, "send_email", fail)
