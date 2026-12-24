"""The state push, as firmware/push.cpp does it (2.1.0), and the contract around it."""

import asyncio
import json

import httpx2
import pytest
from conftest import TOKEN, Board
from starlette.testclient import TestClient

from sim import push
from sim.app import device_from_env, make_app

HUB = "http://10.1.1.20:8000/api/devices/push/0123456789abcdef"


class Hub:
    """The platform's push endpoint: answers with `status` and records the pushes it accepted."""

    def __init__(self) -> None:
        self.status: int | Exception = 202
        self.received: list[dict] = []
        self.headers: list[httpx2.Headers] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if isinstance(self.status, Exception):
            raise self.status
        if 200 <= self.status < 300:
            self.received.append(json.loads(request.content))
            self.headers.append(request.headers)
        return httpx2.Response(self.status)


@pytest.fixture
def hub(monkeypatch) -> Hub:
    h = Hub()
    monkeypatch.setattr(push, "transport", httpx2.MockTransport(h))
    return h


def step(board: Board) -> None:
    board.device.sync()
    asyncio.run(board.device.pusher.step())


def connect(board: Board, url: str = HUB) -> None:
    assert board.post("settings", json={"hub_url": url}).status_code == 200


# ---- contract ----


def test_info_announces_push(board):
    assert board.get("info").json()["push"] is True


def test_state_carries_the_network_and_the_push_status(board):
    s = board.state()
    assert s["wifi"]["ssid"] == "nexus-sim"
    assert s["push"] == {"state": "off", "fails": 0}


def test_the_network_name_comes_from_sim_ssid():
    device = device_from_env({"SIM_ID": "garage-0000aa", "SIM_SSID": "Casa", "SIM_IP": "10.0.0.1"})
    assert device.state()["wifi"]["ssid"] == "Casa"


def test_hub_url_is_stored_and_returned(board):
    r = board.post("settings", json={"hub_url": HUB})
    assert r.status_code == 200
    assert r.json()["settings"]["hub_url"] == HUB
    assert board.get("settings", headers=board.auth).json()["hub_url"] == HUB
    assert board.events()[0]["event"] == "settings_changed"  # only hub_url changed: saved


@pytest.mark.parametrize(
    "url",
    [
        "http://hub.lan:8000/push",
        "https://10.1.1.20/push",
        "http://10.1.1.20:0/push",
        "http://10.1.1.20:70000/push",
        "http://10.1.1.256/push",
        "http://10.1.1/push",
        "http://10.1.1.20.5/push",
        "http://10.1.1.20",
        "http://10.1.1.20:/push",
        "http://10.1.1.20/pu sh",
        "http://10.1.1.20/push\r",
        "http://10.1.1.20/push\n",
        "http://1000.1.1.20/push",
        "http://10.1.1.20/" + "a" * 79,  # 96 characters
    ],
)
def test_invalid_hub_urls_are_refused(board, url):
    r = board.post("settings", json={"hub_url": url})
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "invalid_hub_url"


def test_valid_hub_urls_are_accepted(board):
    for url in (
        "",
        "http://192.168.1.2/",
        "http://0.0.0.0:65535/p",
        "http://10.1.1.20/" + "a" * 78,
    ):
        assert board.post("settings", json={"hub_url": url}).status_code == 200, url


def test_push_status_does_not_move_rev(board, hub):
    connect(board)
    rev = board.state()["rev"]
    hub.status = 500
    step(board)
    assert board.state()["push"]["state"] == "failing"
    assert board.state()["rev"] == rev


# ---- the push loop ----


def test_a_command_pushes_the_new_state_with_the_token(board, hub):
    connect(board)
    step(board)  # the first push after the URL is set: rev differs from "never pushed"
    assert len(hub.received) == 1
    board.post("light/on")
    step(board)
    assert len(hub.received) == 2
    body = hub.received[-1]
    assert body["device_id"] == "garage-abc123"
    assert body["state"]["light"]["state"] == "on"
    assert body["state"]["rev"] == board.state()["rev"]
    assert hub.headers[-1]["authorization"] == f"Bearer {TOKEN}"
    assert board.state()["push"] == {"state": "ok", "fails": 0}


def test_nothing_is_pushed_without_a_change(board, hub):
    connect(board)
    step(board)
    for _ in range(5):  # RSSI changes on every read, the uptime too: not a change
        board.state()
        board.wait(1)
        step(board)
    assert len(hub.received) == 1


def test_a_failed_push_backs_off_and_retries_the_current_state(board, hub):
    connect(board)
    hub.status = httpx2.ConnectError("refused")
    step(board)
    assert board.state()["push"] == {"state": "failing", "fails": 1}
    waits = []
    for expected_fails in range(2, 7):
        before = board.device.pusher.failed
        t0 = board.clock.t
        while board.device.pusher.failed == before:
            board.wait(1)
            step(board)
        waits.append(round(board.clock.t - t0))
        assert board.state()["push"]["fails"] == expected_fails
    assert waits == [5, 10, 20, 40, 60]
    # Retried although rev did not change; the hub comes back: the current state goes through.
    hub.status = 202
    board.post("light/on")
    board.wait(60)
    step(board)
    assert hub.received[-1]["state"]["light"]["state"] == "on"
    assert board.state()["push"] == {"state": "ok", "fails": 0}


def test_changes_during_a_back_off_fold_into_one_push(board, hub):
    connect(board)
    hub.status = 503
    step(board)
    hub.status = 202
    for _ in range(3):
        board.post("light/toggle")
        step(board)  # still backing off
    assert hub.received == []
    board.wait(5)
    step(board)
    assert len(hub.received) == 1
    assert hub.received[0]["state"]["rev"] == board.state()["rev"]


@pytest.mark.parametrize("status", [200, 202, 204])
def test_any_2xx_is_a_success(board, hub, status):
    connect(board)
    hub.status = status
    step(board)
    assert board.state()["push"] == {"state": "ok", "fails": 0}


@pytest.mark.parametrize("status", [400, 404, 500])
def test_an_error_answer_is_a_failure(board, hub, status):
    connect(board)
    hub.status = status
    step(board)
    assert board.state()["push"]["state"] == "failing"


def test_fails_saturate(board, hub):
    connect(board)
    hub.status = 500
    step(board)  # the first push to this hub, failed
    board.device.pusher.fails = push.FAILS_MAX
    board.wait(60)
    step(board)
    assert board.state()["push"]["fails"] == push.FAILS_MAX


def test_push_is_off_without_a_hub_url(board, hub):
    board.post("light/on")
    step(board)
    assert hub.received == []
    assert board.state()["push"]["state"] == "off"


def test_push_is_off_without_a_token(hub):
    board = Board(token="")
    board.device.settings.hub_url = HUB
    step(board)
    assert hub.received == []
    assert board.device.state()["push"]["state"] == "off"


def test_push_is_off_while_the_board_is_silent(board, hub):
    connect(board)
    board.hook("offline", json={"seconds": 10})
    step(board)
    assert hub.received == []
    board.wait(11)
    step(board)
    assert len(hub.received) == 1


def test_back_from_silence_it_pushes_again_without_a_change(board, hub):
    # As push.cpp: going off forgets what was pushed, so the platform hears from the board as soon
    # as it answers again, even with the same rev (it may have marked it offline meanwhile).
    connect(board)
    step(board)
    assert len(hub.received) == 1
    board.hook("offline", json={"seconds": 10})
    step(board)
    board.wait(11)
    step(board)
    assert len(hub.received) == 2
    assert hub.received[1]["state"]["rev"] == hub.received[0]["state"]["rev"]
    assert board.state()["push"] == {"state": "ok", "fails": 0}


def test_a_new_hub_url_is_pushed_to_at_once(board, hub):
    connect(board)
    hub.status = 500
    for _ in range(4):  # a 40 s back-off ahead
        board.wait(60)
        step(board)
    assert board.device.pusher.fails == 4
    hub.status = 202
    connect(board, "http://10.1.1.21:8000/api/devices/push/fedcba9876543210")  # taken over
    step(board)
    assert len(hub.received) == 1
    assert board.state()["push"] == {"state": "ok", "fails": 0}


def test_a_restart_clears_the_push_status_and_pushes_again(board, hub):
    connect(board)
    hub.status = 500
    step(board)
    assert board.device.pusher.fails == 1
    board.hook("power_cycle")
    hub.status = 202
    step(board)
    assert board.state()["push"] == {"state": "ok", "fails": 0}
    assert len(hub.received) == 1


def test_pause_loses_pushes_until_resume(board, hub):
    connect(board)
    step(board)
    board.hook("push_pause")
    board.post("light/on")
    step(board)
    assert len(hub.received) == 1
    board.hook("push_resume")
    step(board)
    assert len(hub.received) == 2
    assert hub.received[-1]["state"]["light"]["state"] == "on"


def test_status_counts_pushes_and_requests(board, hub):
    connect(board)
    step(board)
    hub.status = 500
    board.post("light/on")
    step(board)
    board.state()
    board.state()
    board.get("info")
    status = board.client.get("/sim/status").json()
    assert status["push"] == {"sent": 1, "failed": 1}
    assert status["requests"]["/api/v1/state"] == 2
    assert status["requests"]["/api/v1/info"] == 1
    assert status["requests"]["/api/v1/settings"] == 1
    assert status["requests"]["/api/v1/light/on"] == 1


def test_the_background_loop_pushes(hub):
    """The app's own loop (real time, fast speed) sends the push without a test step."""
    board = Board()
    board.device.settings.hub_url = HUB

    with TestClient(make_app(board.device, background=True)) as client:
        client.portal.call(asyncio.sleep, 0.2)
    assert hub.received and hub.received[0]["device_id"] == "garage-abc123"


def test_the_back_off_follows_the_simulated_speed(board, hub):
    board.device.speed = 10.0  # 5 simulated seconds are half a real one
    connect(board)
    hub.status = 500
    step(board)
    board.wait(0.4)
    step(board)
    assert board.device.pusher.failed == 1
    board.wait(0.1)
    step(board)
    assert board.device.pusher.failed == 2
