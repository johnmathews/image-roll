"""A cap on the size of a request body.

The API takes small JSON objects. Without a cap a caller, logged in or not,
could have the server read any amount into memory before the endpoint refuses
it. :class:`BodyLimit` refuses a body that says it is too large before a byte
is read, and stops reading one that turns out to be.
"""

from __future__ import annotations

from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from image_roll.web.errors import error_response

BODY_TOO_LARGE = "body_too_large"
#: The largest request body read. The largest the review app sends, 500 shot ids, is 10 KiB.
MAX_BODY_BYTES = 64 * 1024


class BodyLimit:
    """ASGI middleware: answer 413 to a request whose body is larger than the cap."""

    def __init__(self, app: ASGIApp, *, max_bytes: int = MAX_BODY_BYTES) -> None:
        self._app = app
        self._max = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        refusal = _too_large(scope["method"], scope["path"], self._max)
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdecimal() and int(declared) > self._max:
            await refusal(scope, receive, send)
            return

        read = 0
        started = False
        refused = False

        async def counted() -> Message:
            nonlocal read, refused
            if refused:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                read += len(message.get("body", b""))
                if read > self._max:
                    # Answer now, and tell the app the caller has gone so it stops reading.
                    if not started:
                        await refusal(scope, receive, send)
                    refused = True
                    return {"type": "http.disconnect"}
            return message

        async def once(message: Message) -> None:
            nonlocal started
            if refused:
                return  # the 413 is the response. What the app says after it is dropped
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self._app(scope, counted, once)
        except Exception:
            # The app was told the caller had gone, and may fail on that. The caller has
            # its answer already. Any other failure is the app's own and is passed on.
            if not refused:
                raise


def _too_large(method: str, path: str, limit: int) -> JSONResponse:
    return error_response(
        413,
        BODY_TOO_LARGE,
        f"The request {method} {path[:80]} was not read: its body is larger than "
        f"{limit // 1024} KiB, the most this server takes. Nothing was changed.",
        "Send a smaller body. A request that names many shots can be sent as several "
        "requests of up to 500 shots each.",
    )
