"""Devices whose firmware is being updated (app/firmware/updates.py).

While a board downloads, flashes and restarts, the platform leaves it alone: the poller pauses (no
failed polls, no offline flag), and commands, settings and token changes answer 409 instead of
waiting behind the update's request for the host lock (up to 150 s).
"""

from app.core.errors import AppError

BUSY = AppError.define(409, "update_in_progress", "The device is updating its firmware")

_updating: set[int] = set()  # device pks (one app instance, one event loop)


def is_updating(device_pk: int) -> bool:
    return device_pk in _updating


def ensure_idle(device_pk: int) -> None:
    if device_pk in _updating:
        raise BUSY


def claim(device_pk: int) -> None:
    """Mark the device as updating, or 409 when it already is (no await between check and set)."""
    ensure_idle(device_pk)
    _updating.add(device_pk)


def release(device_pk: int) -> None:
    _updating.discard(device_pk)


def reset() -> None:
    _updating.clear()
