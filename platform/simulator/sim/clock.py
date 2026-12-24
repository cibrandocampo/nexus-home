"""The board's date, ported from firmware/clock.cpp: an offset from its uptime, set by the time its
clients send (header Nexus-Time). Real seconds since the boot, never the simulated ones: at
SIM_SPEED 10 those would put the dates in the future."""

import re
from datetime import UTC, datetime

SLACK_MS = 2000  # off by less: a request's latency, not worth a correction
SHAPE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")


def parse(text: str) -> int | None:
    """Milliseconds since 1970 of "2026-12-23T17:00:00.123Z"; None for anything else or outside
    2024-2099."""
    if not SHAPE.fullmatch(text):
        return None
    try:
        at = datetime.strptime(text, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC)
    except ValueError:
        return None
    if not 2024 <= at.year <= 2099:
        return None
    return int(at.replace(microsecond=0).timestamp()) * 1000 + at.microsecond // 1000


def text(at: int | None) -> str | None:
    """A date as the answers carry it; None (JSON null) while the board does not know it."""
    return None if at is None else datetime.fromtimestamp(at, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    def __init__(self) -> None:
        self.offset: int | None = None  # milliseconds since 1970 at the boot
        self.step_back: int | None = None  # the offset a time behind the board implied

    def at(self, alive_s: float) -> int | None:
        """The date of a moment, in whole seconds since 1970."""
        return None if self.offset is None else (self.offset + int(alive_s * 1000)) // 1000

    def offer(self, epoch_ms: int, alive_s: float) -> int | None:
        """clock.cpp offer(): None when ignored, else the seconds corrected (0: the first date)."""
        now = epoch_ms - int(alive_s * 1000)
        if self.offset is None:
            self.offset = now
            return 0
        if now > self.offset + SLACK_MS:
            return self._correct(now)
        if now >= self.offset - SLACK_MS:
            self.step_back = None
            return None
        if self.step_back is not None and abs(now - self.step_back) <= SLACK_MS:
            return self._correct(max(now, self.step_back))
        self.step_back = now
        return None

    def _correct(self, to: int) -> int:
        by = abs(to - self.offset) // 1000
        self.offset, self.step_back = to, None
        return by
