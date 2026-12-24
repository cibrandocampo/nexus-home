"""The file a board downloads during an update: `/api/firmware/download/{ticket}/<name>.ota`.

The boards fetch over plain HTTP with no credentials (their WiFi module's download takes only a
URL), so the URL itself is the credential: a random ticket made for one update and valid only while
it runs (at most TICKET_MAX_S). Any other ticket or name is a 404. No redirects, Content-Length set
(spelled exactly so: the module's HTTP client does not find it in lower case).
"""

import asyncio
import secrets
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.errors import AppError
from app.firmware.models import FirmwareFile

TICKET_MAX_S = 600
NOT_FOUND = AppError.define(404, "not_found", "Not found")

router = APIRouter(prefix="/firmware/download", tags=["firmware"])
Db = Annotated[AsyncSession, Depends(get_session)]


@dataclass(frozen=True)
class Ticket:
    file_id: int  # FirmwareFile
    name: str  # what the URL ends with: `<type>-<version>.ota`
    expires: float  # loop time


_tickets: dict[str, Ticket] = {}


def issue(file_id: int, name: str) -> str:
    ticket = secrets.token_urlsafe(16)
    _tickets[ticket] = Ticket(file_id, name, asyncio.get_running_loop().time() + TICKET_MAX_S)
    return ticket


def revoke(ticket: str) -> None:
    _tickets.pop(ticket, None)


def reset() -> None:
    _tickets.clear()


def _valid(ticket: str, name: str) -> Ticket:
    found = _tickets.get(ticket)
    if found is None or found.name != name:
        raise NOT_FOUND
    if asyncio.get_running_loop().time() > found.expires:
        revoke(ticket)
        raise NOT_FOUND
    return found


@router.api_route("/{ticket}/{name}", methods=["GET", "HEAD"], include_in_schema=False)
async def download(ticket: str, name: str, db: Db) -> Response:
    found = _valid(ticket, name)
    data = await db.scalar(select(FirmwareFile.data).where(FirmwareFile.id == found.file_id))
    if data is None:  # an upload removed meanwhile
        raise NOT_FOUND
    # HEAD: uvicorn sends the headers (Content-Length included) and drops the body.
    response = Response(data, media_type="application/octet-stream")
    # The WiFi module's HTTP client (ArduinoHttpClient) matches "Content-Length: " case-sensitively;
    # without it the module's download hangs the board until a power cycle. Starlette writes header
    # names in lower case, so this one is renamed; uvicorn runs with `--http h11`, which sends names
    # as given (httptools would lower them again).
    response.raw_headers = [
        (b"Content-Length" if name == b"content-length" else name, value)
        for name, value in response.raw_headers
    ]
    return response
