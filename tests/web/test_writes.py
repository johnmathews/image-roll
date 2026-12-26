"""``GET /api/health`` says when a change is still being made (``web/writes.py``)."""

from __future__ import annotations

import asyncio

import pytest
from starlette.types import Message, Receive, Scope, Send

from image_roll.web.writes import CountWrites, WritesInProgress


def _during(method: str, *, fails: bool = False) -> tuple[int, int]:
    """The count while a request is being answered, and after it."""
    writes = WritesInProgress()
    seen: list[int] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(writes.count)
        if fails:
            raise RuntimeError("the endpoint failed")

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        pass

    async def one() -> None:
        await CountWrites(app, writes=writes)({"type": "http", "method": method}, receive, send)

    if fails:
        with pytest.raises(RuntimeError):
            asyncio.run(one())
    else:
        asyncio.run(one())
    return seen[0], writes.count


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_a_request_that_may_change_something_counts_until_it_is_answered(method: str) -> None:
    assert _during(method) == (1, 0)


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
def test_a_plain_read_does_not_count(method: str) -> None:
    assert _during(method) == (0, 0)


def test_a_request_that_fails_does_not_count_for_ever() -> None:
    assert _during("POST", fails=True) == (1, 0)


def test_the_start_of_the_server_is_no_request() -> None:
    writes = WritesInProgress()
    reached: list[str] = []

    async def app(scope: Scope, receive: Receive, send: Send) -> None:
        reached.append(scope["type"])

    async def receive() -> Message:
        return {"type": "lifespan.startup"}

    async def send(message: Message) -> None:
        pass

    asyncio.run(CountWrites(app, writes=writes)({"type": "lifespan"}, receive, send))
    assert (reached, writes.count) == (["lifespan"], 0)
