from fastapi import HTTPException, Query

from app.core.errors import AppError


async def test_app_error_is_returned_in_the_error_envelope(app, client):
    @app.get("/api/boom")
    async def boom():
        raise AppError(409, "conflict_here", "Something conflicts")

    response = await client.get("/api/boom")

    assert response.status_code == 409
    assert response.json() == {"error": {"code": "conflict_here", "message": "Something conflicts"}}


async def test_unknown_route_answers_not_found_envelope(client):
    response = await client.get("/api/nope")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "not_found", "message": "Not Found"}}


async def test_wrong_method_answers_method_not_allowed_envelope(client):
    response = await client.post("/api/health")

    assert response.status_code == 405
    assert response.json() == {
        "error": {"code": "method_not_allowed", "message": "Method Not Allowed"}
    }


async def test_unmapped_http_status_uses_the_generic_code(app, client):
    @app.get("/api/teapot")
    async def teapot():
        raise HTTPException(status_code=418, detail="I'm a teapot")

    response = await client.get("/api/teapot")

    assert response.status_code == 418
    assert response.json() == {"error": {"code": "http_error", "message": "I'm a teapot"}}


async def test_validation_error_lists_each_invalid_field(app, client):
    @app.get("/api/square")
    async def square(n: int = Query()):
        return {"n": n * n}

    response = await client.get("/api/square", params={"n": "x"})

    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    assert body["details"][0]["loc"] == ["query", "n"]


def _depth(tb) -> int:
    n = 0
    while tb:
        n, tb = n + 1, tb.tb_next
    return n


def test_a_defined_error_is_fresh_on_every_raise():
    """A shared instance raised again keeps every earlier traceback (2, 4, 6… frames): a leak."""
    NOT_HERE = AppError.define(404, "not_here", "Not here", {"X-Why": "test"})

    def fail():
        raise NOT_HERE

    seen = []
    for _ in range(3):
        try:
            fail()
        except AppError as exc:
            seen.append(exc)

    assert [_depth(e.__traceback__) for e in seen] == [2, 2, 2]
    assert len({id(e) for e in seen}) == 3
    error = seen[0]
    assert isinstance(error, NOT_HERE)
    assert (error.status, error.code, error.message, error.headers) == (
        404,
        "not_here",
        "Not here",
        {"X-Why": "test"},
    )
    assert (NOT_HERE.status, NOT_HERE.code, NOT_HERE.__name__) == (404, "not_here", "NotHereError")
    seen[0].headers["X-More"] = "1"  # auth/router.py adds headers to a caught error
    assert seen[1].headers == {"X-Why": "test"}


def test_no_module_keeps_a_shared_error_instance():
    import importlib
    import pkgutil

    import app

    shared = []
    for module_info in pkgutil.walk_packages(app.__path__, "app."):
        module = importlib.import_module(module_info.name)
        for name, value in vars(module).items():
            values = value.values() if isinstance(value, dict) else [value]
            if any(isinstance(v, AppError) for v in values):
                shared.append(f"{module_info.name}.{name}")

    assert shared == []  # use AppError.define(...)
