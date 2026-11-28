"""GitHub releases → the firmware catalogue.

A release tagged `<type>-v<version>` (`garage-v2.0.7`) with a known device type brings
`<type>-<version>.ota` and `SHA256SUMS` (.github/workflows/garage-release.yml). New ones are
downloaded, their hash and .ota header checked, and stored; a pre-release is a test version. The
repository is public: no token, and the ETag of the last answer spares the API's rate limit.

Trust: TLS to GitHub plus SHA256SUMS of the same release give integrity, not authorship: whoever can
publish a release in the repository can ship firmware (docs/plans/platform-middleware.md).
"""

import logging
import re
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.devices.drivers import driver_for
from app.firmware import ota, store
from app.firmware.models import FirmwareFile, Source

log = logging.getLogger(__name__)

TAG = re.compile(r"^([a-z][a-z0-9]{0,31})-v([0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?)$")
VERSION_MAX = 48  # FirmwareFile.version
RELEASE_PAGE = re.compile(r"^https://github\.com/\S{1,280}$")  # the only release_url kept
UNREACHABLE = AppError.define(502, "github_unreachable", "GitHub did not answer: try again later")
NOTES_MAX = 4000
HEADERS = {"User-Agent": "nexusHome-platform", "Accept": "application/vnd.github+json"}

# Tests replace it with an httpx.MockTransport; None means the real network.
transport: httpx.AsyncBaseTransport | None = None
_etag: dict[str, str] = {}  # repository → ETag of its last releases answer, fully handled


class Rejected(Exception):
    """A release that does not pass the checks: skipped, logged. `retry`: it may work next time (a
    download failed), so the next sync reads the releases again instead of taking a 304."""

    def __init__(self, reason: str, *, retry: bool = False) -> None:
        super().__init__(reason)
        self.retry = retry


def _asset(release: dict[str, Any], name: str) -> str | None:
    for asset in release.get("assets") or []:
        if isinstance(asset, dict) and asset.get("name") == name:
            return asset.get("browser_download_url")
    return None


def _sums(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            out[parts[1].lstrip("*")] = parts[0]
    return out


async def _fetch(client: httpx.AsyncClient, release: dict, kind: str, version: str) -> bytes:
    if len(version) > VERSION_MAX:
        raise Rejected("the version is too long")
    name = f"{kind}-{version}.ota"
    ota_url, sums_url = _asset(release, name), _asset(release, "SHA256SUMS")
    if not ota_url or not sums_url:
        raise Rejected(f"missing {name} or SHA256SUMS")
    sums = await client.get(sums_url)
    data = await client.get(ota_url)
    if sums.status_code != 200 or data.status_code != 200:
        raise Rejected("an asset did not download", retry=True)
    if len(data.content) > get_settings().firmware_max_bytes:
        raise Rejected("the file is too large")
    if _sums(sums.text).get(name) != store.sha256(data.content):
        raise Rejected("the hash does not match SHA256SUMS")
    try:
        ota.check(data.content)
    except AppError:
        raise Rejected("not a valid .ota file") from None
    return data.content


def _published(release: dict) -> datetime | None:
    try:
        value = datetime.fromisoformat(str(release["published_at"]).replace("Z", "+00:00"))
    except KeyError, ValueError:
        return None
    return value if value.tzinfo else None


def _release_url(release: dict) -> str | None:
    url = str(release.get("html_url") or "")
    return url if RELEASE_PAGE.match(url) else None


async def _releases(client: httpx.AsyncClient, repo: str) -> tuple[list[dict] | None, str | None]:
    """The repository's releases (None when they did not change since the last answer) and the
    ETag to keep once they are all handled."""
    headers = {"If-None-Match": _etag[repo]} if repo in _etag else {}
    response = await client.get(
        f"{get_settings().github_api_url}/repos/{repo}/releases",
        params={"per_page": 100},  # the newest 100: far more than this catalogue needs
        headers=headers,
    )
    if response.status_code == 304:
        return None, None
    try:
        releases = response.json() if response.status_code == 200 else None
    except ValueError:
        releases = None
    if not isinstance(releases, list):
        raise UNREACHABLE
    return [r for r in releases if isinstance(r, dict)], response.headers.get("ETag")


async def sync(db: AsyncSession) -> list[FirmwareFile]:
    """Download and store the releases not stored yet; the new rows."""
    repo = get_settings().github_repo
    stored = {
        (t, v)
        for t, v in await db.execute(
            select(FirmwareFile.device_type, FirmwareFile.version).where(
                FirmwareFile.source == Source.release
            )
        )
    }
    added: list[tuple[FirmwareFile, bytes]] = []
    retry = False
    try:
        async with httpx.AsyncClient(
            transport=transport, headers=HEADERS, timeout=30, follow_redirects=True, trust_env=False
        ) as client:
            releases, etag = await _releases(client, repo)
            for release in releases or []:
                match = TAG.match(str(release.get("tag_name", "")))
                if release.get("draft") or not match:
                    continue
                kind, version = match.groups()
                if driver_for(kind) is None or (kind, version) in stored:
                    continue
                try:
                    data = await _fetch(client, release, kind, version)
                except Rejected as reason:
                    log.warning("Release %s-v%s skipped: %s", kind, version, reason)
                    retry = retry or reason.retry
                    continue
                added.append((_row(release, kind, version, data), data))
    except httpx.HTTPError:
        raise UNREACHABLE from None
    try:
        for row, data in added:
            store.save(row.filename, data)
            db.add(row)
        await db.commit()
    except Exception:
        for row, _ in added:  # no file left without its row
            store.remove(row.filename)
        raise
    if etag and not retry:
        _etag[repo] = etag
    for row, _ in added:
        log.info("Firmware %s %s stored from GitHub", row.device_type, row.version)
    return [row for row, _ in added]


def _row(release: dict, kind: str, version: str, data: bytes) -> FirmwareFile:
    return FirmwareFile(
        device_type=kind,
        version=version,
        source=Source.release,
        test=bool(release.get("prerelease")) or "-" in version,
        sha256=store.sha256(data),
        size=len(data),
        filename=f"{kind}/release-{version}.ota",
        release_url=_release_url(release),
        notes=str(release.get("body") or "")[:NOTES_MAX],
        published_at=_published(release),
    )
