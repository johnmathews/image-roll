"""Promote beside other work on the same roll, on real threads.

A command-line promote and the review API are separate processes on the server.
Here each is a thread with its own ``Catalogue``, which is how they meet in the
database and on disk.
"""

from __future__ import annotations

import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from image_roll.catalogue.models import Decision, FileRecord, RollState
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote import promote as promote_module
from image_roll.promote.promote import (
    PromoteResult,
    PromoteRunningError,
    PromoteStatus,
    promote_roll,
)
from image_roll.web.app import create_app
from tests.promote.rolls import (
    LIVE_PHOTO,
    RAW_ONLY,
    RAW_RENDERED,
    ROLL,
    VIDEO,
    BuiltRoll,
    snapshot,
)
from tests.promote.test_promote import assert_outbox_matches_decisions, clear

WAIT = 30.0


def promote_on_a_thread(
    settings: Settings, outcome: dict[str, PromoteResult | BaseException], name: str
) -> threading.Thread:
    """Start a promote with a catalogue of its own, as a second process would have."""

    def run() -> None:
        try:
            with Catalogue.open(settings.catalogue_db) as own:
                outcome[name] = promote_roll(own, settings, ROLL)
        except BaseException as error:
            outcome[name] = error

    thread = threading.Thread(target=run, name=name)
    thread.start()
    return thread


def pause_the_copy(
    monkeypatch: pytest.MonkeyPatch, *, thread: str, after_files: int
) -> tuple[threading.Event, threading.Event]:
    """Stop the named thread's copy after some files, until the test lets it go on."""
    real = promote_module._copy_verified
    midway = threading.Event()
    go_on = threading.Event()
    copied: Counter[str] = Counter()

    def paced(source: Path, target: Path, record: FileRecord) -> None:
        who = threading.current_thread().name
        if who == thread and copied[who] == after_files:
            midway.set()
            assert go_on.wait(WAIT)
        copied[who] += 1
        real(source, target, record)

    monkeypatch.setattr(promote_module, "_copy_verified", paced)
    return midway, go_on


def test_a_decision_the_api_accepts_while_promote_copies_is_what_reaches_the_outbox(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, RAW_RENDERED)
    before = snapshot(settings.inbox)
    midway, go_on = pause_the_copy(monkeypatch, thread="promote", after_files=3)
    outcome: dict[str, PromoteResult | BaseException] = {}
    client = TestClient(create_app(settings, static_dir=None), base_url="http://127.0.0.1:8420")

    thread = promote_on_a_thread(settings, outcome, "promote")
    try:
        assert midway.wait(WAIT)
        # The copy is part-way and the roll is still under review: the API takes both.
        kept = client.put(
            f"/api/shots/{kept_roll.shots[RAW_RENDERED].id}/decision", json={"decision": "keep"}
        )
        cleared = client.put(
            f"/api/rolls/{ROLL}/decisions",
            json={"decision": "undecided", "shot_ids": [kept_roll.shots[LIVE_PHOTO].id]},
        )
    finally:
        go_on.set()
        thread.join(WAIT)

    assert (kept.status_code, cleared.status_code) == (200, 200)
    result = outcome["promote"]
    assert isinstance(result, PromoteResult), result
    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == (5, 1)
    assert catalogue.get_shot(kept_roll.shots[RAW_RENDERED].id).decision is Decision.KEEP
    assert catalogue.get_shot(kept_roll.shots[LIVE_PHOTO].id).decision is Decision.UNDECIDED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    # From the approval on the API refuses, so the outbox stays true.
    late = client.put(
        f"/api/shots/{kept_roll.shots[LIVE_PHOTO].id}/decision", json={"decision": "keep"}
    )
    assert late.status_code == 409
    assert late.json()["error"]["code"] == "roll_not_reviewable"
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    assert snapshot(settings.inbox) == before


def test_a_second_promote_started_while_the_first_copies_is_refused_and_the_first_finishes(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clear(catalogue, kept_roll, VIDEO)
    before = snapshot(settings.inbox)
    midway, go_on = pause_the_copy(monkeypatch, thread="first", after_files=4)
    outcome: dict[str, PromoteResult | BaseException] = {}

    first = promote_on_a_thread(settings, outcome, "first")
    try:
        assert midway.wait(WAIT)
        staged = snapshot(settings.staging / ROLL)
        second = promote_on_a_thread(settings, outcome, "second")
        second.join(WAIT)
        assert snapshot(settings.staging / ROLL) == staged  # the first run's copy is whole
    finally:
        go_on.set()
        first.join(WAIT)

    refused = outcome["second"]
    assert isinstance(refused, PromoteRunningError), refused
    assert "running" in refused.message
    result = outcome["first"]
    assert isinstance(result, PromoteResult), result
    assert result.status is PromoteStatus.PROMOTED
    assert (result.shots_promoted, result.shots_not_kept) == (5, 1)
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    assert snapshot(settings.inbox) == before


def test_the_review_api_answers_409_when_a_command_is_promoting_the_roll(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    midway, go_on = pause_the_copy(monkeypatch, thread="command", after_files=2)
    outcome: dict[str, PromoteResult | BaseException] = {}
    client = TestClient(create_app(settings, static_dir=None), base_url="http://127.0.0.1:8420")

    command = promote_on_a_thread(settings, outcome, "command")
    try:
        assert midway.wait(WAIT)
        response = client.post(f"/api/rolls/{ROLL}/approve", json={"keep_all": True})
    finally:
        go_on.set()
        command.join(WAIT)

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "promote_running"
    assert ROLL in error["message"]
    assert error["hint"]
    assert isinstance(outcome["command"], PromoteResult), outcome["command"]
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)


def test_many_promotes_at_once_promote_the_roll_exactly_once(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    """No pacing: eight threads race for the roll, as often as the scheduler allows."""
    clear(catalogue, kept_roll, RAW_ONLY)
    before = snapshot(settings.inbox)
    start = threading.Barrier(8)

    def run(_: int) -> PromoteStatus | type[BaseException]:
        start.wait(WAIT)
        try:
            with Catalogue.open(settings.catalogue_db, timeout=WAIT) as own:
                return promote_roll(own, settings, ROLL).status
        except PromoteRunningError:
            return PromoteRunningError

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = Counter(pool.map(run, range(8)))

    assert outcomes[PromoteStatus.PROMOTED] == 1
    assert set(outcomes) <= {
        PromoteStatus.PROMOTED,
        PromoteStatus.ALREADY_PROMOTED,
        PromoteRunningError,
    }
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    assert_outbox_matches_decisions(settings, catalogue, kept_roll)
    promoted = [event for event in catalogue.events() if event.action == "roll_promoted"]
    assert len(promoted) == 1
    assert snapshot(settings.inbox) == before
