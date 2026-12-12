"""Grouping: bursts by capture-time gap, then near-duplicates by difference hash."""

from __future__ import annotations

import random
from datetime import datetime

import pytest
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

#: Three hashes far apart from each other, and one two bits from the first.
A = 0x0000_0000_0000_0000
A_NEAR = 0x0000_0000_0000_0003
B = 0xFFFF_FFFF_0000_0000
C = 0x0F0F_0F0F_F0F0_F0F0


def member(shot_id: int, seconds: float | None, dhash: int | None = None) -> Member:
    capture_time: datetime | None = None if seconds is None else at(seconds)
    return Member(shot_id=shot_id, capture_time=capture_time, dhash=dhash)


def group(members: list[Member], *, gap: float = GAP, distance: int = DISTANCE) -> list[Grouped]:
    return group_shots(members, gap_seconds=gap, max_distance=distance)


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
