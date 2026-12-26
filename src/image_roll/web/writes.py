"""How many requests that may change something the app is answering now.

``GET /api/health`` says it, for the script that upgrades the server (docs/self-upgrade.md): the
server logs a request only when it has answered, and an approve that copies a large roll takes
minutes. Stopping the app in the middle would cut it off.
"""

from __future__ import annotations

from starlette.types import ASGIApp, Receive, Scope, Send

_READS = frozenset({"GET", "HEAD", "OPTIONS"})


class WritesInProgress:
    """The count. Only the event loop changes it, and ``serve`` runs one worker."""

    def __init__(self) -> None:
        self.count = 0


class CountWrites:
    """ASGI middleware: count a request from its start until it is answered or has failed."""

    def __init__(self, app: ASGIApp, *, writes: WritesInProgress) -> None:
        self._app = app
        self._writes = writes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in _READS:
            await self._app(scope, receive, send)
            return
        self._writes.count += 1
        try:
            await self._app(scope, receive, send)
        finally:
            self._writes.count -= 1
