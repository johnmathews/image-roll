"""The reviewer's preferences in the catalogue (ADR-0030, ``docs/catalogue.md`` §14).

``Catalogue.preferences`` reads every known preference with its default filled in, and
``set_preferences`` sets one or more, all or none, logging each real change in the same
transaction. The names, values and defaults live in ``image_roll.catalogue.preferences``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from image_roll.catalogue import preferences
from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.preferences import (
    DEPTH_COLOURS,
    PREFERENCES,
    InvalidPreferenceError,
    Preference,
    checked,
    filled,
)
from image_roll.catalogue.store import PREFERENCE_CHANGED, STATE_CHANGE_ACTIONS, Catalogue
from image_roll.config import Settings


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def catalogue(db_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


def stored(db_path: Path) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        return connection.execute("SELECT name, value, changed_by FROM preferences").fetchall()


# --- the names, values and defaults -----------------------------------------------------------


def test_depth_colours_is_hues_or_ramp_and_hues_until_set() -> None:
    assert DEPTH_COLOURS.values == ("hues", "ramp")
    assert DEPTH_COLOURS.default == "hues"
    assert list(PREFERENCES) == ["depth_colours"]
    assert DEPTH_COLOURS.allowed() == "'hues' or 'ramp'"


def test_a_preference_whose_default_is_not_one_of_its_values_is_a_fault() -> None:
    with pytest.raises(ValueError, match="default"):
        Preference("grid", ("thirds", "golden"), "none")


def test_a_preference_of_one_or_three_values_reads_in_words() -> None:
    assert Preference("one", ("a",), "a").allowed() == "'a'"
    assert Preference("three", ("a", "b", "c"), "a").allowed() == "'a', 'b' or 'c'"


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({}, "none was given"),
        ({"depth_colour": "ramp"}, "'depth_colour' is not a preference"),
        ({"depth_colours": "rainbow"}, "depth_colours takes 'hues' or 'ramp'"),
        ({"depth_colours": 1}, "was given 1"),
        ({"depth_colours": None}, "was given None"),
        ({"depth_colours": "x" * 500}, "…"),
    ],
)
def test_a_change_the_catalogue_does_not_take_says_which_and_what_it_takes(
    changes: dict[str, object], words: str
) -> None:
    with pytest.raises(InvalidPreferenceError) as refused:
        checked(changes)

    assert words in refused.value.message
    assert "depth_colours" in refused.value.message
    assert "'hues' or 'ramp'" in refused.value.message
    assert refused.value.hint is not None
    assert '{"depth_colours": "ramp"}' in refused.value.hint
    assert len(refused.value.message) < 400


def test_a_stored_value_no_longer_known_reads_as_the_default() -> None:
    assert filled({}) == {"depth_colours": "hues"}
    assert filled({"depth_colours": "ramp"}) == {"depth_colours": "ramp"}
    assert filled({"depth_colours": "retired"}) == {"depth_colours": "hues"}
    assert filled({"a_retired_preference": "x"}) == {"depth_colours": "hues"}


# --- reading and setting ----------------------------------------------------------------------


def test_a_new_catalogue_has_every_default_and_no_row(catalogue: Catalogue, db_path: Path) -> None:
    assert catalogue.preferences() == {"depth_colours": "hues"}
    assert stored(db_path) == []


def test_setting_one_writes_its_row_and_one_event_and_answers_them_all(
    catalogue: Catalogue, db_path: Path
) -> None:
    before = datetime.now(UTC)

    answer = catalogue.set_preferences({"depth_colours": "ramp"}, actor="web")

    assert answer == {"depth_colours": "ramp"}
    assert catalogue.preferences() == answer
    assert stored(db_path) == [("depth_colours", "ramp", "web")]
    (event,) = catalogue.events()
    assert event.action == PREFERENCE_CHANGED
    assert event.actor == "web"
    assert (event.old, event.new) == ("hues", "ramp")
    assert event.detail == {"name": "depth_colours"}
    assert event.roll_id is None
    assert before <= event.at <= datetime.now(UTC)


def test_setting_it_back_replaces_the_row_and_logs_again(
    catalogue: Catalogue, db_path: Path
) -> None:
    catalogue.set_preferences({"depth_colours": "ramp"}, actor="web")

    catalogue.set_preferences({"depth_colours": "hues"}, actor="web")

    assert catalogue.preferences() == {"depth_colours": "hues"}
    assert stored(db_path) == [("depth_colours", "hues", "web")]
    assert [(event.old, event.new) for event in catalogue.events()] == [
        ("hues", "ramp"),
        ("ramp", "hues"),
    ]


def test_a_value_it_has_already_is_no_change(catalogue: Catalogue, db_path: Path) -> None:
    # The default, before anything was set: nothing written, nothing logged.
    assert catalogue.set_preferences({"depth_colours": "hues"}, actor="web") == {
        "depth_colours": "hues"
    }
    assert stored(db_path) == []
    catalogue.set_preferences({"depth_colours": "ramp"}, actor="web")
    catalogue.set_preferences({"depth_colours": "ramp"}, actor="web")
    assert len(catalogue.events()) == 1


@pytest.mark.parametrize(
    "changes", [{}, {"depth_colour": "ramp"}, {"depth_colours": "RAMP"}, {"depth_colours": 2}]
)
def test_a_refused_change_writes_nothing(
    catalogue: Catalogue, db_path: Path, changes: dict[str, object]
) -> None:
    catalogue.set_preferences({"depth_colours": "ramp"}, actor="web")

    with pytest.raises(InvalidPreferenceError):
        catalogue.set_preferences(changes, actor="web")

    assert catalogue.preferences() == {"depth_colours": "ramp"}
    assert len(catalogue.events()) == 1


def test_all_or_none_one_bad_name_beside_a_good_one_changes_neither(
    catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    grid = Preference("grid", ("thirds", "golden"), "thirds")
    monkeypatch.setattr(preferences, "PREFERENCES", {**PREFERENCES, grid.name: grid})

    with pytest.raises(InvalidPreferenceError):
        catalogue.set_preferences({"depth_colours": "ramp", "grid": "spiral"}, actor="web")
    assert catalogue.preferences() == {"depth_colours": "hues", "grid": "thirds"}

    answer = catalogue.set_preferences({"depth_colours": "ramp", "grid": "golden"}, actor="web")
    assert answer == {"depth_colours": "ramp", "grid": "golden"}
    assert sorted(event.detail["name"] for event in catalogue.events()) == ["depth_colours", "grid"]


def test_a_failure_part_way_rolls_back_every_row_and_event(
    catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    grid = Preference("grid", ("thirds", "golden"), "thirds")
    monkeypatch.setattr(preferences, "PREFERENCES", {**PREFERENCES, grid.name: grid})
    logged: list[str] = []
    real_log = Catalogue._log

    def failing_log(self: Catalogue, action: str, actor: str, **kwargs: object) -> None:
        logged.append(action)
        if len(logged) == 2:
            raise sqlite3.OperationalError("disk I/O error")
        real_log(self, action, actor, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(Catalogue, "_log", failing_log)
    with pytest.raises(sqlite3.OperationalError):
        catalogue.set_preferences({"depth_colours": "ramp", "grid": "golden"}, actor="web")
    monkeypatch.undo()

    assert catalogue.preferences() == {"depth_colours": "hues"}
    assert catalogue.events() == []


def test_a_row_for_a_preference_a_later_release_dropped_is_ignored(
    catalogue: Catalogue, db_path: Path
) -> None:
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        connection.execute(
            "INSERT INTO preferences VALUES ('a_retired_preference', 'x', ?, 'web')",
            (datetime.now(UTC).isoformat(),),
        )

    assert catalogue.preferences() == {"depth_colours": "hues"}


def test_setting_the_default_over_a_value_a_later_release_wrote_rewrites_its_row(
    catalogue: Catalogue, db_path: Path
) -> None:
    """A later release added ``mono`` and the reviewer chose it, then the install went back.

    ``mono`` reads as ``hues`` here, but choosing ``hues`` on purpose must replace the row,
    or the next upgrade would bring ``mono`` back.
    """
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        connection.execute(
            "INSERT INTO preferences VALUES ('depth_colours', 'mono', ?, 'web')",
            (datetime.now(UTC).isoformat(),),
        )
    assert catalogue.preferences() == {"depth_colours": "hues"}

    answer = catalogue.set_preferences({"depth_colours": "hues"}, actor="web")

    assert answer == {"depth_colours": "hues"}
    assert stored(db_path) == [("depth_colours", "hues", "web")]
    (event,) = catalogue.events()
    assert (event.action, event.old, event.new) == (PREFERENCE_CHANGED, "mono", "hues")
    # Set again, it is no change: the row holds it now.
    catalogue.set_preferences({"depth_colours": "hues"}, actor="web")
    assert len(catalogue.events()) == 1


def test_an_empty_actor_is_a_fault_in_the_caller(catalogue: Catalogue) -> None:
    with pytest.raises(ValueError, match="actor"):
        catalogue.set_preferences({"depth_colours": "ramp"}, actor=" ")


def test_only_the_store_writes_the_event(catalogue: Catalogue) -> None:
    assert PREFERENCE_CHANGED in STATE_CHANGE_ACTIONS
    with pytest.raises(ValueError):
        catalogue.record_event(PREFERENCE_CHANGED, actor="web")


def test_a_busy_catalogue_is_reported_as_busy(db_path: Path, catalogue: Catalogue) -> None:
    with (
        Catalogue.open(db_path, timeout=0.05) as waiting,
        closing(sqlite3.connect(db_path, autocommit=True)) as holder,
    ):
        holder.execute("BEGIN EXCLUSIVE")
        with pytest.raises(CatalogueBusyError):
            waiting.set_preferences({"depth_colours": "ramp"}, actor="web")
        with pytest.raises(CatalogueBusyError):
            waiting.preferences()
        holder.execute("ROLLBACK")
    assert catalogue.preferences() == {"depth_colours": "hues"}
