"""Firmware the platform can install: GitHub releases and uploaded files."""

import enum
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, LargeBinary, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Source(enum.StrEnum):
    release = "release"  # a GitHub release of this repository
    upload = "upload"  # a file an admin uploaded (a bench build)


class FirmwareFile(Base):
    __tablename__ = "firmware_files"
    __table_args__ = (UniqueConstraint("device_type", "version", "source"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    device_type: Mapped[str] = mapped_column(String(32))
    version: Mapped[str] = mapped_column(String(48))
    source: Mapped[Source] = mapped_column(
        Enum(
            Source,
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    # A pre-release or an upload: offered to admins apart, never the latest version.
    test: Mapped[bool]
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int]
    # The .ota itself (about 100 KB), read only to serve it: loading it by accident raises.
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True, deferred_raiseload=True)
    release_url: Mapped[str | None] = mapped_column(String(300))
    notes: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FirmwareUpdate(Base):
    """One update of a device's firmware, started by an admin. `result` is null while it runs."""

    __tablename__ = "firmware_updates"

    id: Mapped[int] = mapped_column(primary_key=True)
    device_pk: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    from_version: Mapped[str] = mapped_column(String(48))
    to_version: Mapped[str] = mapped_column(String(48))
    source: Mapped[Source] = mapped_column(
        Enum(
            Source,
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda e: [m.value for m in e],
        )
    )
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # ok, failed:<code>, wrong_version, timeout, interrupted (the app stopped while it ran)
    result: Mapped[str | None] = mapped_column(String(64))


class FirmwareSync(Base):
    """The last GitHub check (one row, id 1): the Settings page's status block reads it."""

    __tablename__ = "firmware_sync"

    id: Mapped[int] = mapped_column(primary_key=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ok: Mapped[bool]
    # An error code (`github_unreachable`, `sync_failed`): never the exception's text.
    error: Mapped[str | None] = mapped_column(String(64))
