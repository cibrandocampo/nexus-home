import asyncio
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.exc import InvalidRequestError

from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_engine
from app.core.scheduler import sync_firmware
from app.core.security import create_access_token
from app.firmware import limits, service, sync, versions
from app.firmware.limits import PATH as PATH_UPLOAD
from app.firmware.limits import UploadLimitMiddleware
from app.firmware.models import FirmwareFile, FirmwareSync, Source
from app.users.models import Role
from tests.helpers import auth

FIXTURES = Path(__file__).parent / "fixtures" / "firmware"
OTA = (FIXTURES / "synthetic.ota").read_bytes()
BIN = (FIXTURES / "synthetic.bin").read_bytes()
API = "https://api.github.com/repos/cibrandocampo/nexus-home/releases"
DL = "https://github.com/cibrandocampo/nexus-home/releases/download"


def release(version, *, prerelease=False, draft=False, kind="garage", ota_bytes=OTA, sums=None):
    tag = f"{kind}-v{version}"
    name = f"{kind}-{version}.ota"
    sums_text = sums if sums is not None else f"{versions.sha256(ota_bytes)}  {name}\n"
    return {
        "tag_name": tag,
        "draft": draft,
        "prerelease": prerelease,
        "html_url": f"https://github.com/cibrandocampo/nexus-home/releases/tag/{tag}",
        "body": f"Notes of {version}",
        "published_at": "2026-11-28T10:00:00Z",
        "assets": [
            {"name": name, "browser_download_url": f"{DL}/{tag}/{name}"},
            {"name": "SHA256SUMS", "browser_download_url": f"{DL}/{tag}/SHA256SUMS"},
        ],
        "_files": {f"{DL}/{tag}/{name}": ota_bytes, f"{DL}/{tag}/SHA256SUMS": sums_text.encode()},
    }


class GitHub:
    def __init__(self, releases=()):
        self.releases = list(releases)
        self.requests: list[httpx.Request] = []
        self.etag = '"v1"'
        self.down = False
        self.failing: set[str] = set()  # URLs that answer with a network error

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("down", request=request)
        url = str(request.url).split("?")[0]
        if url in self.failing:
            raise httpx.ReadError("connection reset", request=request)
        if url == API:
            if self.etag and request.headers.get("If-None-Match") == self.etag:
                return httpx.Response(304)
            public = [
                {k: v for k, v in r.items() if k != "_files"} if isinstance(r, dict) else r
                for r in self.releases
            ]
            return httpx.Response(
                200, json=public, headers={"ETag": self.etag} if self.etag else {}
            )
        for r in self.releases:
            if isinstance(r, dict) and url in r.get("_files", {}):
                return httpx.Response(200, content=r["_files"][url])
        return httpx.Response(404)


@pytest.fixture
def github(monkeypatch):
    hub = GitHub()
    monkeypatch.setattr(sync, "transport", httpx.MockTransport(hub.handle))
    return hub


@pytest.fixture
async def admin(make_user):
    user = await make_user("admin@example.com", role=Role.admin)
    return user, auth(create_access_token(user.id, "admin"))


async def rows(db) -> list[FirmwareFile]:
    db.expire_all()
    return list(await db.scalars(select(FirmwareFile).order_by(FirmwareFile.id)))


async def content(db, file_id):
    return await db.scalar(select(FirmwareFile.data).where(FirmwareFile.id == file_id))


# ---- access ----


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/firmware"),
        ("post", "/api/firmware/sync"),
        ("post", "/api/firmware/upload"),
        ("delete", "/api/firmware/1"),
    ],
)
async def test_the_catalogue_is_for_admins(client, make_user, method, path):
    assert (await client.request(method, path)).status_code == 401
    for role in (Role.none, Role.user):
        user = await make_user(f"{role}@example.com", role=role)
        response = await client.request(
            method, path, headers=auth(create_access_token(user.id, role.value))
        )
        assert response.status_code == 403


# ---- GitHub ----


async def test_a_sync_stores_new_releases_and_marks_pre_releases(client, db, github, admin):
    _, headers = admin
    github.releases = [release("2.1.0-rc1", prerelease=True), release("2.0.7")]

    response = await client.post("/api/firmware/sync", headers=headers)

    assert response.status_code == 200
    assert sorted((a["version"], a["test"]) for a in response.json()["added"]) == [
        ("2.0.7", False),
        ("2.1.0-rc1", True),
    ]
    stored = {r.version: r for r in await rows(db)}
    row = stored["2.0.7"]
    assert (row.source, row.size, row.sha256) == (Source.release, len(OTA), versions.sha256(OTA))
    assert row.notes == "Notes of 2.0.7"
    assert row.release_url.endswith("/tag/garage-v2.0.7")
    assert await content(db, row.id) == OTA
    assert all(r.headers["User-Agent"] == "nexusHome-platform" for r in github.requests)
    assert all("Authorization" not in r.headers for r in github.requests)


async def test_a_second_sync_adds_nothing_and_spares_the_api(client, github, admin):
    _, headers = admin
    github.releases = [release("2.0.7")]
    await client.post("/api/firmware/sync", headers=headers)

    second = await client.post("/api/firmware/sync", headers=headers)

    assert second.json()["added"] == []
    assert github.requests[-1].headers["If-None-Match"] == '"v1"'  # answered 304


async def test_only_valid_releases_of_known_devices_are_kept(client, db, github, admin, caplog):
    _, headers = admin
    github.releases = [
        release("2.0.8", draft=True),
        release("1.0.0", kind="sound"),  # no driver
        {"tag_name": "platform-v1.0.0", "assets": []},
        release("2.0.9", sums="0" * 64 + "  garage-2.0.9.ota\n"),  # wrong hash
        release("2.0.10", ota_bytes=b"not an ota file at all"),  # hash right, not a .ota
        {**release("2.0.11"), "assets": []},  # no assets
        release("2.0.7"),
    ]

    added = (await client.post("/api/firmware/sync", headers=headers)).json()["added"]

    assert [a["version"] for a in added] == ["2.0.7"]
    assert [r.version for r in await rows(db)] == ["2.0.7"]
    assert "Release garage-v2.0.9 skipped: the hash does not match SHA256SUMS" in caplog.text
    assert "Release garage-v2.0.10 skipped: not a valid .ota file" in caplog.text
    assert "Release garage-v2.0.11 skipped: missing" in caplog.text


async def test_an_asset_that_does_not_download_is_skipped(client, db, github, admin):
    _, headers = admin
    broken = release("2.0.7")
    broken["_files"] = {}
    github.releases = [broken]

    assert (await client.post("/api/firmware/sync", headers=headers)).json()["added"] == []


@pytest.mark.parametrize("problem", ["down", "500", "not a list", "not json"])
async def test_github_not_answering(client, github, admin, monkeypatch, problem):
    _, headers = admin
    if problem == "down":
        github.down = True
    else:
        monkeypatch.setattr(
            github,
            "handle",
            lambda r: {
                "500": httpx.Response(500),
                "not a list": httpx.Response(200, json={"x": 1}),
                "not json": httpx.Response(200, text="<html>rate limited</html>"),
            }[problem],
        )
        monkeypatch.setattr(sync, "transport", httpx.MockTransport(github.handle))

    response = await client.post("/api/firmware/sync", headers=headers)

    assert (response.status_code, response.json()["error"]["code"]) == (502, "github_unreachable")


async def test_one_sync_at_a_time(client, github, admin, monkeypatch):
    _, headers = admin
    started = asyncio.Event()
    release_it = asyncio.Event()
    real = sync.sync

    async def slow(db):
        started.set()
        await release_it.wait()
        return await real(db)

    monkeypatch.setattr(sync, "sync", slow)
    first = asyncio.create_task(client.post("/api/firmware/sync", headers=headers))
    await started.wait()
    second = await client.post("/api/firmware/sync", headers=headers)
    release_it.set()

    assert (second.status_code, second.json()["error"]["code"]) == (409, "sync_in_progress")
    assert (await first).status_code == 200


async def test_the_scheduler_checks_github_and_survives_errors(db, github, caplog):
    github.releases = [release("2.0.7")]
    await sync_firmware()
    assert [r.version for r in await rows(db)] == ["2.0.7"]

    github.down = True
    await sync_firmware()
    assert "Firmware check on GitHub failed" in caplog.text
    failed = next(r for r in caplog.records if "Firmware check" in r.message)
    assert failed.exc_info is None  # one line: GitHub away is routine


# ---- the last check, kept for the Settings page ----


async def last_check(db) -> FirmwareSync | None:
    db.expire_all()
    return await db.get(FirmwareSync, 1)


async def test_a_good_check_is_recorded(client, db, github, admin):
    github.releases = [release("2.0.7")]
    before = datetime.now(UTC)

    await client.post("/api/firmware/sync", headers=admin[1])

    row = await last_check(db)
    assert (row.ok, row.error) == (True, None)
    assert row.checked_at >= before


async def test_a_failed_check_is_recorded_with_its_code_and_replaced_by_the_next(
    client, db, github, admin
):
    github.down = True
    await client.post("/api/firmware/sync", headers=admin[1])
    assert ((await last_check(db)).ok, (await last_check(db)).error) == (
        False,
        "github_unreachable",
    )

    github.down = False
    await client.post("/api/firmware/sync", headers=admin[1])
    assert ((await last_check(db)).ok, (await last_check(db)).error) == (True, None)


async def test_an_unexpected_failure_is_recorded_without_its_text(db, github, monkeypatch):
    class Coded(RuntimeError):
        code = "e3q8"  # SQLAlchemy's errors carry codes of their own: they are not ours

    async def broken(_db):
        raise Coded("disk full at /var/lib/postgresql")

    monkeypatch.setattr(sync, "sync", broken)

    await sync_firmware()  # the scheduler logs it and goes on

    row = await last_check(db)
    assert (row.ok, row.error) == (False, "sync_failed")


async def test_the_scheduler_records_its_checks(db, github):
    await sync_firmware()

    assert (await last_check(db)).ok is True


async def test_a_refused_second_sync_records_nothing(client, db, github, admin, monkeypatch):
    monkeypatch.setattr(service, "_syncing", True)

    response = await client.post("/api/firmware/sync", headers=admin[1])

    assert response.status_code == 409
    assert await last_check(db) is None


# ---- uploads ----


async def upload(
    client, headers, *, version="2.0.7-bench", name="build.bin", data=BIN, kind="garage"
):
    return await client.post(
        "/api/firmware/upload",
        data={"type": kind, "version": version},
        files={"file": (name, data, "application/octet-stream")},
        headers=headers,
    )


async def test_a_bin_is_converted_and_kept_as_a_test_version(client, db, admin):
    user, headers = admin
    user.first_name, user.last_name = "Ada", "Lovelace"
    await db.commit()

    response = await upload(client, headers)

    assert response.status_code == 201
    body = response.json()
    assert (body["version"], body["source"], body["test"], body["uploaded_by"]) == (
        "2.0.7-bench",
        "upload",
        True,
        {"id": user.id, "name": "Ada Lovelace"},  # never the email
    )
    (row,) = await rows(db)
    assert await content(db, row.id) == OTA  # the same bytes the tool makes


async def test_an_ota_is_checked_and_kept_as_it_is(client, db, admin):
    _, headers = admin

    assert (await upload(client, headers, name="x.ota", data=OTA)).status_code == 201
    (row,) = await rows(db)
    assert await content(db, row.id) == OTA


@pytest.mark.parametrize(
    ("fields", "status", "code"),
    [
        ({"name": "x.ota", "data": b"garbage"}, 400, "invalid_firmware"),
        ({"name": "x.bin", "data": b""}, 400, "invalid_firmware"),
        ({"kind": "sound"}, 422, "unknown_device_type"),
        ({"version": "seven"}, 422, "validation_error"),
        ({"kind": "Garage"}, 422, "validation_error"),
    ],
)
async def test_refused_uploads(client, admin, fields, status, code):
    _, headers = admin

    response = await upload(client, headers, **fields)

    assert (response.status_code, response.json()["error"]["code"]) == (status, code)


async def test_a_file_too_large_is_refused(client, admin, monkeypatch):
    _, headers = admin
    monkeypatch.setenv("FIRMWARE_MAX_BYTES", "100")
    get_settings.cache_clear()

    response = await upload(client, headers)

    assert (response.status_code, response.json()["error"]["code"]) == (413, "file_too_large")


async def test_the_same_upload_twice(client, admin):
    _, headers = admin
    await upload(client, headers)

    response = await upload(client, headers)

    assert (response.status_code, response.json()["error"]["code"]) == (409, "firmware_exists")


async def test_uploads_are_rate_limited(client, admin, monkeypatch):
    _, headers = admin
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    get_settings.cache_clear()
    for _ in range(ratelimit.FIRMWARE_USER.limit):
        await upload(client, headers, name="x.ota", data=b"bad")

    assert (await upload(client, headers)).status_code == 429


# ---- listing and removal ----


async def test_the_list_shows_stable_versions_newest_first_then_test_versions(
    client, github, admin
):
    _, headers = admin
    github.releases = [
        release("2.0.7"),
        release("2.0.10"),
        release("2.1.0-rc1", prerelease=True),
        release("2.0.9"),
    ]
    await client.post("/api/firmware/sync", headers=headers)
    await upload(client, headers, version="2.0.10-bench")

    items = (await client.get("/api/firmware?type=garage", headers=headers)).json()["items"]

    assert [(i["version"], i["test"]) for i in items] == [
        ("2.0.10", False),
        ("2.0.9", False),
        ("2.0.7", False),
        ("2.1.0-rc1", True),
        ("2.0.10-bench", True),
    ]
    assert (await client.get("/api/firmware?type=sound", headers=headers)).json() == {"items": []}
    assert len((await client.get("/api/firmware", headers=headers)).json()["items"]) == 5


async def test_uploads_can_be_removed_releases_cannot(client, db, github, admin):
    _, headers = admin
    github.releases = [release("2.0.7")]
    await client.post("/api/firmware/sync", headers=headers)
    uploaded = (await upload(client, headers)).json()
    stored = {r.source: r for r in await rows(db)}

    assert (
        await client.delete(f"/api/firmware/{uploaded['id']}", headers=headers)
    ).status_code == 204
    assert await content(db, stored[Source.upload].id) is None
    refused = await client.delete(f"/api/firmware/{stored[Source.release].id}", headers=headers)
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "release_firmware")
    missing = await client.delete("/api/firmware/999", headers=headers)
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "firmware_not_found")


def test_version_order():
    unsorted = [
        "2.0.10",
        "2.0.9",
        "2.1.0-rc1",
        "2.1.0",
        "2.1.0-rc.10",
        "2.1.0-rc.2",
        "x",
        "2.1.0-beta",
    ]

    assert sorted(unsorted, key=versions.version_key) == [
        "x",
        "2.0.9",
        "2.0.10",
        "2.1.0-beta",  # semver: identifiers compare as text (beta < rc1)...
        "2.1.0-rc.2",  # ...or as numbers between dots (rc.2 < rc.10)
        "2.1.0-rc.10",
        "2.1.0-rc1",
        "2.1.0",
    ]


async def test_sums_files_with_other_lines_and_answers_without_an_etag(client, db, github, admin):
    _, headers = admin
    github.etag = None
    good = f"{versions.sha256(OTA)} *garage-2.0.7.ota"  # the mark of sha256sum -b
    github.releases = [release("2.0.7", sums=f"# made by CI\n\n{good}\nnot a hash  x.bin\n")]

    added = (await client.post("/api/firmware/sync", headers=headers)).json()["added"]

    assert [a["version"] for a in added] == ["2.0.7"]
    assert sync._etag == {}  # nothing to send back next time


# ---- body limit (firmware/limits.py) ----


class Body:
    """An ASGI receive that hands out a body in chunks and counts what was taken."""

    def __init__(self, size: int, chunk: int = 4096):
        self.left, self.chunk, self.taken = size, chunk, 0

    async def __call__(self):
        part = min(self.chunk, self.left)
        self.left -= part
        self.taken += part
        return {"type": "http.request", "body": b"x" * part, "more_body": self.left > 0}


async def call_limited(app, *, size: int, announce: bool, path: str = PATH_UPLOAD):
    sent = []

    async def send(message):
        sent.append(message)

    headers = [(b"content-length", str(size).encode())] if announce else []
    body = Body(size)
    scope = {"type": "http", "path": path, "method": "POST", "headers": headers}
    await UploadLimitMiddleware(app)(scope, body, send)
    status = next(m["status"] for m in sent if m["type"] == "http.response.start")
    return status, body.taken


async def reads_everything(scope, receive, send):
    while (await receive()).get("more_body"):
        pass
    await send({"type": "http.response.start", "status": 401, "headers": []})
    await send({"type": "http.response.body", "body": b""})


async def test_an_announced_large_body_is_refused_without_reading_it(monkeypatch):
    monkeypatch.setenv("FIRMWARE_MAX_BYTES", "1000")
    get_settings.cache_clear()

    assert await call_limited(reads_everything, size=10_000_000, announce=True) == (413, 0)


async def test_an_unannounced_large_body_is_cut_after_the_limit(monkeypatch):
    monkeypatch.setenv("FIRMWARE_MAX_BYTES", "1000")
    get_settings.cache_clear()

    status, taken = await call_limited(reads_everything, size=10_000_000, announce=False)

    assert status == 413
    assert taken <= 1000 + limits.OVERHEAD + 4096  # one chunk past the limit at most


async def test_the_limit_answers_413_even_when_the_app_does_not(monkeypatch):
    monkeypatch.setenv("FIRMWARE_MAX_BYTES", "1000")
    get_settings.cache_clear()

    async def silent(scope, receive, send):
        while (await receive())["type"] != "http.disconnect":
            pass

    async def failing(scope, receive, send):
        while (await receive())["type"] != "http.disconnect":
            pass
        raise RuntimeError("the parser gave up")

    assert (await call_limited(silent, size=50_000, announce=False))[0] == 413
    assert (await call_limited(failing, size=50_000, announce=False))[0] == 413


async def test_other_paths_and_small_bodies_pass_through(monkeypatch):
    async def boom(scope, receive, send):
        raise RuntimeError("not the limit's")

    assert await call_limited(reads_everything, size=50_000, announce=True, path="/api/x") == (
        401,
        50_000,
    )
    assert await call_limited(reads_everything, size=5_000, announce=False) == (401, 5_000)
    with pytest.raises(RuntimeError):
        await call_limited(boom, size=10, announce=False)
    scope = {"type": "lifespan"}
    seen = []

    async def app(s, r, w):
        seen.append(s["type"])

    await UploadLimitMiddleware(app)(scope, None, None)
    assert seen == ["lifespan"]


async def test_a_large_multipart_upload_is_a_413_with_or_without_a_session(
    client, admin, monkeypatch
):
    _, headers = admin
    monkeypatch.setenv("FIRMWARE_MAX_BYTES", "1000")
    get_settings.cache_clear()

    for who in (headers, {}):
        response = await upload(client, who, data=b"x" * 100_000)
        assert (response.status_code, response.json()["error"]["code"]) == (413, "file_too_large")
        assert response.headers["X-Content-Type-Options"] == "nosniff"  # inside the headers
    odd = await client.post(
        "/api/firmware/upload", content=b"", headers={**headers, "Content-Length": "abc"}
    )
    assert odd.status_code == 422
    small = await client.post("/api/firmware/upload", content=b"x" * 10)
    assert small.status_code == 401


# ---- sync robustness ----


async def test_a_release_too_large_is_skipped(client, github, admin, monkeypatch, caplog):
    _, headers = admin
    monkeypatch.setenv("FIRMWARE_MAX_BYTES", "100")
    get_settings.cache_clear()
    github.releases = [release("2.0.7")]

    assert (await client.post("/api/firmware/sync", headers=headers)).json()["added"] == []
    assert "Release garage-v2.0.7 skipped: the file is too large" in caplog.text


async def test_a_download_that_failed_is_tried_again_next_sync(client, github, admin):
    _, headers = admin
    good = release("2.0.7")
    broken = {**good, "_files": {}}
    github.releases = [broken]
    assert (await client.post("/api/firmware/sync", headers=headers)).json()["added"] == []

    github.releases = [good]  # the same list (same ETag): the asset answers now
    added = (await client.post("/api/firmware/sync", headers=headers)).json()["added"]

    assert [a["version"] for a in added] == ["2.0.7"]
    list_calls = [r for r in github.requests if str(r.url).startswith(API)]
    assert "If-None-Match" not in list_calls[1].headers


async def test_the_sync_answer_says_when_github_was_checked(client, github, admin):
    _, headers = admin
    before = datetime.now(UTC)

    body = (await client.post("/api/firmware/sync", headers=headers)).json()

    assert before <= datetime.fromisoformat(body["checked_at"]) <= datetime.now(UTC)


async def test_odd_release_fields_do_not_break_the_sync(client, db, github, admin, caplog):
    _, headers = admin
    long_version = "2.0.7-" + "a" * 50
    odd = {
        **release("2.0.8"),
        "html_url": "https://evil.example/garage-v2.0.8",
        "published_at": "yesterday",
    }
    naive = {**release("2.0.9"), "published_at": "2026-11-28T10:00:00"}
    github.releases = [
        release(long_version),
        odd,
        naive,
        {**release("2.0.10"), "html_url": None},
        "not a release",
        {**release("2.0.11"), "assets": ["not an asset"]},
        release("٢.0.6"),  # Unicode digits: not a tag of ours
    ]

    added = (await client.post("/api/firmware/sync", headers=headers)).json()["added"]

    by_version = {a["version"]: a for a in added}
    assert sorted(by_version) == ["2.0.10", "2.0.8", "2.0.9"]
    assert by_version["2.0.8"]["release_url"] is None
    assert by_version["2.0.8"]["published_at"] is None
    assert by_version["2.0.9"]["published_at"] is None
    assert by_version["2.0.10"]["release_url"] is None
    assert f"Release garage-v{long_version} skipped: the version is too long" in caplog.text


async def test_a_failed_save_leaves_nothing_and_the_next_check_brings_it(db, github, monkeypatch):
    github.releases = [release("2.0.7")]
    commit = db.commit

    async def fail():
        await db.flush()
        raise RuntimeError("database gone")

    monkeypatch.setattr(db, "commit", fail)
    with pytest.raises(RuntimeError):
        await sync.sync(db)
    await db.rollback()
    monkeypatch.setattr(db, "commit", commit)
    assert await rows(db) == []

    assert [row.version for row in await sync.sync(db)] == ["2.0.7"]


async def test_a_listing_never_loads_the_files(db, github):
    github.releases = [release("2.0.7")]
    await sync.sync(db)
    db.expunge_all()

    ((row, _),) = await service.list_firmware(db, None)
    with pytest.raises(InvalidRequestError):
        _ = row.data


# ---- migration ----


async def test_the_catalogue_starts_again_when_the_files_move_to_the_database(db, github):
    async def run(statement):
        async with get_engine().begin() as conn:
            return await conn.execute(text(statement))

    config = Config("alembic.ini")
    insert = (
        "INSERT INTO firmware_files"
        " (device_type, version, source, test, sha256, size, notes, {}) VALUES"
        " ('garage', '2.0.7', 'release', false, '', 1, '', 'x')"
    )
    await asyncio.to_thread(command.downgrade, config, "f6c2d8e40b17")  # 1.3.0
    try:
        await run(insert.format("filename"))
        await asyncio.to_thread(command.upgrade, config, "head")
        assert await rows(db) == []
        await db.rollback()
        await run(insert.format("data"))
        await asyncio.to_thread(command.downgrade, config, "f6c2d8e40b17")
        assert (await run("SELECT count(*) FROM firmware_files")).scalar() == 0
    finally:
        await asyncio.to_thread(command.upgrade, config, "head")

    github.releases = [release("2.0.7")]
    await sync_firmware()  # what the app does when it starts
    (row,) = await rows(db)
    assert await content(db, row.id) == OTA


async def test_syncs_are_rate_limited(client, github, admin, monkeypatch):
    _, headers = admin
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    get_settings.cache_clear()
    for _ in range(ratelimit.FIRMWARE_USER.limit):
        await client.post("/api/firmware/sync", headers=headers)

    assert (await client.post("/api/firmware/sync", headers=headers)).status_code == 429


async def test_unicode_digits_are_not_a_version(client, admin):
    _, headers = admin

    response = await upload(client, headers, version="٢.0.6")

    assert (response.status_code, response.json()["error"]["code"]) == (422, "validation_error")
    assert versions.version_key("٢.0.6")[0] == -1


async def test_after_the_cut_and_on_a_client_disconnect_the_app_only_sees_disconnects(monkeypatch):
    monkeypatch.setenv("FIRMWARE_MAX_BYTES", "1000")
    get_settings.cache_clear()
    seen = []

    async def stubborn(scope, receive, send):
        for _ in range(30):
            seen.append((await receive())["type"])

    await call_limited(stubborn, size=50_000, announce=False)
    assert seen[-2:] == ["http.disconnect", "http.disconnect"]

    async def gone():
        return {"type": "http.disconnect"}

    got = []

    async def app(scope, receive, send):
        got.append((await receive())["type"])
        await send({"type": "http.response.start", "status": 400, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def send(message):
        pass

    scope = {"type": "http", "path": PATH_UPLOAD, "method": "POST", "headers": []}
    await UploadLimitMiddleware(app)(scope, gone, send)
    assert got == ["http.disconnect"]


async def test_a_network_error_on_an_asset_is_a_502_and_the_next_sync_reads_again(
    client, github, admin
):
    _, headers = admin
    github.releases = [release("2.0.7")]
    github.failing = {f"{DL}/garage-v2.0.7/garage-2.0.7.ota"}

    failed = await client.post("/api/firmware/sync", headers=headers)
    github.failing = set()
    added = (await client.post("/api/firmware/sync", headers=headers)).json()["added"]

    assert (failed.status_code, failed.json()["error"]["code"]) == (502, "github_unreachable")
    assert [a["version"] for a in added] == ["2.0.7"]
    list_calls = [r for r in github.requests if str(r.url).startswith(API)]
    assert "If-None-Match" not in list_calls[1].headers


async def test_the_list_names_the_uploader_until_the_account_is_deleted(client, db, make_user):
    uploader = await make_user("ada@example.com", role=Role.admin)
    uploader.first_name, uploader.last_name = "Ada", "Lovelace"
    reader = await make_user("grace@example.com", role=Role.admin)
    await db.commit()
    await upload(client, auth(create_access_token(uploader.id, "admin")))
    as_reader = auth(create_access_token(reader.id, "admin"))

    (item,) = (await client.get("/api/firmware", headers=as_reader)).json()["items"]
    assert item["uploaded_by"] == {"id": uploader.id, "name": "Ada Lovelace"}
    assert "ada@example.com" not in str(item)

    await db.delete(uploader)
    await db.commit()
    (item,) = (await client.get("/api/firmware", headers=as_reader)).json()["items"]
    assert item["uploaded_by"] is None  # SET NULL: the file stays
    assert item["version"] == "2.0.7-bench"
