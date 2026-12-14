"""One docs search at a time to the documentation server (``docs/api.md`` §4.15 item 7)."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import pytest

from image_roll.search.docs import (
    DocsResult,
    DocsSearches,
    DocsServer,
    DocsState,
    search_passages,
)
from tests.search.fake_docs import LINK_BASE, TOKEN, FakeDocs, row

OK = DocsResult(DocsState.OK, ())
SUPERSEDED = DocsResult(DocsState.SUPERSEDED, ())


async def here() -> bool:
    """A browser that is still there."""
    return False


async def gone() -> bool:
    """A browser that has closed the connection."""
    return True


class Searches:
    """Stand-in searches: each records that it was sent, and one may wait to be released."""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.held: dict[str, asyncio.Event] = {}

    def __call__(self, name: str, *, hold: bool = False) -> Callable[[], Awaitable[DocsResult]]:
        if hold:
            self.held[name] = asyncio.Event()

        async def search() -> DocsResult:
            self.sent.append(name)
            if name in self.held:
                await self.held[name].wait()
            return OK

        return search


async def turn() -> None:
    """Lets every task that can run, run."""
    for _ in range(5):
        await asyncio.sleep(0)


def test_a_search_with_none_ahead_is_sent_at_once() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        assert await gate.run(searches("a"), here) == OK
        assert searches.sent == ["a"]

    asyncio.run(scenario())


def test_a_waiting_search_is_superseded_by_a_newer_one_and_never_sent() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here))
        await turn()
        b = asyncio.create_task(gate.run(searches("b"), here))
        await turn()
        c = asyncio.create_task(gate.run(searches("c"), here))

        # b answers at once, while a is still on its way: nobody waits on a superseded search.
        assert await asyncio.wait_for(b, timeout=1) == SUPERSEDED
        assert not a.done()
        assert searches.sent == ["a"]

        searches.held["a"].set()
        assert await a == OK
        assert await asyncio.wait_for(c, timeout=1) == OK
        assert searches.sent == ["a", "c"]

    asyncio.run(scenario())


def test_a_search_whose_browser_has_gone_by_its_turn_is_never_sent() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here))
        await turn()
        b = asyncio.create_task(gate.run(searches("b"), gone))
        await turn()
        assert not b.done()  # it waits for its turn, and is asked then

        searches.held["a"].set()
        assert await asyncio.wait_for(b, timeout=1) == SUPERSEDED
        assert await a == OK
        assert searches.sent == ["a"]
        # The slot is free again.
        assert await gate.run(searches("c"), here) == OK
        assert searches.sent == ["a", "c"]

    asyncio.run(scenario())


def test_a_search_that_fails_frees_the_slot_for_the_next() -> None:
    async def scenario() -> None:
        gate = DocsSearches()

        async def fails() -> DocsResult:
            raise RuntimeError("no")

        with pytest.raises(RuntimeError):
            await gate.run(fails, here)
        searches = Searches()
        assert await asyncio.wait_for(gate.run(searches("b"), here), timeout=1) == OK

    asyncio.run(scenario())


def test_the_documentation_server_has_one_search_from_image_roll_at_a_time(
    fake_docs: FakeDocs,
) -> None:
    fake_docs.search_delay = 0.3
    fake_docs.search_rows = [row("docs/analysis.md", 1.0, "[Analysis]\n\nSharpness.")]
    server = DocsServer(address=fake_docs.url, token=TOKEN, link_base=LINK_BASE)

    async def scenario() -> list[DocsResult]:
        gate = DocsSearches()
        first = asyncio.create_task(gate.run(lambda: search_passages(server, "sharp"), here))
        await asyncio.sleep(0.1)  # the first is on its way
        second = asyncio.create_task(gate.run(lambda: search_passages(server, "sharpness"), here))
        return [await first, await second]

    results = asyncio.run(scenario())

    assert [result.state for result in results] == [DocsState.OK, DocsState.OK]
    assert fake_docs.search_most == 1
    assert len(fake_docs.requests("/api/search")) == 2
