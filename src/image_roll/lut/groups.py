"""Which photos judge a LUT that was fitted to the others.

A LUT says nothing about how good it is on a photo it was fitted to, nor on another photo of
the same scene. So the photos are dealt into groups, and each group is judged by a LUT that was
fitted without it. The rule looks at capture times and checksums, and at no picture and no
result. ``docs/matching.md`` §2.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import timedelta

from image_roll.lut.errors import MatchError
from image_roll.lut.matching import Photo

#: How many groups there are. Every group needs a scene of its own, so this is also the
#: smallest number of scenes.
GROUPS = 5
#: Two photos taken within this time of one another most likely show one scene.
SAME_SCENE = timedelta(minutes=5)

type Scene = tuple[Photo, ...]


@dataclass(frozen=True, slots=True)
class Group:
    """Scenes that are judged by one LUT, which has seen none of them."""

    scenes: tuple[Scene, ...]

    @property
    def photos(self) -> Scene:
        return tuple(photo for scene in self.scenes for photo in scene)


def scenes_of(photos: Sequence[Photo]) -> list[Scene]:
    """The photos by scene: each taken within :data:`SAME_SCENE` of the one before it."""
    dated = []
    for photo in photos:
        if photo.render.taken is None:
            raise MatchError(
                f"{photo.name} does not say when it was taken, so nobody knows which other photos "
                "show the same scene.",
                hint="Use the RAW file as the camera wrote it, or take it out of its folder.",
            )
        dated.append((photo.render.taken, photo.render.sha256, photo))
    scenes: list[list[Photo]] = []
    before = None
    for taken, _, photo in sorted(dated, key=lambda each: each[:2]):
        if before is None or taken - before > SAME_SCENE:
            scenes.append([])
        scenes[-1].append(photo)
        before = taken
    return [tuple(scene) for scene in scenes]


def groups_of(photos: Sequence[Photo]) -> tuple[Group, ...]:
    """Deal the scenes into :data:`GROUPS` groups. ``MatchError`` when there are too few.

    The scenes with the most photos go first, and among equals the one with the lowest SHA-256.
    Each goes to the group with the fewest photos so far. Nobody chooses the order, and it is
    the same on every run.
    """
    scenes = scenes_of(photos)
    check_enough(len(scenes))
    dealt: list[list[Scene]] = [[] for _ in range(GROUPS)]
    for scene in sorted(scenes, key=lambda s: (-len(s), min(p.render.sha256 for p in s))):
        min(dealt, key=lambda group: sum(map(len, group))).append(scene)
    return tuple(Group(tuple(group)) for group in dealt)


def scenes_among(groups: Sequence[Group], names: Collection[str]) -> int:
    """How many scenes still have a photo when only these photos are left."""
    return sum(
        any(photo.name in names for photo in scene) for group in groups for scene in group.scenes
    )


def check_enough(scenes: int) -> None:
    if scenes < GROUPS:
        raise MatchError(
            f"The photos show {scenes} scene{'' if scenes == 1 else 's'}, and at least {GROUPS} "
            f"are needed. Each of {GROUPS} groups of photos is judged by a LUT fitted to the "
            "others, so each needs a scene that no other group has.",
            hint="Use photos taken more than five minutes apart. About 15 different scenes are "
            "of use.",
        )
