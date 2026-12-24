"""HTTP client for a board's `/api/v1` (README of each device, "API").

A board serves one connection at a time and closes it after each answer: every request to a host
goes through that host's lock, so polling, commands and settings never overlap on a board.
Bodies are sent as raw UTF-8: the boards refuse `\\u` escapes above 0x7F.

A request with a token also carries the time (`Nexus-Time`): the board has no clock of its own. The
token only goes to the board it belongs to: `GET /health`, which needs none, says who answers at a
host before the first request, and again after any failure there.
"""

import asyncio
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import get_settings

# Tests replace it with an httpx.MockTransport; None means the real network.
transport: httpx.AsyncBaseTransport | None = None

_locks: dict[str, asyncio.Lock] = {}
_confirmed: dict[str, str] = {}  # host → the id of the board that answered there, until a failure


def host_lock(host: str) -> asyncio.Lock:
    lock = _locks.get(host)
    if lock is None:
        lock = _locks[host] = asyncio.Lock()
    return lock


def reset_locks() -> None:
    """Forget the per-host locks (they belong to one event loop; tests run one loop each) and who
    answers at each host."""
    _locks.clear()
    _confirmed.clear()


class DeviceError(Exception):
    """A board answered with an error, or did not answer.

    `status` is the board's HTTP status (None when it did not answer); `code` the board's own
    error code (`door_busy`, `unauthorized`, `invalid_name`, …) or `device_unreachable` /
    `device_bad_answer` / `device_mismatch` (another board answers at this host).
    """

    def __init__(self, status: int | None, code: str, message: str = "") -> None:
        super().__init__(f"{code} ({status})")
        self.status = status
        self.code = code
        self.message = message

    @property
    def unclear(self) -> bool:
        """Whether the request may have been carried out all the same: no answer, or one that is
        not the board's own error."""
        return self.status is None or self.code in ("device_bad_answer", "device_error")


@dataclass
class Health:
    id: str
    info: dict[str, Any] | None = None  # firmware before 3.0.0 has no /health: its open /info


# After one of these the board at a host may be another one: it is identified again.
_DOUBTFUL = {"device_unreachable", "device_bad_answer", "device_error", "unauthorized", "no_token"}


def _now() -> str:
    """The time as the boards read it: `2026-12-23T17:00:00.123Z`."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class DeviceClient:
    """Requests to one board. `device_id` is the registered board expected at `host`: with a token,
    nothing is sent to any other one."""

    def __init__(
        self,
        host: str,
        token: str | None = None,
        *,
        device_id: str | None = None,
        timeout: float | None = None,
    ):
        self.host = host
        self.token = token
        self.device_id = device_id
        self.timeout = timeout if timeout is not None else get_settings().device_timeout_s

    async def request(
        self,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        params: dict | None = None,
        whole: bool = True,
    ) -> dict[str, Any]:
        async with host_lock(self.host), self._http() as http:
            if self.token and self.device_id and _confirmed.get(self.host) != self.device_id:
                await self._confirm(http)
            return await self._send(
                http, method, path, body=body, params=params, whole=whole, token=self.token
            )

    async def health(self) -> Health:
        """Who answers at this host. Asked without the token, whatever the firmware."""
        async with host_lock(self.host), self._http() as http:
            return await self._identify(http)

    def _http(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            transport=transport,
            timeout=self.timeout,
            follow_redirects=False,
            trust_env=False,  # never through an environment proxy: boards are on the LAN
        )

    async def _confirm(self, http: httpx.AsyncClient) -> None:
        if (await self._identify(http)).id != self.device_id:
            raise DeviceError(200, "device_mismatch", "Another device answers at this address")

    async def _identify(self, http: httpx.AsyncClient) -> Health:
        """Runs inside a hold of the host lock, like `_send`. Saying who it is takes a board no
        time, whatever the request after it may need."""
        wait_s = min(self.timeout, get_settings().device_timeout_s)
        info = None
        try:
            data = await self._send(http, "GET", "health", wait_s=wait_s)
        except DeviceError as exc:
            if exc.status not in (404, 405):  # firmware before 3.0.0 answers 405
                raise
            data = info = await self._send(http, "GET", "info", wait_s=wait_s)
        device_id = data.get("id")
        if not isinstance(device_id, str):
            raise DeviceError(200, "device_bad_answer", "No id")
        _confirmed[self.host] = device_id
        return Health(device_id, info)

    async def _send(
        self,
        http: httpx.AsyncClient,
        method: str,
        path: str,
        *,
        body: dict | None = None,
        params: dict | None = None,
        whole: bool = True,
        token: str | None = None,
        wait_s: float | None = None,
    ) -> dict[str, Any]:
        headers = {"Connection": "close"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
            headers["Nexus-Time"] = _now()  # here, not before waiting for the host lock
        content = None
        if body is not None:
            content = json.dumps(body, ensure_ascii=False).encode()
            headers["Content-Type"] = "application/json"
        try:
            response = await http.request(
                method,
                f"http://{self.host}/api/v1/{path}",
                content=content,
                params=params,
                headers=headers,
                timeout=wait_s or self.timeout,
            )
            return _answer(response, whole)
        except httpx.HTTPError:
            _confirmed.pop(self.host, None)
            raise DeviceError(None, "device_unreachable", "The device did not answer") from None
        except DeviceError as exc:
            if exc.code in _DOUBTFUL:
                _confirmed.pop(self.host, None)
            raise

    async def info(self) -> dict[str, Any]:
        info = await self.request("GET", "info")
        if self.device_id and info.get("id") != self.device_id:
            _confirmed.pop(self.host, None)  # another board took the address without a failure
        return info

    async def state(self) -> dict[str, Any]:
        return await self.request("GET", "state")

    async def log(self) -> dict[str, Any]:
        # Checked entry by entry (history.parse_log): one bad entry must not hide the others.
        return await self.request("GET", "log", whole=False)

    async def settings(self) -> dict[str, Any]:
        return await self.request("GET", "settings")

    async def post(
        self, path: str, body: dict | None = None, params: dict | None = None
    ) -> dict[str, Any]:
        return await self.request("POST", path, body=body, params=params)


def storable(value: Any) -> bool:
    """Whether every string in a JSON value can go into PostgreSQL text and JSONB: no NUL, no lone
    surrogate (`\\u0000` and `\\ud800` decode fine in Python and fail in the database)."""
    if isinstance(value, str):
        if "\x00" in value:
            return False
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:  # a lone surrogate
            return False
        return True
    if isinstance(value, dict):
        return all(storable(k) and storable(v) for k, v in value.items())
    if isinstance(value, list):
        return all(storable(v) for v in value)
    return True


def _answer(response: httpx.Response, whole: bool) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        data = None
    if response.is_success:
        if not isinstance(data, dict) or (whole and not storable(data)):
            raise DeviceError(
                response.status_code, "device_bad_answer", "Not a storable JSON object"
            )
        return data
    error = data.get("error") if isinstance(data, dict) else None
    if isinstance(error, dict) and isinstance(error.get("code"), str):
        raise DeviceError(response.status_code, error["code"], str(error.get("message", "")))
    raise DeviceError(response.status_code, "device_error", "The device answered an error")
