"""How each board stands with the address it must push to (docs/plans/settings-page.md).

A saved address is a new revision, and its number is part of the push URL. A board is confirmed when
a push of its own arrives through the current one: nothing the board says proves as much, since its
"ok" may be about another address. Revision 0, imported from .env, needs no proof: it was in use.

What the poller remembers between tries lives in memory (`Link`; the platform is one process). A new
revision starts it afresh.
"""

import time
from dataclasses import dataclass

from app.devices.models import Device
from app.devices.network import NetworkConfig

OWN, ELSEWHERE, NONE = "own", "elsewhere", "none"

FIRST_PAUSE_S = 5
MAX_PAUSE_S = 300
UNCONFIRMED_S = 30  # unconfirmed for this long is a problem; less, still on its way
FAILING_AFTER = 3  # failed pushes in a row: one alone is normal


@dataclass
class Link:
    revision: int
    tries: int = 0  # in a row, without the board settled
    next_at: float = 0.0  # monotonic: nothing is tried before
    stopped: bool = False  # the board's firmware does not accept the URL: only a new one may
    recorded: bool = False  # this run of failures is already in the commands
    written: bool = False  # the board got its URL: it pushes on its own, no need to make it
    emptied: bool = False  # its URL was taken off to be written again: it must be
    unconfirmed_since: float | None = None  # monotonic; None: not read yet, or offline

    def ready(self) -> bool:
        return not self.stopped and time.monotonic() >= self.next_at

    def again(self) -> None:
        """Try later, each time a little more."""
        self.tries += 1
        pause = min(FIRST_PAUSE_S * 2 ** min(self.tries - 1, 10), MAX_PAUSE_S)
        self.next_at = time.monotonic() + pause

    def settled(self) -> None:
        self.tries, self.next_at, self.recorded = 0, 0.0, False


_links: dict[int, Link] = {}


def link(device_pk: int, revision: int) -> Link:
    known = _links.get(device_pk)
    if known is not None and known.revision > revision:
        return Link(revision)  # asked with an address replaced meanwhile: the newer one is kept
    if known is None or known.revision != revision:
        known = _links[device_pk] = Link(revision)
    return known


def forget(device_pk: int) -> None:
    _links.pop(device_pk, None)


def reset() -> None:
    _links.clear()


def confirmed(device: Device, config: NetworkConfig) -> bool:
    return config.revision == 0 or device.hub_confirmed == config.revision


def pushes_here(device: Device, config: NetworkConfig) -> bool:
    return (
        device.push_capable
        and device.push_state == "ok"
        and device.push_target == OWN
        and confirmed(device, config)
    )


def fails(device: Device) -> bool:
    return device.push_state == "failing" and (device.push_fails or 0) >= FAILING_AFTER


def expected(device: Device, config: NetworkConfig) -> bool:
    """Whether its pushes should come here: it points here, or it has not been asked yet since the
    address changed."""
    return device.push_capable and (
        device.push_target == OWN or device.hub_evaluated != config.revision
    )


def _on_its_way(device: Device, config: NetworkConfig) -> bool:
    """It should push here and there is no proof yet that it does."""
    return (
        device.push_capable
        and config.push_blocked is None
        and device.push_target != ELSEWHERE
        and (
            device.push_target != OWN or device.push_state == "off" or not confirmed(device, config)
        )
    )


def seen(device: Device, config: NetworkConfig) -> None:
    """The poller has read the board (or found it offline): keep since when it is unconfirmed."""
    entry = link(device.id, config.revision)
    if not device.online or not _on_its_way(device, config):
        entry.unconfirmed_since = None
    elif entry.unconfirmed_since is None:
        entry.unconfirmed_since = time.monotonic()


def status(device: Device, config: NetworkConfig) -> str:
    """What the board does with the address, for the Settings page."""
    if not device.push_capable:  # whatever the address, it is not for this board
        return "polled"
    if device.push_target == ELSEWHERE and not (device.online and device.token_refused):
        return "elsewhere"
    if not device.online:
        return "offline"
    if config.push_blocked:
        return "off"
    if device.token_refused:
        return "refused"
    if fails(device):
        return "failing"
    if _on_its_way(device, config):
        since = link(device.id, config.revision).unconfirmed_since
        late = since is not None and time.monotonic() - since >= UNCONFIRMED_S
        return "failing" if late else "checking"
    return "sending"
