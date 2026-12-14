"""The documentation server's answer to a question, relayed as server-sent events.

The image-roll server sends the question to the documentation server's chat
(``POST /api/chat/stream``) with no token, so the chat runs on the public scope and reads
only the sources marked public there (ADR-0017). It passes on what the chat streams back:
progress while the chat works, then the answer and the image-roll docs it read, or one
``error`` event when no answer comes, whatever the failure. :class:`EventStream` stops
the relay, and with it the documentation server's stream, when the browser goes.
``docs/api.md`` §4.16 describes the events.
"""

from __future__ import annotations

import json
import re
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass
from enum import Enum
from typing import Any

import anyio
import httpx
from starlette.responses import StreamingResponse
from starlette.types import Receive, Scope, Send

from image_roll.search.docs import (
    REQUEST_FAILED,
    SOURCE,
    DocsServer,
    NoAnswer,
    client,
    doc_link,
    log_no_answer,
    logger,
    read_capped,
)

#: Seconds to connect to the documentation server.
ASK_CONNECT_TIMEOUT = 5.0
#: Seconds the documentation server may send nothing, not even a keep-alive. It sends
#: one every 15 seconds while its chat works.
ASK_QUIET_TIMEOUT = 45.0
#: Seconds from the question to the answer.
ASK_TOTAL_TIMEOUT = 180.0
#: The largest event read, in bytes. An answer is a few KiB.
MAX_EVENT_BYTES = 256 * 1024
#: The longest question taken, in characters.
MAX_QUESTION = 1000
#: The most sources one answer lists.
MAX_SOURCES = 20
#: The longest doc id taken from the chat, in characters.
_MAX_DOC_ID = 1000
#: The most characters of a search's words passed on to the panel.
MAX_WORDS = 120
#: The documentation server's tool that reads a doc. Every other tool searches.
_READS = "get_document"
#: The largest refusal read for its words, in bytes.
_MAX_REFUSAL_BYTES = 4096
#: The most characters of the documentation server's own words a log line quotes.
_QUOTED = 200
#: A ``Retry-After`` in seconds.
_SECONDS = re.compile(r"[0-9]{1,9}")


@dataclass(frozen=True, slots=True)
class Event:
    """One server-sent event: its name and its data, the data lines joined."""

    name: str
    data: str


class KeepAlive(Enum):
    """A comment line in the stream, which a server sends to keep the connection open."""

    KEEP_ALIVE = "keep-alive"


KEEP_ALIVE = KeepAlive.KEEP_ALIVE


class EventReader:
    """Reads server-sent events from a stream's bytes, however the bytes are split.

    Lines may end in CRLF, LF or CR. Raises :class:`NoAnswer` when a line or an event
    passes ``limit`` bytes.
    """

    def __init__(self, *, limit: int) -> None:
        self._limit = limit
        self._pending = b""
        self._name = ""
        self._data: list[str] = []
        self._size = 0

    def feed(self, chunk: bytes) -> list[Event | KeepAlive]:
        """The events and comments that ``chunk`` completes."""
        data = self._pending + chunk
        held = b""
        if data.endswith(b"\r"):  # it may be the first half of a CRLF
            data, held = data[:-1], b"\r"
        lines = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n").split(b"\n")
        self._pending = lines.pop() + held
        if len(self._pending) > self._limit:
            raise NoAnswer(f"it sent a line longer than {self._limit} bytes")
        read: list[Event | KeepAlive] = []
        for line in lines:
            item = self._line(line.decode("utf-8", errors="replace"))
            if item is not None:
                read.append(item)
        return read

    def _line(self, line: str) -> Event | KeepAlive | None:
        if not line:
            event = Event(self._name or "message", "\n".join(self._data)) if self._data else None
            self._name, self._data, self._size = "", [], 0
            return event
        if line.startswith(":"):
            return KEEP_ALIVE
        name, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if name == "event":
            self._name = value
        elif name == "data":
            self._size += len(value) + 1
            if self._size > self._limit:
                raise NoAnswer(f"it sent an event larger than {self._limit} bytes")
            self._data.append(value)
        return None


def frame(name: str, data: dict[str, Any]) -> str:
    """One server-sent event for the browser. ASCII-only JSON: the chat's text may hold a
    lone surrogate, which UTF-8 cannot encode, and the stream is encoded after the relay's
    own error handling, so an unencodable event would drop the connection with no event."""
    text = json.dumps(data, ensure_ascii=True, separators=(",", ":"))
    return f"event: {name}\ndata: {text}\n\n"


NO_ANSWER_FRAME = frame("error", {"state": "no_answer"})
KEEP_ALIVE_FRAME = ": keep-alive\n\n"


async def relay(server: DocsServer, question: str) -> AsyncGenerator[str]:
    """The browser's events for ``question``: progress, then the answer or one error."""
    timeout = httpx.Timeout(ASK_CONNECT_TIMEOUT, read=ASK_QUIET_TIMEOUT, pool=ASK_CONNECT_TIMEOUT)
    body = {"message": question, "page_context": {"source": SOURCE}}
    try:
        async with (
            # No token: the public scope, so the chat reads only public sources (ADR-0017).
            client(server, timeout, send_token=False) as http,
            http.stream(
                "POST", "/api/chat/stream", json=body, headers={"Accept": "text/event-stream"}
            ) as response,
        ):
            if response.status_code != 200:
                raise await _refusal(response)
            if not response.headers.get("content-type", "").startswith("text/event-stream"):
                raise NoAnswer("its reply was not a stream of events")
            async with aclosing(_relayed(response, server.link_base)) as relayed:
                async for out in relayed:
                    yield out
                    if out.startswith("event: answer"):
                        return
            raise NoAnswer("its stream ended without an answer")
    except NoAnswer as why:
        log_no_answer("a question", str(why))
    except (httpx.TimeoutException, TimeoutError):
        log_no_answer("a question", "it sent nothing in time")
    except REQUEST_FAILED as error:
        log_no_answer("a question", f"the request failed ({type(error).__name__})")
    except RecursionError:
        log_no_answer("a question", "an event in its stream was nested too deeply to read")
    except ValueError:
        log_no_answer("a question", "an event in its stream was not JSON")
    except Exception as error:
        # Once the stream has begun no error handler can answer: the relay ends it itself.
        # The type alone, as its message may quote the address.
        logger.error("The relay of a question failed unexpectedly (%s).", type(error).__name__)
    yield NO_ANSWER_FRAME


async def _refusal(response: httpx.Response) -> NoAnswer:
    """Why the chat refused the question, for the log. A 429 is the public chat's
    allowance, which every question from image-roll shares (docs/api.md §4.16 item 6)."""
    status = response.status_code
    if status == 429:
        wait = response.headers.get("retry-after", "")
        when = f"Retry-After {wait} seconds" if _SECONDS.fullmatch(wait) else "no Retry-After"
        return NoAnswer(f"it answered 429: its public chat allowance is used up ({when})")
    said = await _said(response)
    return NoAnswer(f"it answered {status}: {said!r}" if said else f"it answered {status}")


async def _said(response: httpx.Response) -> str:
    """The ``error`` of a refusal's JSON body, cut short, or ``""`` when there is none."""
    try:
        body = json.loads(await read_capped(response, _MAX_REFUSAL_BYTES))
    except (NoAnswer, ValueError, RecursionError, *REQUEST_FAILED):
        return ""
    said = body.get("error") if isinstance(body, dict) else None
    return said[:_QUOTED] if isinstance(said, str) else ""


async def _relayed(response: httpx.Response, link_base: str) -> AsyncGenerator[str]:
    """Each event the browser is sent, in order, up to and with the answer."""
    reader = EventReader(limit=MAX_EVENT_BYTES)
    sources: dict[str, dict[str, str]] = {}
    deadline = anyio.current_time() + ASK_TOTAL_TIMEOUT
    last = ""
    # The response's own close, when the relay leaves ``client.stream``, ends this iterator.
    chunks = response.aiter_bytes()
    while (chunk := await _next(chunks, deadline)) is not None:
        for item in reader.feed(chunk):
            if isinstance(item, KeepAlive):
                yield KEEP_ALIVE_FRAME
                continue
            out = _translate(item, sources, link_base)
            if out is not None and out != last:
                last = out
                yield out


async def _next(chunks: AsyncIterator[bytes], deadline: float) -> bytes | None:
    """The next chunk, or ``None`` at the end. Past ``deadline`` it raises TimeoutError."""
    remaining = deadline - anyio.current_time()
    if remaining <= 0:
        raise TimeoutError
    with anyio.fail_after(remaining):
        return await anext(chunks, None)


def _translate(event: Event, sources: dict[str, dict[str, str]], link_base: str) -> str | None:
    """The browser's event for one of the chat's, or ``None`` for one it is not sent."""
    if event.name == "status":
        return frame("status", {"step": "thinking"})
    if event.name == "tool_call":
        data = _object(event.data)
        tool, given = data.get("tool"), data.get("input")
        if tool != _READS:
            return frame("status", _searching(given))
        source = _source(given.get("doc_id") if isinstance(given, dict) else None, link_base)
        if source is None or source["source"] != SOURCE:
            return None  # the public chat may read any public source: only image-roll's show
        if len(sources) < MAX_SOURCES:
            sources.setdefault(source["link"], source)
        reading = {"step": "reading", "source": source["source"], "path": source["path"]}
        return frame("status", reading)
    if event.name == "reply":
        answer = _object(event.data).get("reply")
        # An empty reply is no answer: the public chat ends with one when it runs out of
        # tool rounds before it has written anything.
        if not isinstance(answer, str) or not answer.strip():
            raise NoAnswer("its reply held no text")
        return frame("answer", {"answer": answer, "sources": list(sources.values())})
    if event.name == "error":
        said = _object(event.data).get("error")
        raise NoAnswer(f"its chat sent an error: {str(said)[:_QUOTED]!r}")
    return None


def _searching(given: object) -> dict[str, str]:
    """A search's status, with the words the chat chose when they are text: stripped, cut
    to :data:`MAX_WORDS` and stripped again. The panel sets them as text (``docs/api.md``
    §4.16 item 3)."""
    query = given.get("query") if isinstance(given, dict) else None
    words = query.strip()[:MAX_WORDS].rstrip() if isinstance(query, str) else ""
    return {"step": "searching", "words": words} if words else {"step": "searching"}


def _object(data: str) -> dict[str, Any]:
    value = json.loads(data)
    if not isinstance(value, dict):
        raise NoAnswer("an event in its stream was not a JSON object")
    return value


def _source(doc_id: object, link_base: str) -> dict[str, str] | None:
    """A doc the chat read, from its id ``source:path``, or ``None`` for an id that is not one."""
    if not isinstance(doc_id, str) or len(doc_id) > _MAX_DOC_ID:
        return None
    source, _, path = doc_id.partition(":")
    if not source or not path:
        return None
    return {"source": source, "path": path, "link": doc_link(link_base, doc_id, None)}


class EventStream(StreamingResponse):
    """Server-sent events, for as long as the browser stays.

    Starlette's own stream notices a browser that has gone only on servers of ASGI spec
    2.3 and before, or once a write fails. This one listens for the disconnect on any
    server, stops at once, and closes the generator, so the relay closes the
    documentation server's stream instead of reading it to its end.
    """

    media_type = "text/event-stream"

    def __init__(self, frames: AsyncGenerator[str]) -> None:
        super().__init__(frames, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
        self._frames = frames

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async with anyio.create_task_group() as group:

            async def until_gone() -> None:
                while (await receive())["type"] != "http.disconnect":
                    pass
                group.cancel_scope.cancel()

            group.start_soon(until_gone)
            try:
                await self.stream_response(send)
            finally:
                # Shielded: the close must finish even when the browser's going cancelled us.
                with anyio.CancelScope(shield=True):
                    await self._frames.aclose()
            group.cancel_scope.cancel()
