"""How a shot search reads its query (``docs/api.md`` §4.12, items 1 to 3)."""

from __future__ import annotations

import pytest

from image_roll.catalogue.analysis_models import Suggestion
from image_roll.catalogue.models import ShotShape
from image_roll.catalogue.store import ShotMatch
from image_roll.search.shots import Query, Word, read_query


def test_a_query_under_two_characters_finds_nothing() -> None:
    assert read_query("") is None
    assert read_query("  x ") is None


def test_the_query_is_trimmed_lower_cased_and_its_spaces_squeezed() -> None:
    query = read_query("  Demo   CAMERA ")

    assert query == Query(text="demo camera", word=None)


@pytest.mark.parametrize(
    ("typed", "label", "match"),
    [
        ("blurry", "Blurry", ShotMatch(reason="Blurry")),
        ("Soft", "Soft", ShotMatch(reason="Soft")),
        ("exact duplicate", "Exact duplicate", ShotMatch(reason="Exact duplicate")),
        ("duplicate", "Exact duplicate", ShotMatch(reason="Exact duplicate")),
        ("highlights clipped", "Highlights clipped", ShotMatch(reason="Highlights clipped")),
        ("highlights", "Highlights clipped", ShotMatch(reason="Highlights clipped")),
        ("clipped", "Highlights clipped", ShotMatch(reason="Highlights clipped")),
        ("shadows crushed", "Shadows crushed", ShotMatch(reason="Shadows crushed")),
        ("shadows", "Shadows crushed", ShotMatch(reason="Shadows crushed")),
        ("crushed", "Shadows crushed", ShotMatch(reason="Shadows crushed")),
        ("eyes closed", "Eyes closed", ShotMatch(reason="Eyes closed", reason_counted=True)),
        ("Closed eyes", "Eyes closed", ShotMatch(reason="Eyes closed", reason_counted=True)),
        ("eyes", "Eyes closed", ShotMatch(reason="Eyes closed", reason_counted=True)),
        ("subject cut off", "Subject cut off", ShotMatch(reason="Subject cut off")),
        ("Cut off", "Subject cut off", ShotMatch(reason="Subject cut off")),
        ("cluttered", "Cluttered", ShotMatch(reason="Cluttered")),
        ("clutter", "Cluttered", ShotMatch(reason="Cluttered")),
        ("flat depth", "Flat depth", ShotMatch(reason="Flat depth")),
        ("Flat", "Flat depth", ShotMatch(reason="Flat depth")),
        (
            "subject in a softer layer",
            "Subject in a softer layer",
            ShotMatch(reason="Subject in a softer layer"),
        ),
        (
            "softer layer",
            "Subject in a softer layer",
            ShotMatch(reason="Subject in a softer layer"),
        ),
        ("soft layer", "Subject in a softer layer", ShotMatch(reason="Subject in a softer layer")),
        ("soft", "Soft", ShotMatch(reason="Soft")),
        ("kept", "Kept", ShotMatch()),
        ("undecided", "Undecided", ShotMatch()),
        ("rejected", "Rejected", ShotMatch()),
        ("Not viewed", "Not viewed", ShotMatch()),
        ("suggested", "Suggested", ShotMatch(suggestion=Suggestion.PICK, has_company=True)),
        ("pick", "Suggested", ShotMatch(suggestion=Suggestion.PICK, has_company=True)),
        ("video", "Video", ShotMatch(shape=ShotShape.VIDEO)),
        ("Videos", "Video", ShotMatch(shape=ShotShape.VIDEO)),
    ],
)
def test_a_word_of_the_list_finds_by_that_word_alone(
    typed: str, label: str, match: ShotMatch
) -> None:
    query = read_query(typed)

    assert query is not None
    assert isinstance(query.word, Word)
    assert query.word.label == label
    assert query.match() == match


@pytest.mark.parametrize(
    ("typed", "match"),
    [
        ("DSCF41", ShotMatch(text="dscf41")),
        ("x100vi", ShotMatch(text="x100vi")),
        ("20", ShotMatch(text="20")),
        ("2026", ShotMatch(text="2026", captured="2026")),
        ("2026-12-11", ShotMatch(text="2026-12-11", captured="2026-12-11")),
        ("2026-12-11 14:05", ShotMatch(text="2026-12-11 14:05", captured="2026-12-11t14:05")),
        ("14:05", ShotMatch(text="14:05", clock="14:05")),
        ("9:05", ShotMatch(text="9:05", clock="09:05")),
        ("blurry shots", ShotMatch(text="blurry shots")),
        ("viewed", ShotMatch(text="viewed")),
        ("not", ShotMatch(text="not")),
    ],
)
def test_any_other_query_is_free_text(typed: str, match: ShotMatch) -> None:
    query = read_query(typed)

    assert query is not None
    assert query.word is None
    assert query.match() == match


def test_eyes_closed_shows_on_a_tile_with_or_without_the_count_of_faces() -> None:
    query = read_query("eyes closed")

    assert query is not None
    assert query.shows(["Eyes closed"], "not_viewed", under_review=True)
    assert query.shows(
        ["Highlights clipped", "Eyes closed (2 of 5 faces)"], "not_viewed", under_review=True
    )
    assert not query.shows(["Eyes closedish"], "not_viewed", under_review=True)
    assert not query.shows(["Eyes closed(2 of 5 faces)"], "not_viewed", under_review=True)
    assert not query.shows(["Blurry"], "not_viewed", under_review=True)


def test_another_reason_shows_only_when_the_tile_says_exactly_it() -> None:
    query = read_query("blurry")

    assert query is not None
    assert query.shows(["Blurry"], "not_viewed", under_review=True)
    assert not query.shows(["Blurry (2 of 5 faces)"], "not_viewed", under_review=True)


@pytest.mark.parametrize(
    ("typed", "under_review", "past_it"),
    [
        ("kept", {"kept"}, {"kept"}),
        ("rejected", {"rejected"}, {"rejected"}),
        ("not viewed", {"not_viewed"}, set()),
        ("undecided", {"rejected", "not_viewed"}, set()),
    ],
)
def test_a_state_finds_the_shots_in_it_and_undecided_both_that_are_not_kept(
    typed: str, under_review: set[str], past_it: set[str]
) -> None:
    query = read_query(typed)

    assert query is not None
    for reviewed, states, wanted in (
        (True, ("kept", "rejected", "not_viewed"), under_review),
        (False, ("kept", "rejected"), past_it),
    ):
        assert {s for s in states if query.shows([], s, under_review=reviewed)} == wanted
