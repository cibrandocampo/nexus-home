"""Network firmware update, as firmware/fwupdate.cpp and http.cpp handleFirmware do it.

The board checks the URL, lets its WiFi module try it with a HEAD (5 s), download it and verify it
(magic and CRC of the .ota header), and only then answers `flashing`; after the answer the module
reflashes the board, which restarts (`reset_reason` `pin`) about 20 s later.

The simulator cannot read the version compiled into the image: the new version is the file name's
(`garage-<version>.ota`); any other name keeps the running version.
"""

import re
import struct
import zlib

import httpx2

MAGIC = 0x23411002  # UNO R4 WiFi
HEAD_TIMEOUT_S = 5
DOWNLOAD_TIMEOUT_S = 120  # the board's DOWNLOAD_MAX_MS (fwupdate.cpp)
NAME = re.compile(r"/garage-([0-9A-Za-z.+-]+)\.ota$")

# Tests replace it with an httpx2.MockTransport; None means the real network.
transport: httpx2.AsyncBaseTransport | None = None


class FirmwareError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(code)
        self.status, self.code, self.message = status, code, message


def check_url(url: str) -> None:
    """handleFirmware: plain http://, no separators of the module's AT command (the length is the
    JSON reader's: a url that does not fit its 160 bytes is refused before this)."""
    if not url.startswith("http://") or re.search(r"[,\" \r\n]", url):
        raise FirmwareError(
            400, "invalid_url", "url must be http:// without spaces, commas or quotes"
        )


def verify(ota: bytes) -> None:
    """What the module checks: length, CRC-32 and magic."""
    if len(ota) < 12:
        raise FirmwareError(502, "verify_failed", "The firmware did not pass the checks")
    length, crc = struct.unpack_from("<II", ota)
    body = ota[8:]
    if (
        length != len(body)
        or zlib.crc32(body) & 0xFFFFFFFF != crc
        or struct.unpack_from("<I", body)[0] != MAGIC
    ):
        raise FirmwareError(502, "verify_failed", "The firmware did not pass the checks")


def check_target(url: str) -> None:
    """fwupdate.cpp probe(): http://host[:port]/path with a host under 64 bytes and a port that is
    not 0 (atoi: anything not a number is 0); a 502, like the download errors."""
    rest = url[len("http://") :]
    slash = rest.find("/")
    authority = rest[:slash] if slash >= 0 else ""
    host, _, port = authority.partition(":")
    digits = re.match(r"\d*", port).group() if port else "80"
    if slash < 0 or not host or len(host.encode()) >= 64 or int(digits or 0) % 65536 == 0:
        raise FirmwareError(502, "invalid_url", "The firmware could not be downloaded")


async def fetch(url: str) -> bytes:
    """HEAD, then download, then verify; the board's error codes."""
    check_target(url)
    failed = "The firmware could not be downloaded or did not pass the checks"
    async with httpx2.AsyncClient(
        transport=transport, follow_redirects=False, trust_env=False
    ) as client:
        try:
            head = await client.head(url, timeout=HEAD_TIMEOUT_S)
        except httpx2.HTTPError:
            raise FirmwareError(502, "server_unreachable", failed) from None
        if head.status_code != 200:
            raise FirmwareError(502, "file_not_found", failed)
        try:
            response = await client.get(url, timeout=DOWNLOAD_TIMEOUT_S)
        except httpx2.TimeoutException:
            raise FirmwareError(502, "download_timeout", failed) from None
        except httpx2.HTTPError:
            raise FirmwareError(502, "download_failed", failed) from None
    if response.status_code != 200 or not response.content:
        raise FirmwareError(502, "download_failed", failed)
    if not any(name == b"Content-Length" for name, _ in response.headers.raw):
        # The module's HTTP client matches "Content-Length: " case-sensitively and, without it,
        # fails to start the download and then crashes polling it: the real board hangs until a
        # power cycle. The simulator fails loudly instead, so tests and e2e catch such a server.
        raise FirmwareError(502, "download_failed", failed)
    verify(response.content)
    return response.content


def version_in(url: str) -> str | None:
    match = NAME.search(url.split("?", 1)[0])
    return match.group(1) if match else None
