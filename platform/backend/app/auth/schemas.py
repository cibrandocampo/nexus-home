"""Request and response bodies of /api/auth."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr

from app.core.types import Code, Pin, Secret
from app.users.schemas import OwnUserOut


class AuthConfig(BaseModel):
    email_form: bool  # signing in starts with an email: codes or passwords are on
    allow_self_signup: bool  # an unknown email registers
    sso_name: str | None  # the identity provider's name; null when there is no button


class LoginStart(BaseModel):
    email: EmailStr


class LoginStartResult(BaseModel):
    method: Literal["otp", "password"]


class LoginVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    # Exactly one of code and password (checked by the endpoint).
    code: Code | None = None
    password: Secret | None = None


class SessionOut(BaseModel):
    access_token: str
    user: OwnUserOut


class LoginResult(SessionOut):
    is_new: bool


class ChangePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: Secret | None = None
    new_password: Secret


class SetPin(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pin: Pin
    # To change one that exists: the proof the account signs in with.
    password: Secret | None = None
    code: Code | None = None
