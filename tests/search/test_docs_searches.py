"""One docs search at a time to the documentation server (``docs/api.md`` §4.15 item 7)."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import pytest

from image_roll.search.docs import (
    MAX_WAITING,
    DocsResult,
    DocsSearches,
    DocsServer,
    DocsState,
    search_passages,
    tab_of,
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


def test_a_search_past_the_cap_on_waiting_searches_is_never_sent_and_answers_no_answer(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """#54 C1: one client with many tab ids must not queue a waiter per id."""

    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        first = asyncio.create_task(gate.run(searches("first", hold=True), here, "t0"))
        await turn()
        waiting = [
            asyncio.create_task(gate.run(searches(f"w{n}"), here, f"t{n}"))
            for n in range(1, MAX_WAITING + 1)
        ]
        await turn()
        assert not any(task.done() for task in waiting)

        # One more from a new tab is refused at once and never sent.
        refused = await asyncio.wait_for(gate.run(searches("over"), here, "t-over"), timeout=1)
        assert refused == DocsResult(DocsState.NO_ANSWER)
        assert gate.tabs_tracked == MAX_WAITING  # the waiting tabs only: the refused one is gone

        # A newer search from a tab already waiting replaces its own: it is not refused.
        replaced = asyncio.create_task(gate.run(searches("w1-newer"), here, "t1"))
        assert await asyncio.wait_for(waiting[0], timeout=1) == SUPERSEDED

        searches.held["first"].set()
        assert await first == OK
        assert await asyncio.wait_for(replaced, timeout=1) == OK
        for task in waiting[1:]:
            assert await asyncio.wait_for(task, timeout=1) == OK
        assert "over" not in searches.sent
        assert searches.sent[:2] == ["first", "w2"]
        assert sorted(searches.sent) == sorted(
            ["first", "w1-newer", *(f"w{n}" for n in range(2, MAX_WAITING + 1))]
        )
        assert gate.tabs_tracked == 0

    with caplog.at_level(logging.WARNING, logger="image_roll.search"):
        asyncio.run(scenario())
    assert [record.getMessage() for record in caplog.records] == [
        f"A docs search was not sent: {MAX_WAITING} searches were already waiting for the "
        "documentation server."
    ]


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


def test_a_newer_search_from_another_tab_supersedes_nothing_and_each_tab_gets_its_answer() -> None:
    """Review M1: one number for the whole process let tab B's search supersede tab A's
    newest, which A then dropped, so A's Docs stayed empty for good."""

    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here, tab="tab-1"))
        await turn()
        b = asyncio.create_task(gate.run(searches("b"), here, tab="tab-1"))
        await turn()
        x = asyncio.create_task(gate.run(searches("x"), here, tab="tab-2"))
        await turn()
        assert not b.done()  # still waiting: tab-2 does not supersede it

        searches.held["a"].set()
        assert await asyncio.wait_for(a, timeout=1) == OK
        assert await asyncio.wait_for(b, timeout=1) == OK
        assert await asyncio.wait_for(x, timeout=1) == OK
        assert searches.sent == ["a", "b", "x"]  # in the order they arrived, one at a time
        assert gate.tabs_tracked == 0

    asyncio.run(scenario())


def test_the_same_tabs_newer_search_still_supersedes_its_waiting_one() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here, tab="tab-1"))
        await turn()
        x = asyncio.create_task(gate.run(searches("x"), here, tab="tab-2"))
        b = asyncio.create_task(gate.run(searches("b"), here, tab="tab-1"))
        await turn()
        c = asyncio.create_task(gate.run(searches("c"), here, tab="tab-1"))
        assert await asyncio.wait_for(b, timeout=1) == SUPERSEDED

        searches.held["a"].set()
        assert [await a, await x, await c] == [OK, OK, OK]
        assert searches.sent == ["a", "x", "c"]

    asyncio.run(scenario())


def test_a_waiter_woken_by_a_newer_search_never_takes_the_slot_before_it() -> None:
    """Review L2: A on its way, B waiting; C arrives and wakes B, and A finishes before B
    runs again. B must not be sent ahead of C."""

    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here))
        await turn()
        b = asyncio.create_task(gate.run(searches("b"), here))
        await turn()
        # In one step: C arrives, and A's search ends, before B can run again.
        c = asyncio.create_task(gate.run(searches("c"), here))
        searches.held["a"].set()
        assert await asyncio.wait_for(b, timeout=1) == SUPERSEDED
        assert [await a, await c] == [OK, OK]
        assert searches.sent == ["a", "c"]

    asyncio.run(scenario())


def test_a_waiter_handed_the_slot_after_a_newer_search_from_its_tab_passes_it_on() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here))
        await turn()
        b = asyncio.create_task(gate.run(searches("b"), here))
        await turn()
        # A ends and hands B the slot; C comes from B's tab before B runs again. C starts
        # eagerly, so it arrives in this step, ahead of B's wake-up.
        searches.held["a"].set()
        await asyncio.sleep(0)
        assert a.done()
        assert not b.done()
        asyncio.get_running_loop().set_task_factory(asyncio.eager_task_factory)
        c = asyncio.create_task(gate.run(searches("c"), here))
        asyncio.get_running_loop().set_task_factory(None)
        assert [await a, await b, await c] == [OK, SUPERSEDED, OK]
        assert searches.sent == ["a", "c"]
        assert gate.tabs_tracked == 0

    asyncio.run(scenario())


def test_a_waiting_search_that_is_cancelled_leaves_the_queue_and_the_slot_free() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here))
        await turn()
        b = asyncio.create_task(gate.run(searches("b"), here, tab="tab-2"))
        await turn()
        b.cancel()
        await turn()
        searches.held["a"].set()
        assert await a == OK
        assert await asyncio.wait_for(gate.run(searches("c"), here), timeout=1) == OK
        assert searches.sent == ["a", "c"]
        assert gate.tabs_tracked == 0

    asyncio.run(scenario())


def test_a_search_cancelled_once_handed_the_slot_passes_it_on() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here))
        await turn()
        b = asyncio.create_task(gate.run(searches("b"), here, tab="tab-2"))
        c = asyncio.create_task(gate.run(searches("c"), here, tab="tab-3"))
        await turn()
        searches.held["a"].set()
        await asyncio.sleep(0)
        assert a.done()  # and B is handed the slot, but has not run again yet
        b.cancel()
        assert await asyncio.wait_for(c, timeout=1) == OK
        assert b.cancelled()
        assert searches.sent == ["a", "c"]
        assert gate.tabs_tracked == 0

    asyncio.run(scenario())


def test_a_search_cancelled_once_superseded_leaves_nothing_behind() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        a = asyncio.create_task(gate.run(searches("a", hold=True), here))
        await turn()
        b = asyncio.create_task(gate.run(searches("b"), here))
        await turn()
        asyncio.get_running_loop().set_task_factory(asyncio.eager_task_factory)
        c = asyncio.create_task(gate.run(searches("c"), here))
        asyncio.get_running_loop().set_task_factory(None)
        b.cancel()  # superseded by C, and cancelled before it runs again
        searches.held["a"].set()
        assert [await a, await c] == [OK, OK]
        assert b.cancelled()
        assert searches.sent == ["a", "c"]
        assert gate.tabs_tracked == 0

    asyncio.run(scenario())


def test_the_tabs_tracked_are_only_those_with_a_search_waiting() -> None:
    async def scenario() -> None:
        searches, gate = Searches(), DocsSearches()
        for n in range(50):
            assert await gate.run(searches(f"s{n}"), here, tab=f"tab-{n}") == OK
        assert gate.tabs_tracked == 0

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("header", "tab"),
    [
        ("3f2a9c0e-77b1-4c5e-9a0d-1b2c3d4e5f60", "3f2a9c0e-77b1-4c5e-9a0d-1b2c3d4e5f60"),
        ("a" * 64, "a" * 64),
        ("a" * 65, ""),
        ("tab one", ""),
        ("tab/1", ""),
        ("tæb", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_a_tab_id_is_taken_only_when_it_is_short_letters_digits_and_hyphens(
    header: str | None, tab: str
) -> None:
    assert tab_of(header) == tab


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
