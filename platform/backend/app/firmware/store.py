"""Firmware files on disk (FIRMWARE_DIR) and the order of versions."""

import hashlib
import os
import re
from pathlib import Path

from app.core.config import get_settings

VERSION = re.compile(r"^([0-9]+)\.([0-9]+)\.([0-9]+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")


def version_key(version: str) -> tuple:
    """Semantic-version order: 2.1.0-rc1 < 2.1.0 < 2.1.1; an unknown form sorts first."""
    match = VERSION.match(version)
    if not match:
        return (-1, version)
    major, minor, patch, pre = match.groups()
    # A release sorts after its pre-releases; pre-release parts compare numerically when they can.
    parts = tuple(
        (0, int(p), "") if p.isdigit() else (1, 0, p) for p in (pre or "").split(".") if p
    )
    return (int(major), int(minor), int(patch), 0 if pre else 1, parts)


def root() -> Path:
    return Path(get_settings().firmware_dir)


def path_of(filename: str) -> Path:
    return root() / filename


def save(filename: str, data: bytes) -> None:
    """Written to a temporary name first: a half-written file is never offered."""
    target = path_of(filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.part")
    temporary.write_bytes(data)
    os.replace(temporary, target)


def remove(filename: str) -> None:
    path_of(filename).unlink(missing_ok=True)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
