"""User representations shared by the auth and users APIs."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.core.types import Name, OptionalName, TimeZone
from app.users.models import AccountState, AuthMethod, Language, PinState, Role, Theme


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    first_name: str
    last_name: str
    role: Role
    auth_method: AuthMethod
    language: Language
    theme: Theme
    timezone: str
    is_active: bool
    state: AccountState
    # Since when it waits for an administrator; null for the rest.
    requested_at: datetime | None = Field(validation_alias="approval_requested_at")
    created_at: datetime
    last_login_at: datetime | None


class OwnUserOut(UserOut):
    """The signed-in user, in every answer that fills the app's session. Administrators do not see
    the PIN's state of the others."""

    pin: PinState


class ManagedUserOut(UserOut):
    """An account as administrators see it."""

    external_username: str | None = None  # in the identity provider; null without SSO


class UserSaved(ManagedUserOut):
    """`link_sent`: whether the link to set the password was sent; null when none was due."""

    link_sent: bool | None = None


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_name: Name | None = None
    last_name: Name | None = None
    language: Language | None = None
    theme: Theme | None = None
    timezone: TimeZone | None = None


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    first_name: OptionalName = ""
    last_name: OptionalName = ""
    role: Role = Role.user
    auth_method: AuthMethod = AuthMethod.otp
    language: Language = Language.en


class UserUpdate(BaseModel):
    """Admin changes; every field is optional and null is not accepted."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr | None = None
    first_name: OptionalName | None = None
    last_name: OptionalName | None = None
    role: Role | None = None
    is_active: bool | None = None
    auth_method: AuthMethod | None = None
    language: Language | None = None


class UserPage(BaseModel):
    items: list[ManagedUserOut]
    total: int
    page: int
    size: int
