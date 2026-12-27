"""User accounts."""

import enum
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, validates

from app.core.db import Base


class Role(enum.StrEnum):
    user = "user"
    admin = "admin"


ROLE_LEVEL = {Role.user: 1, Role.admin: 2}


class AuthMethod(enum.StrEnum):
    otp = "otp"
    password = "password"  # noqa: S105 - login method name, not a credential
    sso = "sso"  # the NAS (OpenID Connect)


class AccountState(enum.StrEnum):
    active = "active"
    unfinished = "unfinished"  # its first code was never entered, or its password never set
    waiting = "waiting"  # registered: an administrator has to approve it
    deactivated = "deactivated"


class Level(enum.StrEnum):
    """What a sign-in method allows: each level includes the previous ones."""

    off = "off"
    login = "login"
    signup = "signup"  # people register, and wait for an administrator
    signup_access = "signup_access"  # people register and enter


class PinState(enum.StrEnum):
    none = "none"  # not created yet
    set = "set"
    blocked = "blocked"  # too many wrong ones in a row: its owner must change it


PIN_ATTEMPTS = 5


class Language(enum.StrEnum):
    en = "en"
    es = "es"
    gl = "gl"


class Theme(enum.StrEnum):
    system = "system"
    light = "light"
    dark = "dark"


def _enum(cls: type[enum.Enum]) -> Enum:
    # Stored as text with a check constraint: adding a value needs no Postgres enum migration.
    return Enum(
        cls,
        native_enum=False,
        create_constraint=True,
        length=16,
        values_callable=lambda e: [m.value for m in e],
    )


def normalise_email(value: str) -> str:
    return value.strip().lower()


class User(Base):
    __tablename__ = "users"
    # Stored lower-case even by writers that bypass the model, so equality lookups stay exact.
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lower"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    first_name: Mapped[str] = mapped_column(String(100), default="")
    last_name: Mapped[str] = mapped_column(String(100), default="")
    auth_method: Mapped[AuthMethod] = mapped_column(_enum(AuthMethod), default=AuthMethod.otp)
    password_hash: Mapped[str | None] = mapped_column(String(100))
    # Asked before opening a door (auth/pin.py): a speed bump against slips, not a credential.
    pin_hash: Mapped[str | None] = mapped_column(String(100))
    pin_failures: Mapped[int] = mapped_column(default=0, server_default="0")  # in a row
    role: Mapped[Role] = mapped_column(_enum(Role), default=Role.user)
    is_active: Mapped[bool] = mapped_column(default=False)
    language: Mapped[Language] = mapped_column(_enum(Language), default=Language.en)
    theme: Mapped[Theme] = mapped_column(_enum(Theme), default=Theme.system)
    # IANA name, e.g. "Europe/Madrid". UTC until the user picks one (the app proposes the
    # browser's).
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # While `is_active` is false, these two say why (see `state`).
    signup_pending: Mapped[bool] = mapped_column(default=False, server_default=false())
    approval_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The administrator made from ADMIN_PASSWORD, which only serves to set the account up.
    setup_pending: Mapped[bool] = mapped_column(default=False, server_default=false())

    @validates("email")
    def _normalise_email(self, _key: str, value: str) -> str:
        return normalise_email(value)

    @property
    def state(self) -> AccountState:
        if self.is_active:
            return AccountState.active
        if self.approval_requested_at:
            return AccountState.waiting
        return AccountState.unfinished if self.signup_pending else AccountState.deactivated

    @property
    def pin(self) -> PinState:
        if self.pin_hash is None:
            return PinState.none
        return PinState.blocked if self.pin_failures >= PIN_ATTEMPTS else PinState.set

    def has_role(self, minimum: Role) -> bool:
        return ROLE_LEVEL[self.role] >= ROLE_LEVEL[minimum]


# Unique regardless of case, also for writers that bypass the model.
Index("uq_users_email_lower", func.lower(User.email), unique=True)


class ExternalIdentity(Base):
    """Who an SSO account is for the provider. Without one, its person cannot sign in."""

    __tablename__ = "external_identities"
    __table_args__ = (UniqueConstraint("issuer", "subject"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    issuer: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    username: Mapped[str] = mapped_column(String(255), default="")  # shown to administrators
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SignInMethod(Base):
    """What a sign-in method allows. Without a row, `accounts.DEFAULT_LEVELS` applies."""

    __tablename__ = "sign_in_methods"
    __table_args__ = (
        # Accounts with a password are created by an administrator.
        CheckConstraint(
            "method <> 'password' OR level IN ('off', 'login')",
            name="no_registration_with_password",
        ),
    )

    method: Mapped[str] = mapped_column(
        Enum(
            "sso",
            "otp",
            "password",
            name="method",
            native_enum=False,
            create_constraint=True,
            length=16,
        ),
        primary_key=True,
    )
    level: Mapped[Level] = mapped_column(_enum(Level))
