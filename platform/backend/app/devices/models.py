"""Registered devices."""

from datetime import UTC, datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[int] = mapped_column(primary_key=True)
    # The board's own id from /info (`garage-3562d4`): unique, survives an IP change.
    device_id: Mapped[str] = mapped_column(String(64), unique=True)
    type: Mapped[str] = mapped_column(String(32))  # the id prefix (`garage`): selects the driver
    name: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(128), default="")
    host: Mapped[str] = mapped_column(String(253))  # IP or hostname, optional :port
    # Fernet token (devices/crypto.py); null for a board registered without one.
    token_encrypted: Mapped[str | None] = mapped_column(String(512))
    # The token before a rotation the board did not confirm (it may still be on it): shown to the
    # admin with the current one, and settled (service.settle_token) by the next rotation, command,
    # settings read or change, restart, or a re-entered token.
    token_previous_encrypted: Mapped[str | None] = mapped_column(String(512))
    # The board answers but refuses the stored token: it is online, and an admin must re-enter it.
    token_refused: Mapped[bool] = mapped_column(default=False, server_default="false")
    # Empty until /info could be read (a board added while /info failed): the poller reads it.
    sw_version: Mapped[str] = mapped_column(String(48), default="")
    modem_fw: Mapped[str] = mapped_column(String(32), default="")
    mode: Mapped[str] = mapped_column(String(16), default="")
    reset_reason: Mapped[str] = mapped_column(String(32), default="")
    mac: Mapped[str] = mapped_column(String(17), default="")
    entities: Mapped[list] = mapped_column(JSONB, default=list)
    state: Mapped[dict | None] = mapped_column(JSONB)
    rev: Mapped[int | None]
    online: Mapped[bool] = mapped_column(default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    uptime_s: Mapped[int | None]
    # The run of the board the stored `state` belongs to (`/state.boot_id`); null: firmware before
    # 3.0.0, or no state yet.
    boot_id: Mapped[str | None] = mapped_column(String(8))
    # When the stored `state` (and its `uptime_s`) was read from the board; `last_seen_at` also
    # moves on answers that were not stored (an older `rev`).
    state_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Firmware that pushes its state to the platform (2.1.0+): `/info.push`, or a state with `push`.
    push_capable: Mapped[bool] = mapped_column(default=False, server_default="false")
    # The board's own view of its pushes (`/state.push`): off, ok or failing, and failures in a row.
    push_state: Mapped[str | None] = mapped_column(String(16))
    push_fails: Mapped[int | None]
    # Where its `hub_url` points, as provisioning last found it: own (this platform), elsewhere
    # (another platform that receives its pushes) or none (no push here).
    push_target: Mapped[str] = mapped_column(String(16), default="none", server_default="none")
    # Revisions of the address for the boards (`DeviceNetwork.address_revision`): the last one
    # provisioning dealt with on this board, and the last one a push arrived through.
    hub_evaluated: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    hub_confirmed: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def has_token(self) -> bool:
        return self.token_encrypted is not None

    @property
    def firmware_outdated(self) -> bool:
        """Its firmware is older than 3.0.0: it keeps no dates and says nothing of its restarts."""
        return self.state is not None and self.boot_id is None

    @property
    def state_age_s(self) -> float | None:
        """Seconds since the stored state was read from the board."""
        if self.state_at is None:
            return None
        return max(0.0, (datetime.now(UTC) - self.state_at).total_seconds())


class DeviceBoot(Base):
    """One run of a board between two restarts, created with the first state stored of it."""

    __tablename__ = "device_boots"
    __table_args__ = (Index("ix_device_boots_device_pk_board", "device_pk", "board_boot_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    device_pk: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    # The board's own `boot_id`. Null: from before firmware 3.0.0. Not unique: a board without
    # randomness may repeat it, and the newest row is then the one that counts.
    board_boot_id: Mapped[str | None] = mapped_column(String(8))
    # The board's date of its start; null until it has one, then never changed.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last entry of its log dealt with (`/log` numbers them from 1).
    last_seq: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")


class DeviceEvent(Base):
    """An entry of a board's event log, stored once with the date the board gave it."""

    __tablename__ = "device_events"
    __table_args__ = (Index("ix_device_events_device_pk_at", "device_pk", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    device_pk: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    boot_id: Mapped[int] = mapped_column(
        ForeignKey("device_boots.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int | None] = mapped_column(BigInteger)  # its number in that boot; null: old rows
    t: Mapped[int]  # seconds since the boot, as the board logged it
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    event: Mapped[str] = mapped_column(String(32))
    source: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(32))
    value: Mapped[int] = mapped_column(BigInteger)
    # The user whose platform command caused it (T010); null for the button, the sensor, …
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )


class DeviceCommand(Base):
    """A command sent to a board through the platform, failures included (the audit trail)."""

    __tablename__ = "device_commands"
    __table_args__ = (Index("ix_device_commands_device_pk_at", "device_pk", "at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    device_pk: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    entity: Mapped[str] = mapped_column(String(32))
    command: Mapped[str] = mapped_column(String(32))
    params: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    result: Mapped[str] = mapped_column(String(48))  # ok, noop, or the error code answered
    status: Mapped[int | None]  # the board's HTTP status; null when it did not answer
    # Attribution (devices/commands.py): events credited so far, and whether the command is used up.
    credited: Mapped[int] = mapped_column(default=0, server_default="0")
    used: Mapped[bool] = mapped_column(default=False, server_default="false")


class PlatformInstance(Base):
    """This platform's instance id (one row): it names the push URL, so a board's `hub_url` is
    recognised as this platform's even after the address for the boards changes."""

    __tablename__ = "platform_instance"

    id: Mapped[int] = mapped_column(primary_key=True)  # always 1
    instance_id: Mapped[str] = mapped_column(String(16))


class DeviceNetwork(Base):
    """The networks to scan and the address the boards reach this app at (one row, `network.py`)."""

    __tablename__ = "device_network"
    __table_args__ = (CheckConstraint("id = 1", name="single_row"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    scan_ranges: Mapped[str] = mapped_column(Text)  # comma-separated IPv4 ranges
    device_base_url: Mapped[str] = mapped_column(String(48))  # "" = not set
    # Which save of the address this is (Unix seconds, always growing); 0: imported from .env.
    address_revision: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
