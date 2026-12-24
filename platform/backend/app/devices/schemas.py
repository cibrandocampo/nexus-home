"""Device representations."""

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.core.types import Pin
from app.devices.drivers import pin_commands
from app.devices.scan import parse_range

# An IPv4 address or a hostname, with an optional port (the simulators in the dev stack).
Host = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=253,
        pattern=r"^[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?(?::\d{1,5})?$",
    ),
]
# The boards accept 8 to 64 printable ASCII characters, no spaces.
DeviceToken = Annotated[str, StringConstraints(min_length=8, max_length=64, pattern=r"^[!-~]+$")]


class DeviceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: Host
    token: DeviceToken | None = None


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: str
    type: str
    name: str
    model: str
    host: str
    has_token: bool
    token_refused: bool  # online, but it refuses the stored token
    sw_version: str
    firmware_outdated: bool  # older than 3.0.0: it must be updated
    modem_fw: str
    mode: str
    reset_reason: str
    mac: str
    entities: list[dict[str, Any]]
    state: dict[str, Any] | None
    rev: int | None
    online: bool
    last_seen_at: datetime | None
    uptime_s: int | None
    state_age_s: float | None  # seconds since `state` was read from the board
    push_capable: bool  # firmware that pushes its state (2.1.0+)
    push_state: str | None  # the board's view of its pushes: off, ok, failing
    push_target: str  # where its hub_url points: own (this platform), elsewhere, none
    push_confirmed: bool = False  # it has reached this platform through the current address
    created_at: datetime

    @field_validator("entities")
    @classmethod
    def _pin_commands(cls, entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # The platform's rule, whatever the board says; on copies, these are the stored ones.
        return [{**e, "pin_commands": pin_commands(e)} for e in entities]


class DevicePage(BaseModel):
    items: list[DeviceOut]
    total: int
    page: int
    size: int


class ScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # None: the networks set in Settings. Each item an IPv4 CIDR or address (checked by the scan).
    ranges: list[Annotated[str, StringConstraints(max_length=43)]] | None = Field(
        default=None, min_length=1, max_length=16
    )

    @field_validator("ranges")
    @classmethod
    def _cidrs(cls, value: list[str] | None) -> list[str] | None:
        if value is not None:
            for item in value:
                parse_range(item)  # ValueError → 422
        return value


class ScanResult(BaseModel):
    device_id: str
    name: str
    model: str
    sw_version: str
    host: str
    auth: bool
    registered: bool
    id: int | None


class ScanOut(BaseModel):
    items: list[ScanResult]
    scanned: int
    duration_s: float


class ScanRanges(BaseModel):
    ranges: list[str]


class Ref(BaseModel):
    id: int
    name: str | None


class EventOut(BaseModel):
    id: int
    at: datetime
    event: str
    source: str
    reason: str
    value: int
    device: Ref
    # Who sent the platform command that caused it; null for the button, the sensor, the board…
    user: Ref | None


class EventPage(BaseModel):
    items: list[EventOut]
    total: int
    page: int
    size: int


class CommandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # light/on only: seconds, 0 = no timer (the board's range).
    duration: int | None = Field(default=None, ge=0, le=86_400, strict=True)
    # The user's, for the commands that open a door; the others ignore it.
    pin: Pin | None = None


class CommandOut(BaseModel):
    result: str  # ok, noop
    state: dict[str, Any] | None
    state_age_s: float = 0  # the board just answered


class DeviceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: Host | None = None
    token: DeviceToken | None = None


class TokenOut(BaseModel):
    token: str
    # Set after a rotation the board did not confirm: it may still be on this one.
    previous_token: str | None
