"""The answer relayed from a fake documentation server's chat (``docs/api.md`` §4.14)."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

import httpx
import pytest

from image_roll.search import ask
from image_roll.search.ask import relay
from image_roll.search.docs import DocsServer, NoAnswer
from tests.ingest.support import closed_port_url
from tests.search.fake_docs import LINK_BASE, PING, RETRY_AFTER, TOKEN, FakeDocs, event

QUESTION = "how is sharpness computed"
ANSWER = "Sharpness is the variance of the Laplacian of the shot's preview."
ANALYSIS_LINK = f"{LINK_BASE}/doc/image-roll%3Adocs%2Fanalysis.md"

type Frame = tuple[str, Any]


def server_for(fake: FakeDocs) -> DocsServer:
    return DocsServer(address=fake.url, token=TOKEN, link_base=LINK_BASE)


def frames_of(text: str) -> list[Frame]:
    """The events of a stream, and its comments as ``(":", text)``."""
    found: list[Frame] = []
    for block in text.split("\n\n"):
        if not block:
            continue
        if block.startswith(":"):
            found.append((":", block[1:].strip()))
            continue
        fields = dict(line.split(": ", 1) for line in block.split("\n"))
        found.append((fields["event"], json.loads(fields["data"])))
    return found


async def _collect(server: DocsServer, question: str) -> str:
    return "".join([frame async for frame in relay(server, question)])


def asked(server: DocsServer, question: str = QUESTION) -> list[Frame]:
    text = asyncio.run(_collect(server, question))
    assert text.endswith("\n\n")
    return frames_of(text)


def events_only(frames: list[Frame]) -> list[Frame]:
    return [frame for frame in frames if frame[0] != ":"]


NO_ANSWER: Frame = ("error", {"state": "no_answer"})

#: What the documentation server's chat streams for a question it answers from one doc.
ANSWERED = [
    event("status", {"status": "thinking"}),
    event("tool_call", {"index": 0, "tool": "search_docs", "input": {"query": "sharpness"}}),
    event("tool_result", {"index": 0, "tool": "search_docs", "summary": "5 results"}),
    event(
        "tool_call",
        {"index": 1, "tool": "get_document", "input": {"doc_id": "image-roll:docs/analysis.md"}},
    ),
    event("tool_result", {"index": 1, "tool": "get_document", "summary": "6000 characters"}),
    event("status", {"status": "thinking", "iteration": 2}),
    event("reply", {"reply": ANSWER, "conversation_id": "c-1"}),
]


def assert_no_address(fake: FakeDocs, logs: str) -> None:
    """No log line holds the address, ``httpx``'s own included."""
    assert fake.url.split("//", 1)[1] not in logs


def test_the_question_goes_to_the_chat_without_a_token_on_the_public_scope(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    """John, 2026-12-14: Ask runs on the public scope, so the chat reads only public docs.
    Nothing that names a caller goes with it: no token, no proxy secret, no client address."""
    fake_docs.chat_events = ANSWERED
    caplog.set_level(logging.DEBUG)

    asked(server_for(fake_docs))

    (seen,) = fake_docs.requests("/api/chat/stream")
    assert seen.method == "POST"
    assert seen.scope == "public"
    assert {"authorization", "x-docs-proxy-secret", "x-docs-client-ip"}.isdisjoint(seen.headers)
    assert seen.headers["accept"] == "text/event-stream"
    assert json.loads(seen.body) == {"message": QUESTION, "page_context": {"source": "image-roll"}}
    assert TOKEN not in caplog.text
    assert_no_address(fake_docs, caplog.text)


def test_the_stream_relays_progress_then_the_answer_and_its_sources(fake_docs: FakeDocs) -> None:
    fake_docs.chat_events = ANSWERED

    frames = asked(server_for(fake_docs))

    assert frames == [
        ("status", {"step": "thinking"}),
        ("status", {"step": "searching", "words": "sharpness"}),
        ("status", {"step": "reading", "source": "image-roll", "path": "docs/analysis.md"}),
        ("status", {"step": "thinking"}),
        (
            "answer",
            {
                "answer": ANSWER,
                "sources": [
                    {"source": "image-roll", "path": "docs/analysis.md", "link": ANALYSIS_LINK}
                ],
            },
        ),
    ]


def searched(given: object) -> bytes:
    """A search tool call of the chat, with ``given`` as its input."""
    return event("tool_call", {"index": 0, "tool": "search_docs", "input": given})


def test_a_search_passes_on_the_words_the_chat_chose_stripped_and_cut_to_120(
    fake_docs: FakeDocs,
) -> None:
    long = "is the library backed up? " * 8
    fake_docs.chat_events = [
        searched({"query": "  backup files storage \n"}),
        searched({"query": long}),
        event("reply", {"reply": ANSWER, "conversation_id": None}),
    ]

    frames = asked(server_for(fake_docs))

    assert frames[:2] == [
        ("status", {"step": "searching", "words": "backup files storage"}),
        ("status", {"step": "searching", "words": long.strip()[:120]}),
    ]
    assert len(frames[1][1]["words"]) == ask.MAX_WORDS == 120


def test_words_cut_at_a_space_never_end_in_one(fake_docs: FakeDocs) -> None:
    fake_docs.chat_events = [
        searched({"query": "a" * 119 + " more words after the cut"}),
        event("reply", {"reply": ANSWER, "conversation_id": None}),
    ]

    assert asked(server_for(fake_docs))[0] == ("status", {"step": "searching", "words": "a" * 119})


def test_an_event_is_ascii_json_so_a_lone_surrogate_can_be_written() -> None:
    """Review L5: the chat's JSON may hold an escaped lone surrogate, which UTF-8 cannot
    encode. Escaped as ASCII it reaches the browser as the JSON it was."""
    text = ask.frame("status", {"step": "searching", "words": "caf\u00e9 \ud800"})

    assert text.encode("utf-8") == (
        b'event: status\ndata: {"step":"searching","words":"caf\\u00e9 \\ud800"}\n\n'
    )


@pytest.mark.parametrize(
    "given",
    [{"query": 42}, {"query": None}, {"query": ["a"]}, {"query": "   "}, {}, "backup", None],
)
def test_a_search_without_words_as_text_passes_on_no_words(
    fake_docs: FakeDocs, given: object
) -> None:
    fake_docs.chat_events = [
        searched(given),
        event("reply", {"reply": ANSWER, "conversation_id": None}),
    ]

    assert asked(server_for(fake_docs))[0] == ("status", {"step": "searching"})


def test_sources_come_once_each_in_the_order_read_and_other_sources_are_left_out(
    fake_docs: FakeDocs,
) -> None:
    def reads(index: int, doc_id: object) -> bytes:
        return event(
            "tool_call", {"index": index, "tool": "get_document", "input": {"doc_id": doc_id}}
        )

    fake_docs.chat_events = [
        reads(0, "image-roll:docs/shots.md"),
        reads(1, "image-roll:docs/analysis.md"),
        reads(2, "image-roll:docs/shots.md"),
        reads(3, 42),
        reads(4, "no-source-part"),
        reads(5, "other-project:docs/notes.md"),
        reads(6, "image-roll-fork:docs/notes.md"),
        event("reply", {"reply": ANSWER, "conversation_id": None}),
    ]

    (*_, (name, answer)) = asked(server_for(fake_docs))

    assert name == "answer"
    assert answer["sources"] == [
        {
            "source": "image-roll",
            "path": "docs/shots.md",
            "link": f"{LINK_BASE}/doc/image-roll%3Adocs%2Fshots.md",
        },
        {"source": "image-roll", "path": "docs/analysis.md", "link": ANALYSIS_LINK},
    ]


def test_a_doc_of_another_source_sends_no_reading_status(fake_docs: FakeDocs) -> None:
    """The public chat may read any public source. The panel shows image-roll's alone."""
    fake_docs.chat_events = [
        event("status", {"status": "thinking"}),
        event(
            "tool_call",
            {"index": 0, "tool": "get_document", "input": {"doc_id": "other-project:a.md"}},
        ),
        event("reply", {"reply": ANSWER, "conversation_id": None}),
    ]

    assert asked(server_for(fake_docs)) == [
        ("status", {"step": "thinking"}),
        ("answer", {"answer": ANSWER, "sources": []}),
    ]


def test_the_documentation_servers_pings_are_passed_on_as_comments(fake_docs: FakeDocs) -> None:
    fake_docs.chat_events = [PING, *ANSWERED]

    frames = asked(server_for(fake_docs))

    assert frames[0] == (":", "keep-alive")
    assert frames[-1][0] == "answer"


def test_an_error_from_the_chat_is_no_answer_and_its_text_goes_to_the_log(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    fake_docs.chat_events = [
        event("status", {"status": "thinking"}),
        event("error", {"error": "The model is overloaded"}),
    ]
    caplog.set_level(logging.DEBUG)

    frames = asked(server_for(fake_docs))

    assert frames == [("status", {"step": "thinking"}), NO_ANSWER]
    assert "The model is overloaded" in caplog.text
    assert TOKEN not in caplog.text


def test_a_stream_that_ends_without_an_answer_is_no_answer(fake_docs: FakeDocs) -> None:
    fake_docs.chat_events = [event("status", {"status": "thinking"})]

    assert asked(server_for(fake_docs)) == [("status", {"step": "thinking"}), NO_ANSWER]


@pytest.mark.parametrize("status", [302, 403, 503])
def test_any_status_but_200_is_no_answer_and_leaks_nothing(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    fake_docs.chat_status = status
    caplog.set_level(logging.DEBUG)

    frames = asked(server_for(fake_docs))

    assert frames == [NO_ANSWER]
    assert len(fake_docs.seen) == 1  # a redirect is not followed
    assert str(status) in caplog.text
    assert TOKEN not in caplog.text
    assert_no_address(fake_docs, caplog.text)


def test_a_used_up_public_allowance_is_no_answer_and_the_log_says_so(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    """Every question from image-roll comes from one address: one visitor's allowance."""
    fake_docs.chat_per_hour = 1
    fake_docs.chat_events = ANSWERED
    caplog.set_level(logging.DEBUG)

    first = asked(server_for(fake_docs))
    second = asked(server_for(fake_docs))

    assert first[-1][0] == "answer"
    assert second == [NO_ANSWER]
    assert "allowance is used up" in caplog.text
    assert f"Retry-After {RETRY_AFTER} seconds" in caplog.text


@pytest.mark.parametrize(
    ("status", "said"),
    [
        (503, b'{"error": "Chat is misconfigured: invalid model"}'),
        (400, b'{"error": "Missing \'message\'"}'),
    ],
)
def test_a_refusal_is_no_answer_and_the_log_gives_its_words(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, status: int, said: bytes
) -> None:
    fake_docs.chat_status = status
    fake_docs.chat_body = said
    caplog.set_level(logging.DEBUG)

    assert asked(server_for(fake_docs)) == [NO_ANSWER]
    assert json.loads(said)["error"] in caplog.text


def test_a_message_too_long_for_the_public_chat_is_no_answer(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    """The app takes 1,000 characters at most; the public chat refuses over 2,000 with 400."""
    caplog.set_level(logging.DEBUG)

    assert asked(server_for(fake_docs), "x" * 2001) == [NO_ANSWER]
    assert "400" in caplog.text
    assert "too long" in caplog.text


def test_a_refused_connection_is_no_answer_and_leaks_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    address = closed_port_url().rsplit("/", 1)[0]
    caplog.set_level(logging.DEBUG)

    frames = asked(DocsServer(address=address, token=TOKEN, link_base=LINK_BASE))

    assert frames == [NO_ANSWER]
    assert TOKEN not in caplog.text
    assert address.split("//", 1)[1] not in caplog.text


def test_a_chat_that_goes_quiet_is_no_answer(
    fake_docs: FakeDocs, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(ask, "ASK_QUIET_TIMEOUT", 0.2)
    fake_docs.chat_events = [event("status", {"status": "thinking"}), *ANSWERED]
    fake_docs.chat_gap = 1.0
    caplog.set_level(logging.DEBUG)

    frames = asked(server_for(fake_docs))

    assert frames == [("status", {"step": "thinking"}), NO_ANSWER]
    assert TOKEN not in caplog.text


@pytest.mark.parametrize("reply", ["", "   \n\t "])
def test_an_empty_reply_is_no_answer(fake_docs: FakeDocs, reply: str) -> None:
    """The public chat ends with an empty reply when it runs out of tool rounds mid-search.

    Seen on the documentation server 2026-12-11 and 2026-12-14 (``reply_len=0``): the panel
    must say the answer didn't come rather than draw an empty one above its sources.
    """
    fake_docs.chat_events = [
        event("status", {"status": "thinking"}),
        event("reply", {"reply": reply, "conversation_id": None}),
    ]

    assert events_only(asked(server_for(fake_docs))) == [
        ("status", {"step": "thinking"}),
        NO_ANSWER,
    ]


def test_a_chat_that_never_answers_is_cut_off_at_the_total_limit(
    fake_docs: FakeDocs, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pings keep the connection alive, but they do not keep the question open forever."""
    monkeypatch.setattr(ask, "ASK_TOTAL_TIMEOUT", 0.5)
    fake_docs.chat_events = [event("status", {"status": "thinking"})]
    fake_docs.chat_hold = True
    started = time.monotonic()

    frames = events_only(asked(server_for(fake_docs)))

    assert frames == [("status", {"step": "thinking"}), NO_ANSWER]
    assert time.monotonic() - started < 5


def test_an_event_nested_too_deeply_to_read_is_no_answer(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture
) -> None:
    """``json.loads`` raises RecursionError, which is no ValueError: the stream still ends
    with the error event."""
    deep = b"[" * 100_000 + b"]" * 100_000
    fake_docs.chat_events = [
        event("status", {"status": "thinking"}),
        b"event: reply\r\ndata: " + deep + b"\r\n\r\n",
    ]
    caplog.set_level(logging.DEBUG)

    assert asked(server_for(fake_docs)) == [("status", {"step": "thinking"}), NO_ANSWER]
    assert "nested too deeply" in caplog.text


def test_an_address_httpx_cannot_use_is_no_answer_and_leaks_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    frames = asked(DocsServer(address="http://[::1", token=TOKEN, link_base=LINK_BASE))

    assert frames == [NO_ANSWER]
    assert "InvalidURL" in caplog.text
    assert "::1" not in caplog.text


def test_a_stream_error_ends_the_stream_with_the_error_event(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def closed(chunks: object, deadline: float) -> bytes:
        raise httpx.StreamClosed()

    monkeypatch.setattr(ask, "_next", closed)
    fake_docs.chat_events = ANSWERED
    caplog.set_level(logging.DEBUG)

    assert asked(server_for(fake_docs)) == [NO_ANSWER]
    assert "StreamClosed" in caplog.text


def test_any_other_failure_ends_the_stream_with_the_error_event_and_logs_its_kind(
    fake_docs: FakeDocs, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Once the stream has begun no error handler can answer, so the relay itself must end
    it. The log names the kind of error, not its message, which may quote the address."""

    def broken(event: object, sources: object, link_base: str) -> str:
        raise KeyError(fake_docs.url)

    monkeypatch.setattr(ask, "_translate", broken)
    fake_docs.chat_events = ANSWERED
    caplog.set_level(logging.DEBUG)

    assert asked(server_for(fake_docs)) == [NO_ANSWER]
    assert "KeyError" in caplog.text
    assert_no_address(fake_docs, caplog.text)


def test_an_event_over_the_cap_is_no_answer(
    fake_docs: FakeDocs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ask, "MAX_EVENT_BYTES", 200)
    fake_docs.chat_events = [event("reply", {"reply": "x" * 500, "conversation_id": "c-1"})]

    assert asked(server_for(fake_docs)) == [NO_ANSWER]


def test_a_reply_that_is_not_text_is_no_answer(fake_docs: FakeDocs) -> None:
    fake_docs.chat_events = [event("reply", {"reply": None, "conversation_id": "c-1"})]

    assert asked(server_for(fake_docs)) == [NO_ANSWER]


def test_events_split_across_reads_and_with_bare_newlines_are_read_whole() -> None:
    reader = ask.EventReader(limit=10_000)
    chunks = [
        b"event: sta",
        b"tus\r",
        b'\ndata: {"status": ',
        b'"thinking"}\r\n\r',
        b"\n: ping\n\n",
    ]
    chunks += [b'event: reply\ndata: {"reply":\ndata:  "two lines"}\n\n']

    read = [item for chunk in chunks for item in reader.feed(chunk)]

    assert read == [
        ask.Event("status", '{"status": "thinking"}'),
        ask.KEEP_ALIVE,
        ask.Event("reply", '{"reply":\n "two lines"}'),
    ]


def test_a_reply_that_is_not_a_stream_of_events_is_no_answer(fake_docs: FakeDocs) -> None:
    """A page in front of the documentation server, for example, that answers 200. Even
    a body that reads as events is not taken without the type."""
    fake_docs.chat_content_type = "text/html"
    fake_docs.chat_events = ANSWERED

    assert asked(server_for(fake_docs)) == [NO_ANSWER]


@pytest.mark.parametrize("data", [b"not json", b'["a", "list"]'])
def test_an_event_that_is_not_a_json_object_is_no_answer(fake_docs: FakeDocs, data: bytes) -> None:
    fake_docs.chat_events = [b"event: reply\r\ndata: " + data + b"\r\n\r\n"]

    assert asked(server_for(fake_docs)) == [NO_ANSWER]


def test_a_line_longer_than_the_cap_is_no_answer_before_it_ends() -> None:
    reader = ask.EventReader(limit=100)

    with pytest.raises(NoAnswer):
        reader.feed(b"data: " + b"x" * 200)
