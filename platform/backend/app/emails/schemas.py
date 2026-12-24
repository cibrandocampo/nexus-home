"""Bodies of /api/settings/email. The password only comes in: no answer ever carries it."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
)

from app.core.types import NO_NUL, PLAIN_TEXT
from app.emails.validation import (
    MAX_HOST,
    MAX_SENDER,
    check_header,
    validate_host,
    validate_sender,
)

Security = Literal["none", "starttls", "ssl"]


def _line(max_length: int):
    return StringConstraints(strip_whitespace=True, max_length=max_length, pattern=PLAIN_TEXT)


class EmailSettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: Annotated[str, _line(MAX_HOST)]  # "" = email off
    port: Annotated[int, Field(ge=1, le=65535)] = 587
    security: Security = "starttls"
    username: Annotated[str, _line(254)] | None = None
    # Absent = the stored one, "" = none.
    password: Annotated[str, StringConstraints(max_length=256, pattern=NO_NUL)] | None = None
    sender: Annotated[str, _line(MAX_SENDER), Field(validate_default=True)] = ""
    subject_prefix: Annotated[str, _line(50)] = ""

    @field_validator("host")
    @classmethod
    def _host(cls, value: str) -> str:
        return validate_host(value) if value else value

    @field_validator("sender")
    @classmethod
    def _sender(cls, value: str, info: ValidationInfo) -> str:
        # With email off (or a wrong host, already reported) it is kept as it was typed.
        return validate_sender(value) if info.data.get("host") else value

    @field_validator("subject_prefix")
    @classmethod
    def _subject_prefix(cls, value: str) -> str:
        check_header("Subject", value)
        return value


class EmailTestIn(EmailSettingsIn):
    """The same values, to try them: a server is needed."""

    host: Annotated[str, _line(MAX_HOST), Field(min_length=1)]


class EmailSettingsOut(BaseModel):
    host: str = ""
    port: int = 587
    security: Security = "starttls"
    username: str = ""
    sender: str = ""
    subject_prefix: str = ""
    password_set: bool = False
    password_unreadable: bool = False  # DEVICE_TOKEN_KEY changed: it must be typed again
    updated_at: datetime | None = None
