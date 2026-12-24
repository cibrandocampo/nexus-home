"""Secrets at rest: Fernet (AES-128-CBC + HMAC-SHA256) with DEVICE_TOKEN_KEY.

Used for the device tokens (`app/devices/crypto.py`) and the SMTP password
(`app/emails/settings.py`). Losing or changing the key makes every stored value unreadable: each
caller turns `Unreadable` into its own answer (re-enter the token, type the password again).
Values are never logged.
"""

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class Unreadable(Exception):
    """A stored value that does not decrypt with the current key."""


def _fernet() -> Fernet:
    return Fernet(get_settings().device_token_key.encode())


def encrypt(text: str) -> str:
    return _fernet().encrypt(text.encode()).decode()


def decrypt(encrypted: str) -> str:
    try:
        return _fernet().decrypt(encrypted.encode()).decode()
    except InvalidToken:
        raise Unreadable from None
