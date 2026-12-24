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
