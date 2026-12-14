"""How a shot search reads its query (``docs/api.md`` §4.12, items 1 to 3)."""

from __future__ import annotations

import pytest
from image_roll.search.shots import Query, Word, read_query

from image_roll.catalogue.analysis_models import Suggestion
from image_roll.catalogue.models import ShotShape
from image_roll.catalogue.store import ShotMatch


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
        ("kept", "Kept", ShotMatch()),
        ("undecided", "Undecided", ShotMatch()),
        ("rejected", "Rejected", ShotMatch()),
        ("pick", "Pick", ShotMatch(suggestion=Suggestion.PICK)),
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
    ],
)
def test_any_other_query_is_free_text(typed: str, match: ShotMatch) -> None:
    query = read_query(typed)

    assert query is not None
    assert query.word is None
    assert query.match() == match
