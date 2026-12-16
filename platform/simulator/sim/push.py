"""The board's state push (firmware 2.1.0, `firmware/push.cpp`): on every `rev` change the board
POSTs `{"device_id", "state"}` to its `hub_url` with its bearer token.

As the firmware:
- pending when `rev` differs from the last pushed one, or after a failed attempt (retried with the
  *current* state after the back-off, even if `rev` did not change, until one push succeeds);
- changes during a back-off or an attempt fold into the next push (the state is built at send time);
- any 2xx is a success (the platform answers 202 to pushes it ignores during an update);
- back-off 5, 10, 20, 40, then 60 simulated seconds; `fails` counts consecutive failures (0 after
  a success, saturates at 65535); `state` is `ok`, `failing`, or `off` without a hub URL or a token
  and while the board is silent (restarting, flashing, offline); coming back from off, or with a new
  hub URL or token, starts over: the current state is pushed at once, without a back-off;
- one attempt is bounded (1 s), like the board's.

A test hook pauses it (`/sim/push_pause`): nothing is sent until `/sim/push_resume`, as pushes lost
on the way, so the platform's heartbeat must catch up.
"""

import httpx2

BACKOFF_S = (5, 10, 20, 40, 60)
TIMEOUT_S = 1.0
FAILS_MAX = 65535

# Tests replace it with an httpx2.MockTransport; None means the real network.
transport: httpx2.AsyncBaseTransport | None = None


class Pusher:
    def __init__(self, device) -> None:
        self.device = device
        self.paused = False
        self.sent = 0  # pushes the platform accepted (2xx)
        self.failed = 0  # attempts that failed
        self.reset()

    def reset(self) -> None:
        """The board restarted: the push status lives in RAM."""
        self.pushed_rev: int | None = None
        self.retry = False
        self.fails = 0
        self.status = "off"
        self.next_at = 0.0
        self.target: tuple[str, str] | None = None  # hub URL and token pushed to

    def off(self) -> bool:
        d = self.device
        return not d.settings.hub_url or not d.settings.token or d.down_for() > 0

    def json(self) -> dict:
        return {"state": "off" if self.off() else self.status, "fails": self.fails}

    def due(self) -> bool:
        if self.off() or self.paused:
            return False
        pending = self.retry or self.device.garage.rev != self.pushed_rev
        return pending and self.device.now() >= self.next_at

    async def step(self) -> None:
        """One turn of the loop: an attempt when one is due (push.cpp loop)."""
        if self.off():  # a fresh start when it comes back: the current state is pushed at once
            self.status = "off"
            self._start_over()
            return
        target = (self.device.settings.hub_url, self.device.settings.token)
        if target != self.target:  # another platform or token: pushed to at once, no back-off
            self.target = target
            self._start_over()
        if not self.due():
            return
        d = self.device
        state = d.state()
        ok = await self._post(
            d.settings.hub_url,
            d.settings.token,
            {"device_id": d.identity.id, "state": state},
        )
        if ok:
            self.sent += 1
            self.pushed_rev = state["rev"]
            self.retry = False
            self.fails = 0
            self.status = "ok"
            self.next_at = 0.0
        else:
            self.failed += 1
            self.retry = True
            self.fails = min(self.fails + 1, FAILS_MAX)
            self.status = "failing"
            wait = BACKOFF_S[min(self.fails, len(BACKOFF_S)) - 1]
            self.next_at = d.now() + wait / d.speed

    def _start_over(self) -> None:
        self.pushed_rev = None
        self.retry = False
        self.fails = 0
        self.next_at = 0.0

    async def _post(self, url: str, token: str, body: dict) -> bool:
        async with httpx2.AsyncClient(
            transport=transport, follow_redirects=False, trust_env=False
        ) as client:
            try:
                r = await client.post(
                    url,
                    json=body,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=TIMEOUT_S,
                )
            except httpx2.HTTPError:
                return False
        return 200 <= r.status_code < 300
