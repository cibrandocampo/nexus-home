"""A cap on the upload's body, enforced while it arrives.

FastAPI reads a multipart form (and Starlette spools its file to /tmp, a tmpfs in production) before
any dependency runs, the admin check included. This middleware stops a body over the limit first:
at once when Content-Length says so, or as soon as more bytes than allowed have arrived.
"""

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import get_settings
from app.core.errors import error_body

PATH = "/api/firmware/upload"
OVERHEAD = 16_384  # the form's boundaries and two short fields


def _limit() -> int:
    return get_settings().firmware_max_bytes + OVERHEAD


def _too_large() -> JSONResponse:
    return JSONResponse(
        error_body("file_too_large", "The file is too large for this device"), status_code=413
    )


class UploadLimitMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] != PATH:
            await self.app(scope, receive, send)
            return
        limit = _limit()
        headers = dict(scope["headers"])
        try:
            announced = int(headers.get(b"content-length", b"0"))
        except ValueError:
            announced = 0
        if announced > limit:
            await _too_large()(scope, receive, send)
            return
        seen = 0
        over = False
        replaced = False

        async def counting_receive() -> Message:
            nonlocal seen, over
            if over:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    # Stop here: the parser sees a client that went away and the app answers an
                    # error, which is replaced below.
                    over = True
                    return {"type": "http.disconnect"}
            return message

        async def replacing_send(message: Message) -> None:
            nonlocal replaced
            if not over:
                await send(message)
            elif not replaced:
                replaced = True
                await _too_large()(scope, receive, send)

        try:
            await self.app(scope, counting_receive, replacing_send)
        except Exception:
            if not over:
                raise
        if over and not replaced:
            await _too_large()(scope, receive, send)
