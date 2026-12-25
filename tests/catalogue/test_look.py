"""How a preset looks, in the catalogue: its sliders, its curve and its black and white points
(ADR-0039, ADR-0041, ADR-0042, ``docs/catalogue.md`` §15)."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from image_roll.catalogue.db import CatalogueBusyError
from image_roll.catalogue.look import NO_LOOK, InvalidLookError, Look, checked
from image_roll.catalogue.store import PRESET_LOOK_CHANGED, STATE_CHANGE_ACTIONS, Catalogue
from image_roll.config import Settings

#: The sliders alone, as they were saved before there was a curve.
SLIDERS = Look(shadows=20, midtone_contrast=35, highlights=-25)
CURVE = Look(darkest=10, points=((72, 74), (180, 190)))
ENDS = Look(black_point=40, white_point=5)
LOOK = Look(20, 35, -25, 10, 240, ((72, 74), (180, 190)), black_point=40, white_point=5)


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


def stored_curves(db_path: Path) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        return connection.execute(
            "SELECT preset, darkest, lightest, points, changed_by "
            "FROM preset_curves ORDER BY preset"
        ).fetchall()


def stored_points(db_path: Path) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        return connection.execute(
            "SELECT preset, black_point, white_point, changed_by FROM preset_points ORDER BY preset"
        ).fetchall()


# --- what a request holds ---------------------------------------------------------------------

OFF: dict[str, object] = {"black_point": 0, "white_point": 0}
STRAIGHT: dict[str, object] = {"darkest": None, "lightest": None, "points": [], **OFF}
GOOD: dict[str, object] = {
    "shadows": 20,
    "midtone_contrast": 35,
    "highlights": -25,
    "darkest": 10,
    "lightest": 240,
    "points": [[72, 74], [180, 190]],
    "black_point": 40,
    "white_point": 5,
}


def test_eight_parts_are_a_look() -> None:
    assert checked(GOOD) == LOOK
    assert checked({**GOOD, **STRAIGHT}) == SLIDERS
    ends = {"shadows": -100, "midtone_contrast": 0, "highlights": 100}
    assert checked({**ends, **STRAIGHT}) == Look(-100, 0, 100)
    whole = {"black_point": 100, "white_point": 100}
    assert checked({**GOOD, **whole}).end_points == (100, 100)


@pytest.mark.parametrize(
    ("curve", "look"),
    [
        ({"darkest": 0, "lightest": 255}, Look(darkest=0, lightest=255)),
        ({"darkest": 255, "lightest": 255}, Look(darkest=255, lightest=255)),
        # A flat part is no fall: every tone out may be the same.
        ({"darkest": 9, "points": [[2, 9], [253, 9]], "lightest": 9}, None),
        ({"points": [[10, 0], [20, 0], [30, 255], [40, 255], [50, 255]]}, None),
        ({"points": [[2, 0], [3, 1], [253, 255]]}, None),
    ],
)
def test_a_curve_goes_to_its_ends(curve: dict[str, object], look: Look | None) -> None:
    zero = {"shadows": 0, "midtone_contrast": 0, "highlights": 0}
    taken = checked({**zero, **STRAIGHT, **curve})
    if look is not None:
        assert taken == look
    else:
        assert [list(point) for point in taken.points] == curve["points"]


@pytest.mark.parametrize(
    ("body", "words"),
    [
        ({}, "shadows is missing"),
        ({"shadows": 1, "highlights": 2}, "midtone_contrast is missing"),
        ({**GOOD, "blacks": 3}, "'blacks' is no part"),
        (
            {**GOOD, "black_point": 101},
            "black_point was given 101, and takes a whole",
        ),
        ({**GOOD, "white_point": -1}, "white_point was given -1"),
        ({**GOOD, "black_point": 0.5}, "black_point was given 0.5"),
        ({**GOOD, "black_point": True}, "black_point was given True"),
        ({**GOOD, "white_point": None}, "white_point was given None"),
        ({k: v for k, v in GOOD.items() if k != "white_point"}, "white_point is missing"),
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
def test_anything_else_says_which_part_and_what_it_takes(
    body: dict[str, object], words: str
) -> None:
    message, hint = refusal(body)
    assert words in message
    if "was given" in words and "_point" not in words:
        assert "from -100 to 100" in message
    assert '"midtone_contrast": ' in hint
    assert "all eight parts" in hint
    assert '"black_point": ' in hint


def refusal(body: dict[str, object]) -> tuple[str, str]:
    with pytest.raises(InvalidLookError) as refused:
        checked(body)
    assert "Nothing was changed." in refused.value.message
    assert len(refused.value.message) < 400
    assert refused.value.hint is not None
    return refused.value.message, refused.value.hint


#: Curves that no preset takes, and the words that say why.
BAD_CURVES: list[tuple[dict[str, object], str]] = [
    ({"darkest": -1}, "darkest was given -1"),
    ({"darkest": True}, "darkest was given True"),
    ({"darkest": 2.0}, "darkest was given 2.0"),
    ({"lightest": 256}, "lightest was given 256"),
    ({"lightest": "240"}, "lightest was given '240'"),
    ({"points": None}, "points was given None"),
    ({"points": {"72": 74}}, "takes a list of points"),
    ({"points": [72, 74]}, "point 1 is 72"),
    ({"points": [[72]]}, "point 1 is [72]"),
    ({"points": [[72, 74, 1]]}, "point 1 is [72, 74, 1]"),
    ({"points": [[72, 74], [180, 190.5]]}, "point 2 is [180, 190.5]"),
    ({"points": [[72, 256]]}, "point 1 is [72, 256]"),
    ({"points": [[72, -1]]}, "point 1 is [72, -1]"),
    ({"points": [[72, None]]}, "point 1 is [72, None]"),
    ({"points": [[72, True]]}, "point 1 is [72, True]"),
    # The two ends stand there.
    ({"points": [[0, 74]]}, "point 1 has 0 in"),
    ({"points": [[255, 255]], "lightest": None}, "point 1 has 255 in"),
    # So near an end that the curve has no room for it.
    ({"points": [[1, 74]]}, "point 1 has 1 in"),
    ({"points": [[254, 255]], "lightest": None}, "from 2 to 253"),
    ({"points": [[10 * n, 10 * n] for n in range(1, 7)]}, "there are 6 points"),
    ({"points": [[72, 74], [72, 90]]}, "point 2 has 72 in, and the one before it 72"),
    ({"points": [[72, 74], [60, 90]]}, "point 2 has 60 in, and the one before it 72"),
    ({"points": [[72, 74], [180, 73]]}, "point 2 has 73 out, and the one before it 74"),
    ({"darkest": 75}, "darkest is 75, over the 74 out of point 1"),
    ({"lightest": 189}, "lightest is 189, under the 190 out of point 2"),
    ({"darkest": 200, "lightest": 100, "points": []}, "darkest is 200, over lightest"),
]


@pytest.mark.parametrize(("curve", "words"), BAD_CURVES)
def test_a_curve_that_falls_or_has_no_tones_is_refused(
    curve: dict[str, object], words: str
) -> None:
    message, _ = refusal({**GOOD, **curve})
    assert words in message


def test_a_look_out_of_range_cannot_be_made() -> None:
    with pytest.raises(ValueError, match="highlights"):
        Look(highlights=200)
    with pytest.raises(ValueError, match="lightest"):
        Look(lightest=256)
    for out in (-1, 101):
        with pytest.raises(ValueError, match="black_point"):
            Look(black_point=out)
        with pytest.raises(ValueError, match="white_point"):
            Look(white_point=out)
    with pytest.raises(ValueError, match="point 2"):
        Look(points=((72, 74), (180, 73)))
    with pytest.raises(ValueError, match="darkest"):
        Look(darkest=75, points=((72, 74),))


# --- reading and setting ----------------------------------------------------------------------


def test_a_new_catalogue_has_no_adjusted_preset(catalogue: Catalogue) -> None:
    assert catalogue.preset_looks() == {}


def test_setting_it_writes_one_row_of_each_and_one_event(
    catalogue: Catalogue, db_path: Path
) -> None:
    assert catalogue.set_preset_look("Warm evening", LOOK, actor="web") == LOOK

    assert catalogue.preset_looks() == {"Warm evening": LOOK}
    assert stored(db_path) == [("Warm evening", 20, 35, -25, "web")]
    assert stored_curves(db_path) == [("Warm evening", 10, 240, "[[72, 74], [180, 190]]", "web")]
    assert stored_points(db_path) == [("Warm evening", 40, 5, "web")]
    (event,) = catalogue.events()
    assert (event.action, event.actor) == (PRESET_LOOK_CHANGED, "web")
    assert event.old == "shadows 0, midtone_contrast 0, highlights 0"
    assert event.new == (
        "shadows 20, midtone_contrast 35, highlights -25, darkest 10, lightest 240, "
        "point 72 to 74, point 180 to 190, black_point 40, white_point 5"
    )
    assert event.detail == {"preset": "Warm evening"}
    assert event.roll_id is None


@pytest.mark.parametrize(
    ("look", "rows"),
    [
        (SLIDERS, (1, 0, 0)),
        (CURVE, (0, 1, 0)),
        (Look(lightest=200), (0, 1, 0)),
        (Look(darkest=0), (0, 1, 0)),
        (Look(points=((128, 128),)), (0, 1, 0)),
        (ENDS, (0, 0, 1)),
        (Look(black_point=1), (0, 0, 1)),
        (Look(white_point=100), (0, 0, 1)),
        (Look(shadows=1, white_point=100), (1, 0, 1)),
    ],
)
def test_a_part_that_changes_nothing_has_no_row(
    catalogue: Catalogue, db_path: Path, look: Look, rows: tuple[int, int, int]
) -> None:
    catalogue.set_preset_look("Warm evening", look, actor="web")

    assert catalogue.preset_looks() == {"Warm evening": look}
    found = (stored(db_path), stored_curves(db_path), stored_points(db_path))
    assert tuple(len(each) for each in found) == rows


def test_one_part_changes_and_the_other_stays(catalogue: Catalogue, db_path: Path) -> None:
    catalogue.set_preset_look("Warm evening", LOOK, actor="web")

    catalogue.set_preset_look("Warm evening", SLIDERS, actor="other")
    assert catalogue.preset_looks() == {"Warm evening": SLIDERS}
    # The sliders are as they were saved the first time.
    assert stored(db_path) == [("Warm evening", 20, 35, -25, "web")]

    assert stored_points(db_path) == []

    catalogue.set_preset_look("Warm evening", CURVE, actor="other")
    assert catalogue.preset_looks() == {"Warm evening": CURVE}
    assert stored(db_path) == []
    assert [each.new for each in catalogue.events()][1:] == [
        "shadows 20, midtone_contrast 35, highlights -25",
        "shadows 0, midtone_contrast 0, highlights 0, darkest 10, point 72 to 74, point 180 to 190",
    ]


def test_the_points_change_alone_and_nothing_else_is_written_again(
    catalogue: Catalogue, db_path: Path
) -> None:
    catalogue.set_preset_look("Warm evening", LOOK, actor="web")
    now = replace(LOOK, black_point=0)

    catalogue.set_preset_look("Warm evening", now, actor="other")

    assert catalogue.preset_looks() == {"Warm evening": now}
    assert stored_points(db_path) == [("Warm evening", 0, 5, "other")]
    assert [each[-1] for each in stored(db_path) + stored_curves(db_path)] == ["web", "web"]


def test_each_preset_has_its_own(catalogue: Catalogue) -> None:
    catalogue.set_preset_look("Warm evening", SLIDERS, actor="web")
    catalogue.set_preset_look("Soft mono", CURVE, actor="web")
    catalogue.set_preset_look("Warm evening", Look(highlights=5), actor="web")

    assert catalogue.preset_looks() == {
        "Warm evening": Look(highlights=5),
        "Soft mono": CURVE,
    }
    assert catalogue.events()[-1].old == "shadows 20, midtone_contrast 35, highlights -25"


def test_a_look_with_nothing_in_it_takes_the_rows_away_and_is_logged(
    catalogue: Catalogue, db_path: Path
) -> None:
    catalogue.set_preset_look("Warm evening", LOOK, actor="web")

    assert catalogue.set_preset_look("Warm evening", NO_LOOK, actor="web") == NO_LOOK

    assert catalogue.preset_looks() == {}
    assert stored(db_path) == []
    assert stored_curves(db_path) == []
    assert stored_points(db_path) == []
    assert len(catalogue.events()) == 2


def test_values_it_has_already_are_no_change(catalogue: Catalogue) -> None:
    catalogue.set_preset_look("Warm evening", NO_LOOK, actor="web")
    assert catalogue.events() == []
    catalogue.set_preset_look("Warm evening", LOOK, actor="web")
    catalogue.set_preset_look("Warm evening", LOOK, actor="web")
    assert len(catalogue.events()) == 1


def test_a_failure_part_way_changes_nothing(
    catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalogue.set_preset_look("Soft mono", SLIDERS, actor="web")

    def failing(self: Catalogue, *args: object, **kwargs: object) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    # The log comes last, after both tables.
    monkeypatch.setattr(Catalogue, "_log", failing)
    with pytest.raises(sqlite3.OperationalError):
        catalogue.set_preset_look("Warm evening", LOOK, actor="web")
    with pytest.raises(sqlite3.OperationalError):
        catalogue.set_preset_look("Soft mono", CURVE, actor="web")
    monkeypatch.undo()

    assert catalogue.preset_looks() == {"Soft mono": SLIDERS}


# --- a curve that nobody could have saved -------------------------------------------------------


def corrupt(db_path: Path, points: str, darkest: int | None = None) -> None:
    """What only another tool can write: the table's own checks let it through."""
    with closing(sqlite3.connect(db_path, autocommit=True)) as connection:
        connection.execute(
            "UPDATE preset_curves SET points = ?, darkest = ? WHERE preset = 'Warm evening'",
            (points, darkest),
        )


@pytest.mark.parametrize(
    ("points", "darkest"),
    [
        ('["a"]', None),
        ("[72, 74]", None),
        ("[[10, null]]", None),
        ("[[10.5, 20]]", None),
        ("[[180, 190], [72, 74]]", None),
        ("[[1, 20]]", None),
        ("[[72, 74]]", 200),
    ],
)
def test_a_curve_that_cannot_be_read_counts_as_none(
    catalogue: Catalogue,
    db_path: Path,
    caplog: pytest.LogCaptureFixture,
    points: str,
    darkest: int | None,
) -> None:
    catalogue.set_preset_look("Warm evening", LOOK, actor="web")
    catalogue.set_preset_look("Soft mono", LOOK, actor="web")
    corrupt(db_path, points, darkest)

    # The sliders and the points are read all the same.
    left = replace(SLIDERS, black_point=40, white_point=5)
    assert catalogue.preset_looks() == {"Warm evening": left, "Soft mono": LOOK}

    (warning,) = caplog.records
    assert warning.levelname == "WARNING"
    assert "'Warm evening'" in warning.getMessage()
    assert "point" in warning.getMessage()
    # Another preset can still be saved.
    catalogue.set_preset_look("Soft mono", CURVE, actor="web")


@pytest.mark.parametrize("look", [LOOK, SLIDERS])
def test_a_save_replaces_a_curve_that_cannot_be_read(
    catalogue: Catalogue, db_path: Path, caplog: pytest.LogCaptureFixture, look: Look
) -> None:
    catalogue.set_preset_look("Warm evening", LOOK, actor="web")
    corrupt(db_path, '["a"]')

    # Also with no curve, which is what the page showed.
    catalogue.set_preset_look("Warm evening", look, actor="web")

    caplog.clear()
    assert catalogue.preset_looks() == {"Warm evening": look}
    assert caplog.records == []
    assert len(stored_curves(db_path)) == (1 if look.points else 0)
    assert catalogue.events()[-1].detail == {
        "preset": "Warm evening",
        "unreadable_curve": 'darkest None, lightest 240, points ["a"]',
    }


@pytest.mark.parametrize(("preset", "actor"), [(" ", "web"), ("Warm evening", " ")])
def test_an_empty_name_or_actor_is_a_fault_in_the_caller(
    catalogue: Catalogue, preset: str, actor: str
) -> None:
    with pytest.raises(ValueError):
        catalogue.set_preset_look(preset, LOOK, actor=actor)


def test_only_the_store_writes_the_event(catalogue: Catalogue) -> None:
    assert PRESET_LOOK_CHANGED in STATE_CHANGE_ACTIONS
    with pytest.raises(ValueError):
        catalogue.record_event(PRESET_LOOK_CHANGED, actor="web")


def test_a_busy_catalogue_is_reported_as_busy(db_path: Path, catalogue: Catalogue) -> None:
    with (
        Catalogue.open(db_path, timeout=0.05) as waiting,
        closing(sqlite3.connect(db_path, autocommit=True)) as holder,
    ):
        holder.execute("BEGIN EXCLUSIVE")
        with pytest.raises(CatalogueBusyError):
            waiting.set_preset_look("Warm evening", LOOK, actor="web")
        with pytest.raises(CatalogueBusyError):
            waiting.preset_looks()
        holder.execute("ROLLBACK")
