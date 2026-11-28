"""In-process event bus for device changes (one app instance, one event loop).

The poller publishes; the history collector (and later a Home Assistant adapter or a live push to
browsers) subscribes. A subscriber that falls behind loses its oldest events, never blocks the
poller.
"""

import asyncio
from dataclasses import dataclass

QUEUE_SIZE = 256


@dataclass(frozen=True)
class StateChanged:
    device_pk: int
    rev: int


@dataclass(frozen=True)
class WentOnline:
    device_pk: int


@dataclass(frozen=True)
class WentOffline:
    device_pk: int


@dataclass(frozen=True)
class Rebooted:
    device_pk: int
    uptime_s: int


@dataclass(frozen=True)
class UpdateStarted:
    """A firmware update began (Home Assistant's `update` entity: `in_progress` on)."""

    device_pk: int
    update_id: int
    version: str


@dataclass(frozen=True)
class UpdateFinished:
    """It ended: `result` is `ok`, `failed:<code>`, `wrong_version`, `timeout` or `interrupted`."""

    device_pk: int
    update_id: int
    result: str


Event = StateChanged | WentOnline | WentOffline | Rebooted | UpdateStarted | UpdateFinished


class Bus:
    def __init__(self) -> None:
        self._queues: list[asyncio.Queue[Event]] = []

    def subscribe(self, size: int = QUEUE_SIZE) -> asyncio.Queue[Event]:
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=size)
        self._queues.append(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[Event]) -> None:
        if queue in self._queues:
            self._queues.remove(queue)

    def publish(self, event: Event) -> None:
        for queue in self._queues:
            if queue.full():
                queue.get_nowait()  # drop the oldest
            queue.put_nowait(event)

    def reset(self) -> None:
        self._queues.clear()


bus = Bus()
