"""Firmware representations."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.devices.events import user_name
from app.devices.schemas import Ref
from app.firmware.models import FirmwareFile, Source
from app.users.models import User

# Semantic version: 2.0.7, 2.1.0-rc1 (a build suffix is allowed and ignored in the order). ASCII
# digits only: `\d` would take any Unicode digit.
Version = Annotated[
    str,
    StringConstraints(
        max_length=48,
        pattern=r"^[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$",
    ),
]
DeviceType = Annotated[str, StringConstraints(max_length=32, pattern=r"^[a-z][a-z0-9]*$")]


class FirmwareOut(BaseModel):
    id: int
    device_type: str
    version: str
    source: Source
    test: bool
    size: int
    sha256: str
    release_url: str | None
    notes: str
    published_at: datetime | None
    uploaded_by: Ref | None  # the admin who uploaded it (its name, never the email)
    created_at: datetime

    @classmethod
    def of(cls, row: FirmwareFile, uploader: User | None) -> FirmwareOut:
        return cls(
            id=row.id,
            device_type=row.device_type,
            version=row.version,
            source=row.source,
            test=row.test,
            size=row.size,
            sha256=row.sha256,
            release_url=row.release_url,
            notes=row.notes,
            published_at=row.published_at,
            uploaded_by=Ref(id=uploader.id, name=user_name(uploader)) if uploader else None,
            created_at=row.created_at,
        )


class FirmwareList(BaseModel):
    items: list[FirmwareOut]


class SyncOut(BaseModel):
    added: list[FirmwareOut]
    checked_at: datetime


class UpdateIn(BaseModel):
    version: Version
    source: Source | None = None  # a release first when both have the version
    unconfirmed_address: bool = False  # update although no board has proved the address yet


class UpdateOut(BaseModel):
    id: int
    from_version: str
    to_version: str
    source: Source
    started_at: datetime
    finished_at: datetime | None
    # null while it runs; ok, failed:<code>, wrong_version, timeout, interrupted
    result: str | None
    by: Ref | None


class DeviceFirmwareOut(BaseModel):
    """Home Assistant's `update` entity, plus the last update."""

    installed_version: str | None
    latest_version: str | None  # the newest stable release: test versions never count
    release_summary: str | None
    release_url: str | None
    in_progress: bool
    update_available: bool
    last_update: UpdateOut | None
