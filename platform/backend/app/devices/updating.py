"""Devices whose firmware is being updated (app/firmware/updates.py).

While a board downloads, flashes and restarts, the platform leaves it alone: the poller pauses (no
failed polls, no offline flag), and commands, settings and token changes answer 409 instead of
waiting behind the update's request for the host lock (up to 150 s).
"""

from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager

from app.core.errors import AppError

BUSY = AppError.define(409, "update_in_progress", "The device is updating its firmware")

_updating: set[int] = set()  # device pks (one app instance, one event loop)
_rotating: Counter[int] = Counter()  # token rotations running, by device pk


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


@contextmanager
def rotating(device_pk: int) -> Iterator[None]:
    """While a token rotation runs the board may already be on a token not stored yet: a read it
    refuses then says nothing about the stored one."""
    _rotating[device_pk] += 1
    try:
        yield
    finally:
        _rotating[device_pk] -= 1


def is_rotating(device_pk: int) -> bool:
    return _rotating[device_pk] > 0


def reset() -> None:
    _updating.clear()
    _rotating.clear()
