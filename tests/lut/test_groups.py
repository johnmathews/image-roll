"""Which photos judge which: no scene may be on both sides."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from image_roll.lut.errors import MatchError
from image_roll.lut.groups import GROUPS, groups_of, scenes_among, scenes_of
from image_roll.lut.matching import Camera, Photo, Render
from image_roll.render.recipe import RECIPE

NOON = datetime(2026, 12, 1, 12)


def photo(name: str, minutes: float | None, sha256: str | None = None) -> Photo:
    sha256 = sha256 or f"{sum(map(ord, name)):064x}"
    taken = None if minutes is None else NOON + timedelta(minutes=minutes)
    path = Path(f"{sha256}.{RECIPE.identity}.tif")
    return Photo(name, Render(path, sha256, RECIPE.identity, "5.8.0", Camera("A", "B"), taken))


def names(photos: tuple[Photo, ...]) -> str:
    return "".join(each.name for each in photos)


def test_photos_within_five_minutes_of_one_another_are_one_scene() -> None:
    """Chained: a and c are eight minutes apart, and b lies between them."""
    photos = [photo("d", 13.1), photo("c", 8), photo("a", 0), photo("b", 4), photo("e", 60)]

    assert [names(scene) for scene in scenes_of(photos)] == ["abc", "d", "e"]


def test_every_photo_is_in_one_group_and_no_scene_is_in_two() -> None:
    # Nine scenes, of 3, 2, 2, 2, 2, 1, 1, 1 and 1 photos.
    sizes = [3, 2, 2, 2, 2, 1, 1, 1, 1]
    photos = [
        photo(chr(97 + sum(sizes[:scene]) + place), scene * 60 + place)
        for scene, size in enumerate(sizes)
        for place in range(size)
    ]

    groups = groups_of(photos)

    assert sorted(names(tuple(each for group in groups for each in group.photos))) == sorted(
        each.name for each in photos
    )
    assert [len(group.photos) for group in groups] == [3, 3, 3, 3, 3]
    of = {each.name: place for place, group in enumerate(groups) for each in group.photos}
    for scene in scenes_of(photos):
        assert len({of[each.name] for each in scene}) == 1


def test_the_groups_are_the_same_whatever_the_order_and_follow_the_checksums() -> None:
    photos = [photo(f"P{n}", n * 60, f"{(n * 7) % 12:064x}") for n in range(12)]

    groups = groups_of(photos)

    assert groups_of(photos[::-1]) == groups
    first = [int(group.photos[0].render.sha256, 16) for group in groups]
    assert first == [0, 1, 2, 3, 4], "scenes of one size are dealt by their checksum"


def test_a_photo_that_does_not_say_when_it_was_taken_is_named() -> None:
    with pytest.raises(MatchError, match="lost does not say when it was taken"):
        groups_of([photo(f"P{n}", n * 60) for n in range(6)] + [photo("lost", None)])


def test_with_fewer_scenes_than_groups_there_is_nothing_to_judge_by() -> None:
    many = [photo(f"P{n}{m}", n * 60 + m) for n in range(GROUPS - 1) for m in range(4)]

    with pytest.raises(MatchError, match="show 4 scenes, and at least 5 are needed"):
        groups_of(many)
    assert len(groups_of([*many, photo("one more", 999)])) == GROUPS


def test_scenes_are_counted_among_the_photos_that_are_left() -> None:
    photos = [photo("a", 0), photo("b", 1), *(photo(f"P{n}", n * 60) for n in range(1, 6))]
    groups = groups_of(photos)

    assert scenes_among(groups, {each.name for each in photos}) == 6
    assert scenes_among(groups, {"b", "P1"}) == 2
    assert scenes_among(groups, ()) == 0
