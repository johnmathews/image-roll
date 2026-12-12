"""Grouping: bursts by capture-time gap, then near-duplicates by difference hash.

Everything here is a pure function. ``docs/analysis.md`` §3 states the rules.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

import numpy as np
from PIL import Image

from image_roll.catalogue.analysis_models import GroupKind

#: The hash compares neighbours on a grid this many columns by this many rows.
_COLUMNS, _ROWS = 9, 8
HASH_BITS = (_COLUMNS - 1) * _ROWS


@dataclass(frozen=True, slots=True)
class Member:
    """What grouping needs to know about one shot."""

    shot_id: int
    capture_time: datetime | None
    #: The shot's difference hash. ``None`` for a shot with no preview.
    dhash: int | None = None


@dataclass(frozen=True, slots=True)
class Grouped:
    """One group: its kind and its shots in the order they were given."""

    kind: GroupKind
    shot_ids: tuple[int, ...]


def difference_hash(image: Image.Image) -> int:
    """A 64-bit hash of the picture's large shapes.

    The image is reduced to 9 by 8 greyscale pixels. Each bit says whether a
    pixel is brighter than its left neighbour, read row by row. Two pictures
    that look alike differ in few bits.
    """
    small = image.convert("L").resize((_COLUMNS, _ROWS), Image.Resampling.BOX)
    pixels = np.asarray(small, dtype=np.int16)
    value = 0
    for brighter in (pixels[:, 1:] > pixels[:, :-1]).flatten():
        value = (value << 1) | int(brighter)
    return value


def hamming(first: int, second: int) -> int:
    """How many bits differ between two hashes."""
    return (first ^ second).bit_count()


def hash_to_hex(value: int) -> str:
    """The hash as 16 hex digits, which is how the catalogue stores it."""
    return f"{value:0{HASH_BITS // 4}x}"


def hash_from_hex(text: str) -> int:
    return int(text, 16)


def group_shots(
    members: Sequence[Member], *, gap_seconds: float, max_distance: int
) -> list[Grouped]:
    """Put every shot in exactly one group.

    ``members`` are in display order: capture time, shots without one last.
    First, neighbours at most ``gap_seconds`` apart form a burst. Then any two
    shots whose hashes differ in at most ``max_distance`` bits have their groups
    merged, wherever they are in the roll. Groups come back ordered by their
    first shot, each with its shots in the order given.
    """
    # Each shot starts in the burst it belongs to by time. ``burst[i]`` is that burst's number.
    burst: list[int] = []
    previous: datetime | None = None
    for index, member in enumerate(members):
        joins = (
            member.capture_time is not None
            and previous is not None
            and (member.capture_time - previous).total_seconds() <= gap_seconds
        )
        burst.append(burst[-1] if joins else index)
        previous = member.capture_time

    # Merge bursts that hold near-duplicates. ``parent`` is a union-find over burst numbers.
    parent = list(range(len(members)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for index, number in enumerate(burst):
        parent[index] = number
    hashed = [
        (index, member.dhash) for index, member in enumerate(members) if member.dhash is not None
    ]
    merged: set[int] = set()
    for position, (first, first_hash) in enumerate(hashed):
        for second, second_hash in hashed[position + 1 :]:
            if hamming(first_hash, second_hash) > max_distance:
                continue
            first_root, second_root = root(first), root(second)
            if first_root != second_root:
                keep, drop = sorted((first_root, second_root))
                parent[drop] = keep
                merged.add(keep)

    groups: dict[int, list[int]] = {}
    for index, member in enumerate(members):
        groups.setdefault(root(index), []).append(member.shot_id)
    similar = {root(index) for index in merged}
    return [
        Grouped(
            kind=GroupKind.SINGLE
            if len(shot_ids) == 1
            else GroupKind.SIMILAR
            if first in similar
            else GroupKind.BURST,
            shot_ids=tuple(shot_ids),
        )
        for first, shot_ids in groups.items()
    ]
