"""Firmware updates, as firmware/fwupdate.cpp and http.cpp handleFirmware do them."""

import struct
import zlib

import httpx2
import pytest
from conftest import Board

from sim import firmware

BASE = "http://10.0.0.5:8000/api/firmware/download/ticket"


def ota(payload: bytes = b"\x80\x01image", magic: int = firmware.MAGIC) -> bytes:
    body = struct.pack("<I", magic) + bytes([0] * 7 + [0x40]) + payload
    return struct.pack("<II", len(body), zlib.crc32(body) & 0xFFFFFFFF) + body


@pytest.fixture
def files(monkeypatch):
    """The file server the board downloads from: path → response (or exception)."""
    served: dict[str, object] = {}

    def handle(request: httpx2.Request) -> httpx2.Response:
        answer = served.get(request.url.path, httpx2.Response(404))
        if isinstance(answer, Exception):
            raise answer
        if callable(answer):
            return answer(request)
        return answer

    monkeypatch.setattr(firmware, "transport", httpx2.MockTransport(handle))
    return served


def update(board: Board, url: str):
    return board.post("firmware", json={"url": url})


def test_an_update_flashes_and_restarts_with_the_new_version(board, files):
    files["/api/firmware/download/ticket/garage-2.0.7.ota"] = httpx2.Response(200, content=ota())

    r = update(board, f"{BASE}/garage-2.0.7.ota")

    assert (r.status_code, r.json()) == (200, {"result": "flashing", "from": "2.0.6"})
    board.wait(21)
    info = board.get("info").json()
    assert (info["sw_version"], info["reset_reason"]) == ("2.0.7", "pin")
    assert board.events()[-1]["event"] == "boot"
    assert board.state()["uptime_s"] < 21


def test_the_board_is_silent_while_it_flashes(board, files):
    files["/api/firmware/download/ticket/garage-2.0.7.ota"] = httpx2.Response(200, content=ota())
    update(board, f"{BASE}/garage-2.0.7.ota")

    board.wait(5)
    assert board.device.down_for() > 0
    board.wait(16)
    assert board.device.down_for() == 0


def test_a_file_with_another_name_keeps_the_version(board, files):
    files["/api/firmware/download/ticket/build.ota"] = httpx2.Response(200, content=ota())

    update(board, f"{BASE}/build.ota")
    board.wait(21)

    assert board.get("info").json()["sw_version"] == "2.0.6"


@pytest.mark.parametrize(
    ("served", "code"),
    [
        (httpx2.ConnectError("refused"), "server_unreachable"),
        (httpx2.Response(404), "file_not_found"),
        (httpx2.Response(302, headers={"Location": "http://elsewhere/x.ota"}), "file_not_found"),
        (
            lambda r: httpx2.Response(200) if r.method == "HEAD" else httpx2.Response(500),
            "download_failed",
        ),
        (lambda r: httpx2.Response(200, content=b""), "download_failed"),
        (
            lambda r: (
                httpx2.Response(200)
                if r.method == "HEAD"
                else (_ for _ in ()).throw(httpx2.ReadTimeout("slow"))
            ),
            "download_timeout",
        ),
        (
            lambda r: (
                httpx2.Response(200)
                if r.method == "HEAD"
                else (_ for _ in ()).throw(httpx2.ReadError("cut"))
            ),
            "download_failed",
        ),
        # A valid file whose length header is lower case (uvicorn's httptools writes it so): the
        # module does not find "Content-Length" and its download never starts.
        (
            httpx2.Response(200, content=ota(), headers={"content-length": str(len(ota()))}),
            "download_failed",
        ),
        (httpx2.Response(200, content=ota()[:-1]), "verify_failed"),
        (httpx2.Response(200, content=ota(magic=0x12345678)), "verify_failed"),
        (httpx2.Response(200, content=b"<html>"), "verify_failed"),
    ],
)
def test_download_errors_are_the_board_s(board, files, served, code):
    files["/api/firmware/download/ticket/garage-2.0.7.ota"] = served

    r = update(board, f"{BASE}/garage-2.0.7.ota")

    assert (r.status_code, r.json()["error"]["code"]) == (502, code)
    e = board.events()[0]
    assert (e["event"], e["source"]) == ("firmware_update_failed", "api")
    board.wait(21)
    assert board.get("info").json()["sw_version"] == "2.0.6"  # nothing flashed


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"url": "https://10.0.0.5/garage-2.0.7.ota"},
        {"url": "http://10.0.0.5/garage 2.0.7.ota"},
        {"url": "http://10.0.0.5/a,b.ota"},
        {"url": "http://10.0.0.5/" + "x" * 160},
        {"url": 7},
    ],
)
def test_urls_the_board_refuses(board, files, body):
    r = board.post("firmware", json=body)

    assert (r.status_code, r.json()["error"]["code"]) == (400, "invalid_url")


def test_refused_while_the_door_moves(board, files):
    board.post("door/open")

    r = update(board, f"{BASE}/garage-2.0.7.ota")

    assert (r.status_code, r.json()["error"]["code"]) == (409, "door_busy")


def test_the_token_is_needed(board, files):
    r = board.post("firmware", json={"url": f"{BASE}/garage-2.0.7.ota"}, auth=False)

    assert r.status_code == 401


def test_a_hook_fails_the_next_update_once(board, files):
    files["/api/firmware/download/ticket/garage-2.0.7.ota"] = httpx2.Response(200, content=ota())
    board.hook("firmware_fail", {"code": "storage_error"})

    first = update(board, f"{BASE}/garage-2.0.7.ota")
    second = update(board, f"{BASE}/garage-2.0.7.ota")

    assert (first.status_code, first.json()["error"]["code"]) == (502, "storage_error")
    assert second.json()["result"] == "flashing"


@pytest.mark.parametrize(
    "url",
    [
        "http://10.0.0.5",  # no path
        "http://" + "h" * 64 + "/garage-2.0.7.ota",  # host does not fit the board's 64 bytes
        "http://10.0.0.5:0/garage-2.0.7.ota",
        "http://10.0.0.5:abc/garage-2.0.7.ota",  # atoi: 0
        "http:///garage-2.0.7.ota",  # empty host
    ],
)
def test_urls_the_module_cannot_use_fail_like_a_download(board, files, url):
    r = update(board, url)

    assert (r.status_code, r.json()["error"]["code"]) == (502, "invalid_url")
    assert board.events()[0]["event"] == "firmware_update_failed"


def test_the_download_waits_as_long_as_the_board(board, files, monkeypatch):
    seen = {}
    real = httpx2.AsyncClient.get

    async def get(self, url, **kw):
        seen["timeout"] = kw.get("timeout")
        return await real(self, url, **kw)

    monkeypatch.setattr(httpx2.AsyncClient, "get", get)
    files["/api/firmware/download/ticket/garage-2.0.7.ota"] = httpx2.Response(200, content=ota())

    update(board, f"{BASE}/garage-2.0.7.ota")

    assert seen["timeout"] == 120  # fwupdate.cpp DOWNLOAD_MAX_MS
