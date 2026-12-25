"""The sliders of a preset in the catalogue (ADR-0039, ``docs/catalogue.md`` §15)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.sliders import NO_SLIDERS, InvalidSlidersError, Sliders, checked
from image_roll.catalogue.store import PRESET_SLIDERS_CHANGED, STATE_CHANGE_ACTIONS, Catalogue
from image_roll.config import Settings

LOOK = Sliders(shadows=20, midtone_contrast=35, highlights=-25)


@pytest.fixture
def db_path(settings: Settings) -> Path:
    return settings.catalogue_db


@pytest.fixture
def catalogue(db_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(db_path) as opened:
        yield opened


def stored(db_path: Path) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        return connection.execute(
            "SELECT preset, shadows, midtone_contrast, highlights, changed_by "
            "FROM preset_sliders ORDER BY preset"
        ).fetchall()


# --- what a request holds ---------------------------------------------------------------------


def test_three_whole_numbers_are_sliders() -> None:
    body = {"shadows": 20, "midtone_contrast": 35, "highlights": -25}
    assert checked(body) == LOOK
    ends = {"shadows": -100, "midtone_contrast": 0, "highlights": 100}
    assert checked(ends) == Sliders(-100, 0, 100)


GOOD = {"shadows": 20, "midtone_contrast": 35, "highlights": -25}


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ({}, "shadows is missing"),
        ({"shadows": 1, "highlights": 2}, "midtone_contrast is missing"),
        ({**GOOD, "blacks": 3}, "'blacks' is no slider"),
        ({**GOOD, "shadows": 101}, "shadows was given 101"),
        ({**GOOD, "highlights": -101}, "highlights was given -101"),
        ({**GOOD, "shadows": 2.5}, "shadows was given 2.5"),
        ({**GOOD, "shadows": 20.0}, "shadows was given 20.0"),
        ({**GOOD, "shadows": "20"}, "shadows was given '20'"),
        ({**GOOD, "shadows": True}, "shadows was given True"),
        ({**GOOD, "shadows": None}, "shadows was given None"),
        ({**GOOD, "shadows": "x" * 500}, "…"),
        ({**GOOD, "x" * 500: 1}, "…"),
    ],
)
def test_anything_else_says_which_slider_and_what_it_takes(
    body: dict[str, object], words: str
) -> None:
    with pytest.raises(InvalidSlidersError) as refused:
        checked(body)

    assert words in refused.value.message
    assert "from -100 to 100" in refused.value.message
    assert "Nothing was changed." in refused.value.message
    assert refused.value.hint is not None
    assert '"midtone_contrast": ' in refused.value.hint
    assert len(refused.value.message) < 400


def test_sliders_out_of_range_cannot_be_made() -> None:
    with pytest.raises(ValueError, match="highlights"):
        Sliders(highlights=200)


# --- reading and setting ----------------------------------------------------------------------


def test_a_new_catalogue_has_no_adjusted_preset(catalogue: Catalogue) -> None:
    assert catalogue.preset_sliders() == {}


def test_setting_them_writes_one_row_and_one_event(catalogue: Catalogue, db_path: Path) -> None:
    assert catalogue.set_preset_sliders("Warm evening", LOOK, actor="web") == LOOK

    assert catalogue.preset_sliders() == {"Warm evening": LOOK}
    assert stored(db_path) == [("Warm evening", 20, 35, -25, "web")]
    (event,) = catalogue.events()
    assert (event.action, event.actor) == (PRESET_SLIDERS_CHANGED, "web")
    assert event.old == "shadows 0, midtone_contrast 0, highlights 0"
    assert event.new == "shadows 20, midtone_contrast 35, highlights -25"
    assert event.detail == {"preset": "Warm evening"}
    assert event.roll_id is None


def test_each_preset_has_its_own(catalogue: Catalogue) -> None:
    catalogue.set_preset_sliders("Warm evening", LOOK, actor="web")
    catalogue.set_preset_sliders("Soft mono", Sliders(shadows=15), actor="web")
    catalogue.set_preset_sliders("Warm evening", Sliders(highlights=5), actor="web")

    assert catalogue.preset_sliders() == {
        "Warm evening": Sliders(highlights=5),
        "Soft mono": Sliders(shadows=15),
    }
    assert catalogue.events()[-1].old == "shadows 20, midtone_contrast 35, highlights -25"


def test_all_three_at_0_takes_the_row_away_and_is_logged(
    catalogue: Catalogue, db_path: Path
) -> None:
    catalogue.set_preset_sliders("Warm evening", LOOK, actor="web")

    assert catalogue.set_preset_sliders("Warm evening", NO_SLIDERS, actor="web") == NO_SLIDERS

    assert catalogue.preset_sliders() == {}
    assert stored(db_path) == []
    assert len(catalogue.events()) == 2


def test_values_it_has_already_are_no_change(catalogue: Catalogue) -> None:
    catalogue.set_preset_sliders("Warm evening", NO_SLIDERS, actor="web")
    assert catalogue.events() == []
    catalogue.set_preset_sliders("Warm evening", LOOK, actor="web")
    catalogue.set_preset_sliders("Warm evening", LOOK, actor="web")
    assert len(catalogue.events()) == 1


def test_a_failure_part_way_changes_nothing(
    catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing(self: Catalogue, *args: object, **kwargs: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(Catalogue, "_log", failing)
    with pytest.raises(sqlite3.OperationalError):
        catalogue.set_preset_sliders("Warm evening", LOOK, actor="web")
    monkeypatch.undo()

    assert catalogue.preset_sliders() == {}


@pytest.mark.parametrize(("preset", "actor"), [(" ", "web"), ("Warm evening", " ")])
def test_an_empty_name_or_actor_is_a_fault_in_the_caller(
    catalogue: Catalogue, preset: str, actor: str
) -> None:
    with pytest.raises(ValueError):
        catalogue.set_preset_sliders(preset, LOOK, actor=actor)


def test_only_the_store_writes_the_event(catalogue: Catalogue) -> None:
    assert PRESET_SLIDERS_CHANGED in STATE_CHANGE_ACTIONS
    with pytest.raises(ValueError):
        catalogue.record_event(PRESET_SLIDERS_CHANGED, actor="web")


def test_a_busy_catalogue_is_reported_as_busy(db_path: Path, catalogue: Catalogue) -> None:
    with (
        Catalogue.open(db_path, timeout=0.05) as waiting,
        closing(sqlite3.connect(db_path, autocommit=True)) as holder,
    ):
        holder.execute("BEGIN EXCLUSIVE")
        with pytest.raises(CatalogueBusyError):
            waiting.set_preset_sliders("Warm evening", LOOK, actor="web")
        with pytest.raises(CatalogueBusyError):
            waiting.preset_sliders()
        holder.execute("ROLLBACK")
