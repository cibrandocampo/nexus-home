"""The board's date, with the rules of firmware/clock.cpp and garage.cpp offerTime."""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import Board

from sim import clock

T0 = datetime(2026, 12, 23, 17, tzinfo=UTC)
S0 = int(T0.timestamp())


def text(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def tell(board: Board, seconds: float = 0) -> None:
    """A read that carries the time: T0, or that many seconds later."""
    r = board.get("state", headers={"Nexus-Time": text(T0 + timedelta(seconds=seconds))})
    assert r.status_code == 200


def now(board: Board) -> int | None:
    g = board.device.garage
    return g.clock.at(g.alive_s)


def corrections(board: Board) -> list[int]:
    return [e["value"] for e in reversed(board.events()) if e["event"] == "clock_set"]


def test_parse():
    assert clock.parse("2026-12-23T17:00:00.123Z") == S0 * 1000 + 123
    assert clock.parse("2024-02-29T12:00:00.000Z") == 1709208000000
    assert clock.parse("2099-12-31T23:59:59.999Z") == 4102444799999


@pytest.mark.parametrize(
    "bad",
    [
        "yesterday",
        "2026-12-23T17:00:00Z",
        "2026-12-23T17:00:00.1234Z",
        "2026-12-23 17:00:00.123Z",
        "2026-02-29T00:00:00.000Z",
        "2026-01-01T24:00:00.000Z",
        "2026-01-01T00:00:60.000Z",
        "2023-12-31T23:59:59.999Z",
        "2100-01-01T00:00:00.000Z",
        "\u0662026-12-23T17:00:00.123Z",
    ],
)
def test_parse_refuses(bad):
    assert clock.parse(bad) is None


def test_no_date_until_a_request_with_the_token_brings_it(board: Board):
    header = {"Nexus-Time": text(T0)}
    assert now(board) is None
    board.get("state", auth=False, headers=header)
    board.get("health", auth=False, headers=header)
    assert board.get("state", headers={"Nexus-Time": "yesterday"}).status_code == 200
    assert now(board) is None

    rev = board.state()["rev"]
    tell(board)

    assert now(board) == S0
    assert corrections(board) == [0]
    assert board.state()["rev"] == rev  # not a change of state


def test_ahead_at_once_and_behind_only_when_two_agree(board: Board):
    tell(board)
    tell(board, 2)
    tell(board, -2)
    assert now(board) == S0
    tell(board, 5)
    assert now(board) == S0 + 5
    tell(board, -60)
    assert now(board) == S0 + 5
    tell(board, -58.5)
    assert now(board) == S0 - 59  # the later of the two


def test_a_good_time_between_two_late_ones_forgets_the_first(board: Board):
    tell(board)
    for seconds in (-6, 0, -6):
        tell(board, seconds)
    assert now(board) == S0


def test_late_times_that_do_not_agree(board: Board):
    tell(board)
    tell(board, -6)
    tell(board, -60)
    assert now(board) == S0
    tell(board, -60)
    assert now(board) == S0 - 60


def test_large_corrections_are_logged_once_an_hour(board: Board):
    tell(board)
    tell(board, 9)
    tell(board, 30)
    tell(board, 60)
    assert corrections(board) == [0, 21]
    board.wait(3600)
    tell(board, 3600 + 100)
    assert corrections(board) == [0, 21, 40]


def test_dates_count_real_seconds_at_any_speed():
    board = Board(speed=10)
    tell(board)
    board.wait(30)
    assert now(board) == S0 + 30
    tell(board, 30)
    tell(board, 30)  # twice: a clock running on simulated seconds would step back now
    assert corrections(board) == [0]
    assert now(board) == S0 + 30


def test_a_restart_forgets_the_date(board: Board):
    tell(board)
    board.hook("power_cycle")
    board.wait(5)
    assert now(board) is None


# ---- in the answers ----


def ago(iso: str | None) -> float:
    """Seconds from a date of the answers to T0."""
    return (T0 - datetime.fromisoformat(iso)).total_seconds()


def test_what_happened_before_the_first_time_is_dated_backwards(board: Board):
    board.wait(10)
    board.post("light/on")
    board.wait(5)
    tell(board)
    s = board.state()
    assert (ago(s["time"]), ago(s["booted_at"]), ago(s["door"]["changed_at"])) == (0, 15, 15)
    assert ago(s["light"]["off_at"]) == -115
    log = board.get("log").json()
    assert (log["boot_id"], ago(log["time"])) == (s["boot_id"], 0)
    assert [(e["seq"], e["event"], ago(e["at"])) for e in log["events"]] == [
        (5, "clock_set", 0),
        (4, "light_on", 5),
        (3, "wifi_up", 15),
        (2, "door_closed", 15),
        (1, "boot", 15),
    ]


def test_dates_already_given_survive_a_correction(board: Board):
    tell(board)
    board.wait(10)
    board.post("door/open")
    tell(board, 40)  # 30 s ahead
    s = board.state()
    assert (ago(s["time"]), ago(s["door"]["changed_at"]), ago(s["booted_at"])) == (-40, -10, 0)


def test_a_light_without_a_timer_has_no_date_to_switch_off(board: Board):
    tell(board)
    board.post("light/on?duration=0")
    assert board.state()["light"]["off_at"] is None


def test_every_restart_draws_a_boot_id_and_numbers_from_one(board: Board):
    first = board.state()["boot_id"]
    assert len(first) == 8 and int(first, 16) >= 0
    board.wait(60)
    assert board.state()["boot_id"] == first
    board.hook("power_cycle")
    second = board.state()["boot_id"]
    assert second != first
    assert [e["seq"] for e in board.events()] == [3, 2, 1]
    board.hook("boot_id", {"value": "0000000a"})
    board.hook("power_cycle")
    assert board.state()["boot_id"] == "0000000a"
    board.hook("boot_id")
    board.hook("power_cycle")
    assert board.state()["boot_id"] == "0000000a"
    board.hook("power_cycle")
    assert board.state()["boot_id"] != "0000000a"


def test_numbers_go_on_when_the_log_is_full(board: Board):
    for _ in range(40):
        board.post("light/toggle")
        board.post("light/toggle")
    seqs = [e["seq"] for e in board.events()]
    assert seqs == list(range(83, 83 - 64, -1))


def test_the_clock_hook_moves_only_the_date(board: Board):
    assert board.hook("clock", {"offset_s": 5}).status_code == 409
    tell(board)
    board.wait(100)
    board.hook("clock", {"offset_s": -30})
    s = board.state()
    assert (s["uptime_s"], ago(s["time"])) == (100, -70)


def test_the_lag_hook_holds_the_uptime_back_without_a_restart(board: Board):
    tell(board)
    board.wait(100)
    before = board.state()
    board.hook("uptime_lag", {"seconds": 90})
    s = board.state()
    assert (s["uptime_s"], ago(s["time"]), s["boot_id"]) == (10, -10, before["boot_id"])
    tell(board, 100)  # the next request puts the date right
    assert ago(board.state()["time"]) == -100
