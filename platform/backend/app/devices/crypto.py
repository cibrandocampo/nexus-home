"""Device tokens at rest, encrypted with DEVICE_TOKEN_KEY (`app/core/crypto.py`).

Losing or changing the key makes every stored token unreadable: the admin re-enters them
(`device_token_unreadable`). Tokens are never logged.
"""

from app.core.crypto import Unreadable, decrypt, encrypt
from app.core.errors import AppError

TOKEN_UNREADABLE = AppError.define(
    409,
    "device_token_unreadable",
    "The stored device token cannot be decrypted (DEVICE_TOKEN_KEY changed): re-enter it",
)


def encrypt_token(token: str) -> str:
    return encrypt(token)


def decrypt_token(encrypted: str) -> str:
    try:
        return decrypt(encrypted)
    except Unreadable:
        raise TOKEN_UNREADABLE from None
