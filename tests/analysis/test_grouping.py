"""Grouping: bursts by capture-time gap, near-duplicates by difference hash, then look-alikes."""

from __future__ import annotations

import math
import random
from datetime import datetime

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.grouping import (
    Grouped,
    Member,
    difference_hash,
    group_shots,
    hamming,
    hash_from_hex,
    hash_to_hex,
)
from image_roll.catalogue.analysis_models import GroupKind
from tests.analysis.conftest import at, blurred, scene

GAP = 2.0
DISTANCE = 8
SIMILARITY = 0.951

#: Three hashes far apart from each other, and one two bits from the first.
A = 0x0000_0000_0000_0000
A_NEAR = 0x0000_0000_0000_0003
B = 0xFFFF_FFFF_0000_0000
C = 0x0F0F_0F0F_F0F0_F0F0


def member(
    shot_id: int,
    seconds: float | None,
    dhash: int | None = None,
    embedding: NDArray[np.float32] | None = None,
) -> Member:
    capture_time: datetime | None = None if seconds is None else at(seconds)
    return Member(shot_id=shot_id, capture_time=capture_time, dhash=dhash, embedding=embedding)


def group(
    members: list[Member],
    *,
    gap: float = GAP,
    distance: int = DISTANCE,
    similarity: float = SIMILARITY,
) -> list[Grouped]:
    return group_shots(members, gap_seconds=gap, max_distance=distance, min_similarity=similarity)


def unit(degrees: float) -> NDArray[np.float32]:
    """A unit vector at ``degrees`` in the first two of 8 dimensions.

    Two of them have a cosine similarity of the cosine of the angle between them.
    """
    vector = np.zeros(8, dtype=np.float32)
    vector[0], vector[1] = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return vector


def angle_for(similarity: float) -> float:
    """The angle between two of :func:`unit`'s vectors with this cosine similarity."""
    return math.degrees(math.acos(similarity))


def shape(groups: list[Grouped]) -> list[tuple[GroupKind, tuple[int, ...]]]:
    return [(g.kind, g.shot_ids) for g in groups]


# --- the difference hash -------------------------------------------------------------------


def test_the_same_picture_has_the_same_hash_and_a_blurred_copy_is_close() -> None:
    picture = scene(1)

    assert difference_hash(picture) == difference_hash(picture.copy())
    assert hamming(difference_hash(picture), difference_hash(blurred(picture, 2.0))) <= 3
    assert hamming(difference_hash(picture), difference_hash(scene(1, shift=4))) <= 3


def test_different_pictures_have_distant_hashes() -> None:
    hashes = [difference_hash(scene(seed)) for seed in range(1, 9)]

    distances = [hamming(a, b) for i, a in enumerate(hashes) for b in hashes[i + 1 :]]

    assert min(distances) > DISTANCE + 4


def test_the_hash_is_64_bits_read_left_to_right() -> None:
    brighter_to_the_right = Image.linear_gradient("L").rotate(90).convert("RGB")
    darker_to_the_right = Image.linear_gradient("L").rotate(-90).convert("RGB")
    flat = Image.new("RGB", (64, 64), (120, 120, 120))

    assert difference_hash(brighter_to_the_right) == 2**64 - 1
    assert difference_hash(darker_to_the_right) == 0
    assert difference_hash(flat) == 0


def test_hamming_counts_differing_bits() -> None:
    assert hamming(A, A) == 0
    assert hamming(A, A_NEAR) == 2
    assert hamming(0, 2**64 - 1) == 64


def test_a_hash_round_trips_through_its_text_form() -> None:
    for value in (0, 3, B, 2**64 - 1):
        text = hash_to_hex(value)
        assert len(text) == 16
        assert hash_from_hex(text) == value
    assert hash_to_hex(255) == "00000000000000ff"


# --- bursts --------------------------------------------------------------------------------


def test_five_frames_within_two_seconds_are_one_burst() -> None:
    members = [member(i, 0.4 * i, dhash) for i, dhash in enumerate((A, B, C, A, B), start=1)]

    assert shape(group(members, distance=0)) == [(GroupKind.BURST, (1, 2, 3, 4, 5))]


def test_the_gap_is_between_neighbours_so_a_long_burst_stays_whole() -> None:
    members = [member(i, 1.5 * i) for i in range(1, 7)]  # 7.5 s end to end

    assert shape(group(members)) == [(GroupKind.BURST, (1, 2, 3, 4, 5, 6))]


def test_a_gap_of_exactly_the_limit_joins_and_a_longer_one_splits() -> None:
    members = [member(1, 0.0), member(2, 2.0), member(3, 4.001)]

    assert shape(group(members)) == [(GroupKind.BURST, (1, 2)), (GroupKind.SINGLE, (3,))]


def test_the_gap_is_configurable() -> None:
    members = [member(1, 0.0), member(2, 2.0), member(3, 6.0)]

    assert shape(group(members, gap=0.5)) == [
        (GroupKind.SINGLE, (1,)),
        (GroupKind.SINGLE, (2,)),
        (GroupKind.SINGLE, (3,)),
    ]
    assert shape(group(members, gap=5.0)) == [(GroupKind.BURST, (1, 2, 3))]


def test_frames_far_apart_with_different_content_are_separate_groups() -> None:
    members = [member(1, 0.0, A), member(2, 60.0, B), member(3, 120.0, C)]

    assert shape(group(members)) == [
        (GroupKind.SINGLE, (1,)),
        (GroupKind.SINGLE, (2,)),
        (GroupKind.SINGLE, (3,)),
    ]


def test_a_shot_without_a_capture_time_is_its_own_group() -> None:
    members = [member(1, 0.0, A), member(2, 1.0, B), member(3, None, C), member(4, None, B ^ C)]

    assert shape(group(members)) == [
        (GroupKind.BURST, (1, 2)),
        (GroupKind.SINGLE, (3,)),
        (GroupKind.SINGLE, (4,)),
    ]


# --- near-duplicates -----------------------------------------------------------------------


def test_two_near_identical_frames_far_apart_share_a_group() -> None:
    members = [member(1, 0.0, A), member(2, 600.0, B), member(3, 3600.0, A_NEAR)]

    assert shape(group(members)) == [(GroupKind.SIMILAR, (1, 3)), (GroupKind.SINGLE, (2,))]


def test_the_distance_limit_is_inclusive_and_configurable() -> None:
    eight_bits_away = 0xFF
    nine_bits_away = 0x1FF
    members = [member(1, 0.0, A), member(2, 600.0, eight_bits_away), member(3, 1200.0, B)]

    assert shape(group(members, distance=8))[0] == (GroupKind.SIMILAR, (1, 2))
    assert shape(group(members, distance=7))[0] == (GroupKind.SINGLE, (1,))
    members[1] = member(2, 600.0, nine_bits_away)
    assert shape(group(members, distance=8))[0] == (GroupKind.SINGLE, (1,))


def test_a_distance_of_zero_merges_only_identical_hashes() -> None:
    members = [member(1, 0.0, A), member(2, 600.0, A_NEAR), member(3, 1200.0, A)]

    assert shape(group(members, distance=0)) == [
        (GroupKind.SIMILAR, (1, 3)),
        (GroupKind.SINGLE, (2,)),
    ]


def test_a_similar_frame_pulls_two_bursts_into_one_group_in_capture_order() -> None:
    members = [
        member(1, 0.0, A),
        member(2, 1.0, B),
        member(3, 900.0, C),
        member(4, 1800.0, A_NEAR),
        member(5, 1801.0, B ^ C),
    ]

    assert shape(group(members)) == [
        (GroupKind.SIMILAR, (1, 2, 4, 5)),
        (GroupKind.SINGLE, (3,)),
    ]


def test_merging_is_transitive() -> None:
    step = 0xFF  # eight bits
    members = [
        member(1, 0.0, 0),
        member(2, 600.0, step),
        member(3, 1200.0, step | (step << 8)),
    ]
    assert hamming(members[0].dhash or 0, members[2].dhash or 0) == 16

    assert shape(group(members)) == [(GroupKind.SIMILAR, (1, 2, 3))]


def test_near_identical_frames_inside_one_burst_stay_a_burst() -> None:
    members = [member(1, 0.0, A), member(2, 0.5, A_NEAR), member(3, 1.0, A)]

    assert shape(group(members)) == [(GroupKind.BURST, (1, 2, 3))]


def test_a_shot_without_a_hash_groups_by_time_only() -> None:
    members = [member(1, 0.0, None), member(2, 1.0, A), member(3, 600.0, None), member(4, 900.0, A)]

    assert shape(group(members)) == [(GroupKind.SIMILAR, (1, 2, 4)), (GroupKind.SINGLE, (3,))]


def test_a_shot_without_a_time_still_joins_its_near_duplicate() -> None:
    members = [member(1, 0.0, A), member(2, None, A_NEAR)]

    assert shape(group(members)) == [(GroupKind.SIMILAR, (1, 2))]


def test_no_shots_give_no_groups() -> None:
    assert group([]) == []


@pytest.mark.parametrize("seed", range(20))
def test_every_shot_lands_in_exactly_one_group_and_the_order_is_stable(seed: int) -> None:
    rng = random.Random(seed)
    clock = 0.0
    members: list[Member] = []
    for shot_id in range(1, rng.randint(2, 40)):
        clock += rng.choice((0.3, 1.0, 2.0, 2.5, 30.0))
        timed = rng.random() > 0.15
        hashed = rng.random() > 0.15
        members.append(
            member(
                shot_id, clock if timed else None, rng.choice((A, A_NEAR, B, C)) if hashed else None
            )
        )
    members.sort(key=lambda m: (m.capture_time is None, m.capture_time or at(0), m.shot_id))
    order = {m.shot_id: index for index, m in enumerate(members)}

    groups = group(members)

    seen = [shot_id for g in groups for shot_id in g.shot_ids]
    assert sorted(seen) == sorted(order)
    assert len(seen) == len(set(seen))
    for g in groups:
        assert list(g.shot_ids) == sorted(g.shot_ids, key=order.__getitem__)
        assert (g.kind is GroupKind.SINGLE) == (len(g.shot_ids) == 1)
    firsts = [order[g.shot_ids[0]] for g in groups]
    assert firsts == sorted(firsts)
    assert group(members) == groups


# --- look-alikes -----------------------------------------------------------------------------
#
# Each frame below is an hour from the next, with a hash far from every other, so time and the
# hash keep every one apart: only the embeddings join them.

#: A little under the threshold's angle, so the pair is at or above it with room for rounding.
CLOSE = angle_for(SIMILARITY) * 0.9
#: A little over it, so the pair is below the threshold.
FAR = angle_for(SIMILARITY) * 1.1
HASHES = (A, B, C, B ^ C, 0x5555_5555_5555_5555, 0x3333_3333_3333_3333)


def apart(*embeddings: NDArray[np.float32] | None) -> list[Member]:
    """One frame an hour for each embedding, each with a hash far from the others'."""
    return [
        member(index, 3600.0 * index, HASHES[index - 1], embedding)
        for index, embedding in enumerate(embeddings, start=1)
    ]


def test_the_threshold_is_the_one_john_marked() -> None:
    assert math.cos(math.radians(CLOSE)) > SIMILARITY > math.cos(math.radians(FAR))
    assert min(hamming(a, b) for i, a in enumerate(HASHES) for b in HASHES[i + 1 :]) > DISTANCE


def test_one_strong_pair_merges_two_groups_whatever_the_rest_of_them() -> None:
    members = [
        member(1, 0.0, A, unit(0)),
        member(2, 1.0, B, unit(90)),  # a burst with 1
        member(3, 3600.0, C, unit(180)),
        member(4, 3601.0, B ^ C, unit(90 + CLOSE)),  # a burst with 3, and like 2
    ]

    assert shape(group(members)) == [(GroupKind.SIMILAR, (1, 2, 3, 4))]


def test_look_alikes_merge_transitively() -> None:
    # 1 and 3 are two steps apart, too far for a pair of their own: 2 joins them.
    members = apart(unit(0), unit(CLOSE), unit(2 * CLOSE), unit(90))
    first, third = members[0].embedding, members[2].embedding
    assert first is not None and third is not None
    assert float(first @ third) < SIMILARITY

    assert shape(group(members)) == [(GroupKind.SIMILAR, (1, 2, 3)), (GroupKind.SINGLE, (4,))]


def test_nothing_under_the_threshold_merges() -> None:
    members = apart(unit(0), unit(FAR), unit(2 * FAR))

    assert shape(group(members)) == [
        (GroupKind.SINGLE, (1,)),
        (GroupKind.SINGLE, (2,)),
        (GroupKind.SINGLE, (3,)),
    ]


def test_the_threshold_is_inclusive_and_configurable() -> None:
    members = apart(unit(0), unit(60))  # a cosine similarity of 0.5, as near as floats go
    exactly = float(unit(0).astype(np.float64) @ unit(60).astype(np.float64))

    assert shape(group(members, similarity=exactly)) == [(GroupKind.SIMILAR, (1, 2))]
    assert shape(group(members, similarity=0.6))[0] == (GroupKind.SINGLE, (1,))


def test_a_shot_with_no_embedding_keeps_todays_grouping() -> None:
    members = [
        member(1, 0.0, A, unit(0)),
        member(2, 1.0, B, None),  # in 1's burst by time
        member(3, 3600.0, C, None),  # alone: no embedding, nothing near in time or hash
        member(4, 7200.0, B ^ C, unit(0)),  # like 1
        member(5, 10800.0, A_NEAR, None),  # 1's near-duplicate by hash
    ]

    assert shape(group(members)) == [
        (GroupKind.SIMILAR, (1, 2, 4, 5)),
        (GroupKind.SINGLE, (3,)),
    ]


def test_a_merged_group_keeps_capture_order_and_its_place_by_its_first_shot() -> None:
    members = [
        member(1, 0.0, A, unit(0)),
        member(2, 3600.0, B, unit(90)),
        member(3, 3601.0, B ^ C, unit(90)),  # a burst with 2
        member(4, 7200.0, C, unit(180)),
        member(5, 10800.0, 0x5555_5555_5555_5555, unit(1)),  # like 1
        member(6, 10801.0, 0x3333_3333_3333_3333, unit(45)),  # a burst with 5
    ]

    assert shape(group(members)) == [
        (GroupKind.SIMILAR, (1, 5, 6)),
        (GroupKind.BURST, (2, 3)),
        (GroupKind.SINGLE, (4,)),
    ]


def test_look_alikes_inside_one_burst_stay_a_burst() -> None:
    members = [member(1, 0.0, A, unit(0)), member(2, 0.5, B, unit(0)), member(3, 1.0, C, unit(0))]

    assert shape(group(members)) == [(GroupKind.BURST, (1, 2, 3))]


def test_a_shot_without_a_time_joins_its_look_alike() -> None:
    members = [member(1, 0.0, A, unit(0)), member(2, None, B, unit(CLOSE))]

    assert shape(group(members)) == [(GroupKind.SIMILAR, (1, 2))]


def test_many_look_alikes_merge_the_same_as_pair_by_pair() -> None:
    # More frames than one block of the comparison, so pairs across blocks are found too.
    rng = np.random.default_rng(7)
    count = 700
    centres = rng.normal(size=(20, 16))
    noise = rng.normal(scale=0.08, size=(count, 16))
    raw = centres[rng.integers(0, 20, size=count)] + noise
    vectors = (raw / np.linalg.norm(raw, axis=1, keepdims=True)).astype(np.float32)
    members = [member(index, 3600.0 * index, None, vectors[index]) for index in range(count)]

    groups = group(members)

    # The same groups, joined pair by pair with a union-find of its own.
    parent = list(range(count))

    def root(index: int) -> int:
        while parent[index] != index:
            index = parent[index]
        return index

    similarity = vectors.astype(np.float64) @ vectors.astype(np.float64).T
    for a in range(count):
        for b in np.flatnonzero(similarity[a, a + 1 :] >= SIMILARITY) + a + 1:
            parent[root(int(b))] = root(a)
    expected: dict[int, list[int]] = {}
    for index in range(count):
        expected.setdefault(root(index), []).append(index)
    assert sorted(g.shot_ids for g in groups) == sorted(tuple(v) for v in expected.values())
    assert 1 < len(groups) < count
