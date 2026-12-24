"""The PIN asked before opening a door: creating it, changing it and the check on each command."""

import asyncio
import logging

import pytest
from sqlalchemy import select

from app.auth import pin as pins
from app.core import ratelimit
from app.core.config import get_settings
from app.core.db import get_sessionmaker
from app.core.security import create_access_token, hash_password
from app.devices.crypto import encrypt_token
from app.devices.models import Device, DeviceBoot, DeviceCommand
from app.devices.schemas import DeviceOut
from app.emails import sender
from app.users.models import AuthMethod, Role, User
from tests.fakeboard import BOOT, ENTITIES, garage_state
from tests.helpers import auth, last_code

HOST = "10.1.3.50"
PASSWORD = "correct horse battery"
RIGHT, WRONG = "4071", "9999"


@pytest.fixture
async def device(db, lan):
    lan.add(HOST)
    row = Device(
        device_id="garage-abc123",
        type="garage",
        name="Garage",
        host=HOST,
        token_encrypted=encrypt_token("board-token-1"),
        entities=ENTITIES,
        state=garage_state(rev=1),
        rev=1,
        boot_id=BOOT,
        online=True,
    )
    db.add(row)
    await db.flush()
    db.add(DeviceBoot(device_pk=row.id, board_boot_id=BOOT))
    await db.commit()
    return row


def headers_of(user):
    return auth(create_access_token(user.id, user.role.value))


@pytest.fixture
async def ana(make_user):
    """A user with a PIN, who signs in with a password."""
    user = await make_user("ana@example.com", pin_hash=hash_password(RIGHT))
    return user, headers_of(user)


@pytest.fixture
async def uxia(make_user):
    """A user with a PIN, who signs in with emailed codes."""
    user = await make_user(
        "uxia@example.com",
        auth_method=AuthMethod.otp,
        password=None,
        pin_hash=hash_password(RIGHT),
    )
    return user, headers_of(user)


async def send(client, headers, path="door/open", **body):
    return await client.post(f"/api/devices/1/entities/{path}", json=body, headers=headers)


async def put_pin(client, headers, pin, **proof):
    return await client.put("/api/auth/pin", json={"pin": pin, **proof}, headers=headers)


async def fresh(query):
    async with get_sessionmaker()() as session:
        return list(await session.scalars(query))


async def failures(user) -> int:
    return (await fresh(select(User).where(User.id == user.id)))[0].pin_failures


def answer(response):
    return response.status_code, response.json()["error"]["code"]


def commands_to(board):
    return [r.url.path for r in board.requests if r.method == "POST"]


# ---- the check before opening ----


@pytest.mark.parametrize("path", ["door/open", "door/toggle"])
async def test_the_right_pin_opens(client, lan, device, ana, path):
    response = await send(client, ana[1], path, pin=RIGHT)

    assert response.status_code == 200
    assert commands_to(lan.boards[HOST]) == [f"/api/v1/{path}"]


@pytest.mark.parametrize("path", ["door/open", "door/toggle"])
async def test_without_a_pin_created_nothing_opens(client, lan, device, make_user, path):
    headers = headers_of(await make_user("new@example.com"))

    assert answer(await send(client, headers, path)) == (409, "pin_not_set")
    assert answer(await send(client, headers, path, pin=RIGHT)) == (409, "pin_not_set")
    assert lan.boards[HOST].requests == []


async def test_an_opening_without_the_pin_costs_no_attempt(client, lan, device, ana):
    user, headers = ana

    assert answer(await send(client, headers)) == (422, "pin_required")
    # Half a PIN is not a guess either.
    assert answer(await send(client, headers, pin="407")) == (422, "validation_error")

    assert await failures(user) == 0
    assert lan.boards[HOST].requests == []


async def test_five_wrong_pins_in_a_row_block_it(client, lan, device, ana):
    user, headers = ana

    for left in (4, 3, 2, 1):
        response = await send(client, headers, pin=WRONG)
        assert answer(response) == (403, "pin_wrong")
        assert response.json()["error"]["attempts_left"] == left
    assert answer(await send(client, headers, pin=WRONG)) == (409, "pin_blocked")
    assert answer(await send(client, headers, pin=RIGHT)) == (409, "pin_blocked")

    assert await failures(user) == 5
    assert lan.boards[HOST].requests == []
    # Only the PIN is blocked: the rest goes on.
    assert (await send(client, headers, "light/on")).status_code == 200


async def test_the_right_pin_forgets_the_wrong_ones(client, device, ana):
    user, headers = ana
    await send(client, headers, pin=WRONG)
    await send(client, headers, pin=WRONG)

    assert (await send(client, headers, pin=RIGHT)).status_code == 200

    assert await failures(user) == 0


async def test_guesses_sent_at_once_count_one_by_one(client, lan, device, ana):
    user, headers = ana

    answers = await asyncio.gather(*(send(client, headers, pin=WRONG) for _ in range(9)))

    assert (
        sorted(a.json()["error"]["code"] for a in answers)
        == ["pin_blocked"] * 5 + ["pin_wrong"] * 4
    )
    assert await failures(user) == 5
    assert lan.boards[HOST].requests == []


async def test_each_user_has_their_own_pin(client, device, ana, make_user):
    other = await make_user("other@example.com", pin_hash=hash_password("1234"))

    assert answer(await send(client, headers_of(other), pin=RIGHT)) == (403, "pin_wrong")
    assert await failures(ana[0]) == 0


async def test_an_offline_board_costs_no_attempt(client, db, device, ana):
    user, headers = ana
    device.online = False
    await db.commit()

    assert answer(await send(client, headers, pin=WRONG)) == (409, "device_offline")
    assert await failures(user) == 0


@pytest.mark.parametrize("path", ["door/close", "door/stop", "light/on", "light/off"])
async def test_the_rest_needs_no_pin_and_ignores_one(client, lan, device, make_user, path):
    headers = headers_of(await make_user("new@example.com"))

    assert (await send(client, headers, path)).status_code == 200
    assert (await send(client, headers, path, pin=WRONG)).status_code == 200
    assert lan.boards[HOST].requests[-1].content == b""


async def test_the_pin_is_kept_nowhere(client, lan, device, ana, caplog):
    user, headers = ana
    with caplog.at_level(logging.DEBUG):
        refused = await send(client, headers, pin="8263")
        await send(client, headers, pin=RIGHT)

    rows = await fresh(select(DeviceCommand).order_by(DeviceCommand.id))
    assert [(r.user_id, r.command, r.result, r.status, r.params) for r in rows] == [
        (user.id, "open", "pin_wrong", None, {}),
        (user.id, "open", "ok", 200, {}),
    ]
    assert lan.boards[HOST].requests[-1].content == b""
    ours = "".join(r.getMessage() for r in caplog.records if r.name.startswith("app"))
    assert "8263" not in ours + refused.text
    assert RIGHT not in ours


@pytest.mark.parametrize(
    ("change", "code"),
    [({"is_active": False}, 401), ({"role": Role.none}, 403)],
)
async def test_an_account_changed_meanwhile_is_refused(db, ana, change, code):
    user, _ = ana
    async with get_sessionmaker()() as admin:
        for field, value in change.items():
            setattr(await admin.get(User, user.id), field, value)
        await admin.commit()

    with pytest.raises(pins.AppError) as refused:
        await pins.check(db, user.id, RIGHT)

    assert refused.value.status == code


async def test_an_account_deleted_meanwhile_is_refused(db):
    with pytest.raises(pins.AppError) as refused:
        await pins.check(db, 999, RIGHT)

    assert refused.value.status == 401


async def test_the_platform_says_which_commands_need_it(client, db, device, ana):
    device.entities = [
        {"id": "door", "type": "cover", "commands": ["open", "close"], "pin_commands": []},
        {"id": "blind", "type": "cover"},
        {"id": "light", "type": "light", "commands": ["on"], "pin_commands": ["on"]},
    ]
    await db.commit()

    entities = (await client.get("/api/devices/1", headers=ana[1])).json()["entities"]

    assert [e["pin_commands"] for e in entities] == [["open"], [], []]
    DeviceOut.model_validate(device)
    assert device.entities[0]["pin_commands"] == []  # what the board sent stays as it was


@pytest.mark.parametrize("commands", [5, True, "open", {"open": 1}, None, [["open"], 5]])
async def test_a_board_with_odd_commands_breaks_nothing(client, db, device, ana, commands):
    device.entities = [{"id": "door", "type": "cover", "commands": commands}]
    await db.commit()

    response = await client.get("/api/devices", headers=ana[1])

    assert response.status_code == 200
    assert response.json()["items"][0]["entities"][0]["pin_commands"] == []
    assert answer(await send(client, ana[1], pin=RIGHT)) == (404, "command_not_found")


async def test_the_user_is_free_while_the_board_is_called(db, ana):
    user, _ = ana

    assert await pins.check(db, user.id, RIGHT) is None

    async with get_sessionmaker()() as other:  # fails at once if the row were still locked
        query = select(User.id).where(User.id == user.id).with_for_update(nowait=True)
        assert await other.scalar(query) == user.id


# ---- creating and changing it ----


async def test_the_first_pin_needs_no_proof(client, device, make_user):
    headers = headers_of(await make_user("new@example.com"))

    response = await put_pin(client, headers, "1234")

    assert (response.status_code, response.json()["pin"]) == (200, "set")
    assert (await send(client, headers, pin="1234")).status_code == 200


@pytest.mark.parametrize("pin", ["", "123", "12345", "12a4", "١٢٣٤", "1234\n", None])
async def test_a_pin_is_four_digits(client, uxia, pin):
    _, headers = uxia
    await client.post("/api/auth/pin/code", headers=headers)
    code = last_code("uxia@example.com")

    assert answer(await put_pin(client, headers, pin, code=code)) == (422, "validation_error")
    # The code was not spent on it.
    assert (await put_pin(client, headers, "1234", code=code)).status_code == 200


async def test_first_pins_at_once_leave_one(client, make_user):
    headers = headers_of(await make_user("new@example.com"))

    answers = await asyncio.gather(*(put_pin(client, headers, f"000{n}") for n in range(4)))

    assert sorted(a.status_code for a in answers) == [200, 403, 403, 403]


async def test_changing_it_needs_the_password(client, device, ana):
    user, headers = ana
    for _ in range(5):
        await send(client, headers, pin=WRONG)

    assert answer(await put_pin(client, headers, "1234")) == (403, "proof_required")
    wrong = await put_pin(client, headers, "1234", password="no")
    assert answer(wrong) == (400, "invalid_credentials")
    assert answer(await put_pin(client, headers, "1234", code="123456")) == (400, "method_mismatch")
    both = await put_pin(client, headers, "1234", code="123456", password=PASSWORD)
    assert answer(both) == (400, "invalid_request")
    assert await failures(user) == 5

    response = await put_pin(client, headers, "1234", password=PASSWORD)

    assert (response.status_code, response.json()["pin"]) == (200, "set")
    assert answer(await send(client, headers, pin=RIGHT)) == (403, "pin_wrong")
    assert (await send(client, headers, pin="1234")).status_code == 200


async def test_wrong_passwords_lock_as_when_signing_in(client, ana):
    _, headers = ana
    for _ in range(get_settings().lockout_attempts):
        await put_pin(client, headers, "1234", password="no")

    response = await put_pin(client, headers, "1234", password=PASSWORD)

    assert answer(response) == (429, "locked")


async def test_changing_it_with_an_emailed_code(client, uxia):
    _, headers = uxia
    assert (await client.post("/api/auth/pin/code", headers=headers)).status_code == 204
    code = last_code("uxia@example.com")
    assert "PIN" in sender.outbox[-1]["Subject"]

    assert answer(await put_pin(client, headers, "1234")) == (403, "proof_required")
    mismatch = await put_pin(client, headers, "1234", password=PASSWORD)
    assert answer(mismatch) == (400, "method_mismatch")
    wrong = await put_pin(client, headers, "1234", code="000000" if code != "000000" else "1")
    assert answer(wrong) == (400, "invalid_credentials")
    assert (await put_pin(client, headers, "1234", code=code)).json()["pin"] == "set"
    # A code works once.
    again = await put_pin(client, headers, "5678", code=code)
    assert answer(again) == (400, "invalid_credentials")


async def test_password_accounts_get_no_code(client, ana):
    response = await client.post("/api/auth/pin/code", headers=ana[1])

    assert answer(response) == (400, "method_mismatch")
    assert sender.outbox == []


async def test_codes_have_a_limit_of_their_own(client, uxia, monkeypatch):
    user, headers = uxia
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    for _ in range(ratelimit.LOGIN_EMAIL.limit):  # somebody who knows the address used it up
        ratelimit.LOGIN_EMAIL.hit(user.email)

    codes = [
        (await client.post("/api/auth/pin/code", headers=headers)).status_code for _ in range(4)
    ]

    assert codes == [204, 204, 204, 429]


async def test_without_email_no_code_is_spent(client, uxia, monkeypatch):
    _, headers = uxia
    monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)
    monkeypatch.setattr(get_settings(), "email_backend", "smtp")
    for _ in range(4):
        response = await client.post("/api/auth/pin/code", headers=headers)
        assert answer(response) == (503, "email_not_configured")

    monkeypatch.setattr(get_settings(), "email_backend", "memory")
    assert (await client.post("/api/auth/pin/code", headers=headers)).status_code == 204


async def test_accounts_without_access_have_no_pin(client, make_user):
    headers = headers_of(await make_user("waiting@example.com", role=Role.none))

    assert answer(await put_pin(client, headers, "1234")) == (403, "forbidden")
    assert (await client.post("/api/auth/pin/code", headers=headers)).status_code == 403


async def test_every_session_answer_says_whether_there_is_a_pin(client, make_user):
    await make_user("ana@example.com", role=Role.admin, pin_hash=hash_password(RIGHT))
    login = await client.post(
        "/api/auth/login/verify", json={"email": "ana@example.com", "password": PASSWORD}
    )
    headers = auth(login.json()["access_token"])
    change = {"current_password": PASSWORD, "new_password": "another good one"}

    users = [
        login.json()["user"],
        (await client.post("/api/auth/refresh")).json()["user"],
        (await client.get("/api/auth/me", headers=headers)).json(),
        (await client.patch("/api/auth/me", json={"language": "gl"}, headers=headers)).json(),
        (await client.post("/api/auth/change-password", json=change, headers=headers)).json()[
            "user"
        ],
    ]

    assert [u["pin"] for u in users] == ["set"] * 5
    assert not any("pin_hash" in u or "pin_failures" in u for u in users)
    listed = (await client.get("/api/users", headers=headers)).json()["items"]
    assert all("pin" not in u for u in listed)
