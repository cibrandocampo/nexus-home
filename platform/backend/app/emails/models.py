"""The SMTP server the platform sends its emails through: one row, edited by admins in Settings."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

SECURITY_MODES = ("none", "starttls", "ssl")


class EmailSettings(Base):
    __tablename__ = "email_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="single_row"),
        CheckConstraint("security IN ('none', 'starttls', 'ssl')", name="security_mode"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    host: Mapped[str] = mapped_column(String(253), default="")  # "" = email off
    port: Mapped[int] = mapped_column(default=587)
    security: Mapped[str] = mapped_column(String(16), default="starttls")
    username: Mapped[str | None] = mapped_column(String(254))
    # Fernet text (app/core/crypto.py, DEVICE_TOKEN_KEY); never returned by the API.
    password_encrypted: Mapped[str | None] = mapped_column(Text)
    sender: Mapped[str] = mapped_column(String(254), default="")
    # Put before every subject, e.g. "[nexus-home]"; "" = nothing.
    subject_prefix: Mapped[str] = mapped_column(String(50), default="", server_default="")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
