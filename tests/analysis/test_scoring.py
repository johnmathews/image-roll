"""Scoring: the tuning file, the weighted score, ranking and suggestions."""

from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from image_roll.analysis.errors import TuningFileError
from image_roll.analysis.eyes import read_eyes
from image_roll.analysis.faces import Face, HeadPose
from image_roll.analysis.scoring import (
    REASON_BLURRY,
    REASON_DUPLICATE,
    TAIL,
    Candidate,
    RollScales,
    SharpnessScale,
    Tuning,
    default_tuning,
    displayed_reasons,
    load_tuning,
    rank_group,
    roll_scales,
    save_tuning,
    sharpness_scale,
)
from image_roll.analysis.signals import REASON_SOFT, SHARPNESS, Reading, Sharpness
from image_roll.analysis.subject import SUBJECT_SHARPNESS
from image_roll.catalogue.analysis_models import ShotRanking, SignalValue, Suggestion
from image_roll.errors import ImageRollError

DEFAULTS: dict[str, Any] = {
    "weights": {
        "sharpness": 0.8,
        "exposure": 0.2,
        "subject_sharpness": 2.4,
        "closed_eyes": 0.1,
        "placement": 0.2,
        "subject_size": 0.0,
        "subject_prominence": 0.2,
        "depth": 0.1,
        "aesthetic": 0.1,
    },
    "blur_floor": 0.05,
    "burst_gap_seconds": 2.0,
    "similar_distance": 8,
    "look_alike_similarity": 0.951,
}


#: A scale on which :func:`value_at` turns a relative sharpness back into a variance, so a test
#: can state the sharpness a frame counts with. Roll scales are tested in their own section.
SCALE = SharpnessScale(low=300.0, high=310.0)


def value_at(relative: float) -> float:
    """The variance whose relative score on :data:`SCALE` is ``relative``, to 12 places."""
    clipped = min(max(relative, 1e-12), 1.0 - 1e-12)
    slope = (1.0 - 2.0 * TAIL) / (SCALE.high - SCALE.low)
    if clipped < TAIL:
        position = SCALE.low - TAIL / slope * math.log(TAIL / clipped)
    elif clipped > 1.0 - TAIL:
        position = SCALE.high + TAIL / slope * math.log(TAIL / (1.0 - clipped))
    else:
        position = SCALE.low + (clipped - TAIL) / slope
    return math.expm1(position)


def on(scale: SharpnessScale) -> RollScales:
    """Scales for a roll of frames with no subject reading: ``scale`` for the whole frame."""
    return RollScales(sharpness=scale, subject=sharpness_scale([]))


def rank(candidates: list[Candidate], tuning: Tuning) -> list[ShotRanking]:
    return rank_group(candidates, tuning, on(SCALE))


def candidate(
    shot_id: int,
    sharpness: float | None = 0.9,
    exposure: float | None = 1.0,
    *,
    digest: str | None = None,
) -> Candidate:
    signals: list[SignalValue] = []
    if sharpness is not None:
        # The same number counts toward the score (on SCALE) and meets the blur floor.
        signals.append(SignalValue("sharpness", value=value_at(sharpness), score=sharpness))
    if exposure is not None:
        signals.append(SignalValue("exposure", value=1 - exposure, score=exposure))
    return Candidate(
        shot_id=shot_id,
        signals=tuple(signals),
        proxy_digest=digest if digest is not None else (f"digest-{shot_id}" if signals else None),
    )


def tuning(**changes: Any) -> Tuning:
    values = {**DEFAULTS, **changes}
    return Tuning(
        weights=values["weights"],
        blur_floor=values["blur_floor"],
        burst_gap_seconds=values["burst_gap_seconds"],
        similar_distance=values["similar_distance"],
        look_alike_similarity=values["look_alike_similarity"],
    )


def by_shot(rankings: list[ShotRanking]) -> dict[int, ShotRanking]:
    return {ranking.shot_id: ranking for ranking in rankings}


# --- the tuning file -----------------------------------------------------------------------


def test_the_defaults() -> None:
    assert default_tuning() == tuning()


def test_look_alikes_merge_at_the_cosine_john_marked() -> None:
    # At 0.951, 43 of the 44 merges John marked were right (docs/analysis.md §3).
    assert default_tuning().look_alike_similarity == 0.951


def test_a_missing_file_is_written_with_the_defaults(tmp_path: Path) -> None:
    path = tmp_path / "10_cull" / "weights.json"

    loaded = load_tuning(path)

    assert loaded == default_tuning()
    assert json.loads(path.read_text(encoding="utf-8")) == DEFAULTS
    assert [entry.name for entry in path.parent.iterdir()] == ["weights.json"]


def test_an_existing_file_is_read_and_left_alone(tmp_path: Path) -> None:
    path = tmp_path / "weights.json"
    text = json.dumps(
        {
            "weights": {"sharpness": 1, "exposure": 3.5},
            "blur_floor": 0.2,
            "burst_gap_seconds": 5,
            "similar_distance": 0,
            "look_alike_similarity": 1,
        }
    )
    path.write_text(text, encoding="utf-8")

    loaded = load_tuning(path)

    assert loaded == tuning(
        weights={**DEFAULTS["weights"], "sharpness": 1.0, "exposure": 3.5},
        blur_floor=0.2,
        burst_gap_seconds=5.0,
        similar_distance=0,
        look_alike_similarity=1.0,
    )
    assert isinstance(loaded.look_alike_similarity, float)
    assert path.read_text(encoding="utf-8") == text


def test_a_key_left_out_keeps_its_default(tmp_path: Path) -> None:
    path = tmp_path / "weights.json"
    path.write_text('{"weights": {"exposure": 0.5}}', encoding="utf-8")

    loaded = load_tuning(path)

    assert loaded == tuning(weights={**DEFAULTS["weights"], "exposure": 0.5})


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("{not json", "JSON"),
        ("[1, 2]", "object"),
        ('{"weights": [0.8, 0.2]}', "weights"),
        ('{"weights": {"sharpness": -1}}', "sharpness"),
        ('{"weights": {"sharpness": "high"}}', "sharpness"),
        ('{"weights": {"sharpness": true}}', "sharpness"),
        ('{"weights": {"sharpness": NaN}}', "sharpness"),
        ('{"weights": {"sharpness": Infinity}}', "sharpness"),
        ('{"weights": {"sharpnes": 1}}', "sharpnes"),
        ('{"blur_floor": 1.5}', "blur_floor"),
        ('{"blur_floor": -0.1}', "blur_floor"),
        ('{"blur_floor": null}', "blur_floor"),
        ('{"burst_gap_seconds": -2}', "burst_gap_seconds"),
        ('{"burst_gap_seconds": "2s"}', "burst_gap_seconds"),
        ('{"similar_distance": 6.5}', "similar_distance"),
        ('{"similar_distance": 65}', "similar_distance"),
        ('{"similar_distance": -1}', "similar_distance"),
        ('{"similar_distance": true}', "similar_distance"),
        ('{"look_alike_similarity": 1.01}', "look_alike_similarity"),
        ('{"look_alike_similarity": -0.1}', "look_alike_similarity"),
        ('{"look_alike_similarity": "0.95"}', "look_alike_similarity"),
        ('{"look_alike_similarity": true}', "look_alike_similarity"),
        ('{"look_alike_similarity": null}', "look_alike_similarity"),
        ('{"look_alike_similarity": NaN}', "look_alike_similarity"),
        ('{"blurfloor": 0.1}', "blurfloor"),
    ],
)
def test_a_malformed_file_is_refused_with_what_is_wrong_and_what_to_do(
    tmp_path: Path, text: str, names: str
) -> None:
    path = tmp_path / "weights.json"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(TuningFileError) as caught:
        load_tuning(path)

    assert isinstance(caught.value, ImageRollError)
    assert str(path) in caught.value.message
    assert names in caught.value.message
    assert caught.value.hint is not None
    assert "delete" in caught.value.hint.lower()
    assert path.read_text(encoding="utf-8") == text  # never overwritten


def test_an_unknown_signal_name_lists_the_known_ones(tmp_path: Path) -> None:
    path = tmp_path / "weights.json"
    path.write_text('{"weights": {"sharpnes": 1}}', encoding="utf-8")

    with pytest.raises(TuningFileError) as caught:
        load_tuning(path)

    assert "sharpness, exposure" in caught.value.message


def test_an_unreadable_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "weights.json"
    path.mkdir()

    with pytest.raises(TuningFileError) as caught:
        load_tuning(path)

    assert str(path) in caught.value.message


def test_a_file_that_cannot_be_created_is_refused(tmp_path: Path) -> None:
    blocker = tmp_path / "10_cull"
    blocker.write_text("a file where the folder belongs")

    with pytest.raises(TuningFileError) as caught:
        load_tuning(blocker / "weights.json")

    assert str(blocker / "weights.json") in caught.value.message
    assert caught.value.hint is not None


def test_save_then_load_round_trips_and_leaves_no_temporary_file(tmp_path: Path) -> None:
    path = tmp_path / "weights.json"
    changed = tuning(
        weights={
            "sharpness": 0.1,
            "exposure": 0.9,
            "subject_sharpness": 0.5,
            "closed_eyes": 0.3,
            "placement": 0.4,
            "subject_size": 0.6,
            "subject_prominence": 0.8,
            "depth": 0.9,
            "aesthetic": 0.7,
        },
        blur_floor=0.0,
        similar_distance=12,
        look_alike_similarity=0.9,
    )

    save_tuning(path, changed)

    assert load_tuning(path) == changed
    assert [entry.name for entry in tmp_path.iterdir()] == ["weights.json"]


def test_save_replaces_an_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "weights.json"
    load_tuning(path)

    save_tuning(path, tuning(blur_floor=0.3))

    assert load_tuning(path).blur_floor == 0.3


def test_save_refuses_an_unusable_tuning_and_keeps_the_file(tmp_path: Path) -> None:
    path = tmp_path / "weights.json"
    load_tuning(path)
    before = path.read_text(encoding="utf-8")

    with pytest.raises(TuningFileError) as caught:
        save_tuning(path, tuning(weights={"sharpness": -3.0, "exposure": 0.2}))

    assert "sharpness" in caught.value.message
    assert path.read_text(encoding="utf-8") == before


# --- the score -----------------------------------------------------------------------------


def test_the_score_is_the_weighted_mean_of_the_signal_scores_out_of_100() -> None:
    (ranking,) = rank([candidate(1, sharpness=0.5, exposure=1.0)], tuning())

    assert ranking.score == pytest.approx(100 * (0.8 * 0.5 + 0.2 * 1.0))
    assert ranking.rank == 1


def test_weights_need_not_add_up_to_one() -> None:
    (ranking,) = rank(
        [candidate(1, sharpness=0.5, exposure=1.0)],
        tuning(weights={"sharpness": 8, "exposure": 2}),
    )

    assert ranking.score == pytest.approx(60.0)


def test_the_score_is_rounded_to_two_places_and_stays_within_0_and_100() -> None:
    rankings = rank(
        [candidate(1, 1 / 3, 1 / 3), candidate(2, 1.0, 1.0), candidate(3, 0.0, 0.0)],
        tuning(blur_floor=0.0),
    )

    assert [ranking.score for ranking in rankings] == [33.33, 100.0, 0.0]


def test_with_every_weight_at_zero_the_scores_are_zero_and_capture_order_ranks() -> None:
    rankings = rank(
        [candidate(1, 0.2), candidate(2, 0.9), candidate(3, 0.5)],
        tuning(weights={"sharpness": 0, "exposure": 0}),
    )

    assert [(r.shot_id, r.rank, r.score) for r in rankings] == [
        (1, 1, 0.0),
        (2, 2, 0.0),
        (3, 3, 0.0),
    ]
    assert rankings[0].suggestion is Suggestion.PICK


def test_a_stored_signal_the_tuning_does_not_name_has_no_weight() -> None:
    odd = Candidate(
        shot_id=1,
        signals=(SignalValue("sharpness", value_at(0.5), 0.5), SignalValue("retired", 1.0, 1.0)),
        proxy_digest="a",
    )

    (ranking,) = rank([odd], tuning(weights={"sharpness": 1.0}))

    assert ranking.score == 50.0


# --- ranking -------------------------------------------------------------------------------


def test_the_best_score_ranks_first_and_results_keep_the_input_order() -> None:
    rankings = rank([candidate(1, 0.3), candidate(2, 0.9), candidate(3, 0.6)], tuning())

    assert [ranking.shot_id for ranking in rankings] == [1, 2, 3]
    assert [ranking.rank for ranking in rankings] == [3, 1, 2]


def test_capture_order_breaks_a_tie() -> None:
    rankings = rank([candidate(1, 0.6), candidate(2, 0.9), candidate(3, 0.6)], tuning())

    assert [ranking.rank for ranking in rankings] == [2, 1, 3]


def test_changing_a_weight_changes_the_order() -> None:
    sharp_but_clipped = candidate(1, sharpness=0.95, exposure=0.1)
    softer_and_clean = candidate(2, sharpness=0.6, exposure=1.0)

    by_sharpness = by_shot(rank([sharp_but_clipped, softer_and_clean], tuning()))
    by_exposure = by_shot(
        rank(
            [sharp_but_clipped, softer_and_clean],
            tuning(weights={"sharpness": 0.1, "exposure": 0.9}),
        )
    )

    assert (by_sharpness[1].rank, by_sharpness[2].rank) == (1, 2)
    assert (by_exposure[1].rank, by_exposure[2].rank) == (2, 1)
    assert by_sharpness[1].suggestion is Suggestion.PICK
    assert by_exposure[2].suggestion is Suggestion.PICK


def test_a_shot_with_no_preview_has_no_score_no_rank_and_no_suggestion() -> None:
    rankings = by_shot(
        rank([candidate(1, None, None), candidate(2, 0.4), candidate(3, 0.8)], tuning())
    )

    assert rankings[1] == ShotRanking(shot_id=1)
    assert (rankings[1].rank, rankings[1].score, rankings[1].suggestion) == (
        None,
        None,
        Suggestion.NONE,
    )
    assert (rankings[3].rank, rankings[2].rank) == (1, 2)


# --- suggestions ---------------------------------------------------------------------------


def test_the_top_frame_is_the_only_pick() -> None:
    rankings = rank([candidate(1, 0.3), candidate(2, 0.9), candidate(3, 0.6)], tuning())

    assert [ranking.suggestion for ranking in rankings] == [
        Suggestion.NONE,
        Suggestion.PICK,
        Suggestion.NONE,
    ]
    assert all(ranking.suggestion_reason is None for ranking in rankings)


def test_a_group_of_one_normal_frame_picks_it() -> None:
    (ranking,) = rank([candidate(7, 0.5)], tuning())

    assert ranking == ShotRanking(shot_id=7, rank=1, score=60.0, suggestion=Suggestion.PICK)


def test_a_frame_below_the_blur_floor_is_a_suggested_skip() -> None:
    rankings = by_shot(rank([candidate(1, 0.04), candidate(2, 0.05), candidate(3, 0.9)], tuning()))

    assert (rankings[1].suggestion, rankings[1].suggestion_reason) == (
        Suggestion.REJECT,
        REASON_BLURRY,
    )
    assert rankings[2].suggestion is Suggestion.NONE  # at the floor, not below it
    assert rankings[3].suggestion is Suggestion.PICK
    assert rankings[1].rank == 3  # still ranked and scored
    assert rankings[1].score is not None
    assert REASON_BLURRY == "Blurry"


def test_the_blur_floor_comes_from_the_tuning() -> None:
    members = [candidate(1, 0.3), candidate(2, 0.9)]

    strict = by_shot(rank(members, tuning(blur_floor=0.5)))
    off = by_shot(rank([candidate(1, 0.0), candidate(2, 0.9)], tuning(blur_floor=0.0)))

    assert strict[1].suggestion is Suggestion.REJECT
    assert off[1].suggestion is Suggestion.NONE


def test_exposure_alone_never_suggests_a_skip() -> None:
    (ranking,) = rank([candidate(1, sharpness=0.9, exposure=0.0)], tuning())

    assert ranking.suggestion is Suggestion.PICK


def test_a_frame_identical_to_a_better_ranked_one_is_a_suggested_skip() -> None:
    rankings = by_shot(
        rank(
            [
                candidate(1, 0.7, digest="same"),
                candidate(2, 0.9, digest="other"),
                candidate(3, 0.7, digest="same"),
            ],
            tuning(),
        )
    )

    assert rankings[2].suggestion is Suggestion.PICK
    assert rankings[1].suggestion is Suggestion.NONE  # the first of the identical pair stays
    assert (rankings[3].suggestion, rankings[3].suggestion_reason) == (
        Suggestion.REJECT,
        REASON_DUPLICATE,
    )
    assert REASON_DUPLICATE == "Exact duplicate"


def test_a_blurred_duplicate_is_reported_as_blurred() -> None:
    rankings = by_shot(
        rank([candidate(1, 0.01, digest="same"), candidate(2, 0.01, digest="same")], tuning())
    )

    assert [rankings[i].suggestion_reason for i in (1, 2)] == [REASON_BLURRY, REASON_BLURRY]


def test_when_the_top_frame_is_a_suggested_skip_the_next_one_is_the_pick() -> None:
    # Sharp but below a strict floor on purpose: the pick passes over a suggested skip.
    rankings = by_shot(
        rank(
            [candidate(1, 0.4, exposure=1.0), candidate(2, 0.6, exposure=0.0)],
            tuning(weights={"sharpness": 0.0, "exposure": 1.0}, blur_floor=0.5),
        )
    )

    assert (rankings[1].rank, rankings[1].suggestion) == (1, Suggestion.REJECT)
    assert (rankings[2].rank, rankings[2].suggestion) == (2, Suggestion.PICK)


def eyes(*blinks: float) -> SignalValue:
    """The closed-eyes reading of a frame whose judged faces have these blink scores."""
    level = HeadPose(0.0, 0.0, 0.0)
    faces = [Face((0.0, 0.0, 300.0, 400.0), blink, 0.0, level) for blink in blinks]
    reading = read_eyes(faces)
    assert reading is not None
    return reading.named("closed_eyes")


def with_eyes(base: Candidate, *blinks: float) -> Candidate:
    return replace(base, signals=(*base.signals, eyes(*blinks)))


def test_a_frame_with_eyes_closed_is_a_suggested_skip_with_the_reason() -> None:
    rankings = by_shot(
        rank(
            [
                with_eyes(candidate(1, 0.95), 0.9),  # the sharpest, but the eyes are shut
                with_eyes(candidate(2, 0.8), 0.1),
                with_eyes(candidate(3, 0.7), 0.1, 0.6, 0.7, 0.2, 0.3),
            ],
            tuning(),
        )
    )

    assert (rankings[1].suggestion, rankings[1].suggestion_reason) == (
        Suggestion.REJECT,
        "Eyes closed",
    )
    assert rankings[2].suggestion is Suggestion.PICK
    assert (rankings[3].suggestion, rankings[3].suggestion_reason) == (
        Suggestion.REJECT,
        "Eyes closed (2 of 5 faces)",
    )
    assert rankings[1].score is not None and rankings[1].rank is not None  # still ranked


def test_open_eyes_and_no_judged_face_suggest_nothing() -> None:
    rankings = rank([with_eyes(candidate(1, 0.9), 0.49), candidate(2, 0.8)], tuning())

    assert [ranking.suggestion for ranking in rankings] == [Suggestion.PICK, Suggestion.NONE]


def test_blurry_comes_before_eyes_closed_and_eyes_closed_before_a_duplicate() -> None:
    rankings = by_shot(
        rank(
            [
                with_eyes(candidate(1, 0.01), 0.9),
                candidate(2, 0.9, digest="same"),
                with_eyes(candidate(3, 0.9, digest="same"), 0.9),
            ],
            tuning(),
        )
    )

    assert rankings[1].suggestion_reason == REASON_BLURRY
    assert rankings[3].suggestion_reason == "Eyes closed"


def test_the_closed_eyes_weight_moves_open_eyes_up() -> None:
    members = [with_eyes(candidate(1, 0.8), 0.45), with_eyes(candidate(2, 0.8), 0.05)]

    rankings = by_shot(rank(members, tuning(weights={"sharpness": 0.8, "closed_eyes": 0.1})))
    unweighted = by_shot(rank(members, tuning(weights={"sharpness": 0.8, "closed_eyes": 0.0})))

    assert (rankings[2].rank, rankings[1].rank) == (1, 2)
    assert unweighted[1].score == unweighted[2].score


def test_a_group_with_nothing_worth_picking_has_no_pick() -> None:
    rankings = rank([candidate(1, 0.01), candidate(2, None, None), candidate(3, 0.02)], tuning())

    assert Suggestion.PICK not in {ranking.suggestion for ranking in rankings}


def test_ranking_no_shots_gives_nothing() -> None:
    assert rank([], tuning()) == []


# --- one word for one measurement: Blurry below the floor, Soft up to the soft threshold -------


def shown(sharpness: float, floor: float = 0.05) -> tuple[str, ...]:
    """The reasons a shot shows for one sharpness score, through ranking and display."""
    reading = SignalValue(
        "sharpness",
        value=value_at(sharpness),
        score=sharpness,
        reasons=(REASON_SOFT,) if sharpness < Sharpness.SOFT_BELOW else (),
    )
    (ranking,) = rank([Candidate(1, (reading,), "digest-1")], tuning(blur_floor=floor))
    reasons = displayed_reasons(reading.reasons, ranking.suggestion_reason)
    if ranking.suggestion is Suggestion.REJECT and ranking.suggestion_reason:
        reasons = (*reasons, ranking.suggestion_reason)
    return reasons


def test_a_blurry_shot_reads_blurry_only() -> None:
    assert shown(0.03) == ("Blurry",)


def test_a_soft_shot_reads_soft_only() -> None:
    assert shown(0.07) == ("Soft",)


def test_a_sharp_shot_reads_neither() -> None:
    assert shown(0.5) == ()


def test_the_boundaries_have_one_answer_each() -> None:
    assert shown(0.05) == ("Soft",)  # at the blur floor: soft, not blurry
    assert shown(0.15) == ()  # at the soft threshold: neither


def test_the_tuned_blur_floor_moves_the_blurry_soft_boundary() -> None:
    assert shown(0.07, floor=0.1) == ("Blurry",)
    assert shown(0.07, floor=0.02) == ("Soft",)
    assert shown(0.03, floor=0.0) == ("Soft",)


def test_only_a_blurry_ranking_hides_the_soft_reason() -> None:
    assert displayed_reasons(("Soft", "Highlights clipped"), REASON_BLURRY) == (
        "Highlights clipped",
    )
    assert displayed_reasons(("Soft",), REASON_DUPLICATE) == ("Soft",)
    assert displayed_reasons(("Soft",), None) == ("Soft",)


# --- the roll's sharpness scale (ADR-0025) -------------------------------------------------


def roll_of(values: list[float]) -> list[Candidate]:
    """One candidate per variance, with the absolute score the signal would store."""
    return [
        Candidate(
            shot_id=index,
            signals=(SignalValue("sharpness", value, value / (value + Sharpness.HALF)),),
            proxy_digest=f"digest-{index}",
        )
        for index, value in enumerate(values, start=1)
    ]


def spread_roll() -> list[float]:
    """A roll shaped like the first real one: 936 frames, median 600, from about 40 to 6400."""
    generator = np.random.default_rng(1)
    return [float(v) for v in np.exp(generator.normal(math.log(600.0), 0.79, 936))]


def test_the_middle_of_the_roll_is_a_straight_line_in_log_variance() -> None:
    values = spread_roll()
    scale = sharpness_scale(roll_of(values))

    low, high = np.percentile([math.log1p(value) for value in values], (5, 95))
    assert [scale.low, scale.high] == pytest.approx([low, high])
    assert scale.relative(math.expm1(low)) == pytest.approx(TAIL)
    assert scale.relative(math.expm1(high)) == pytest.approx(1.0 - TAIL)
    # 10% more detail counts the same at any point of the line (to within the "1 +" of ln(1 + v)).
    steps = [scale.relative(v * 1.1) - scale.relative(v) for v in (250.0, 600.0, 1500.0)]
    assert steps == pytest.approx([steps[0]] * 3, rel=0.01)
    relative = sorted(scale.relative(value) for value in values)
    assert relative == [scale.relative(value) for value in sorted(values)]
    assert all(0.0 < score < 1.0 for score in relative)


def test_a_burst_is_further_apart_than_on_the_absolute_curve() -> None:
    # The first real roll's complaint: near its median, 10% more detail moved the absolute
    # score by about a hundredth, and among its sharpest frames by less.
    scale = sharpness_scale(roll_of(spread_roll()))

    def gaps(variance: float) -> tuple[float, float]:
        sharper = variance * 1.1
        absolute = sharper / (sharper + 100.0) - variance / (variance + 100.0)
        return scale.relative(sharper) - scale.relative(variance), absolute

    for variance, at_least in ((600.0, 2.0), (1200.0, 3.5), (2400.0, 4.0)):
        relative, absolute = gaps(variance)
        assert relative > at_least * absolute, variance


def test_frames_beyond_the_percentiles_keep_their_order_and_the_curve_has_no_kink() -> None:
    scale = sharpness_scale(roll_of(spread_roll()))
    top, bottom = math.expm1(scale.high), math.expm1(scale.low)

    assert scale.relative(top * 2) < scale.relative(top * 4) < scale.relative(1e9) < 1.0
    assert 0.0 < scale.relative(bottom / 4) < scale.relative(bottom / 2) < scale.relative(bottom)
    slope = (1.0 - 2.0 * TAIL) / (scale.high - scale.low)
    for edge in (scale.low, scale.high):
        step = 1e-6
        assert (
            scale.relative(math.expm1(edge + step)) - scale.relative(math.expm1(edge - step))
        ) / (2 * step) == pytest.approx(slope, rel=1e-3)


def test_one_outlier_hardly_moves_the_scale() -> None:
    values = spread_roll()
    plain = sharpness_scale(roll_of(values))
    with_outlier = sharpness_scale(roll_of([*values, 1e9, 0.0]))

    assert with_outlier.low == pytest.approx(plain.low, abs=0.01)
    assert with_outlier.high == pytest.approx(plain.high, abs=0.01)


def test_a_burst_ranks_on_the_scale_of_its_roll() -> None:
    burst = roll_of([600.0, 660.0, 630.0])
    scale = sharpness_scale([*roll_of(spread_roll()), *burst])

    rankings = rank_group(burst, tuning(), on(scale))

    assert [ranking.rank for ranking in rankings] == [3, 1, 2]
    scores = [ranking.score or 0.0 for ranking in rankings]
    assert max(scores) - min(scores) > 1.5  # points out of 100, from 10% more detail


def test_equal_variances_tie_and_capture_order_breaks_the_tie() -> None:
    burst = roll_of([600.0, 600.0, 900.0])
    scale = sharpness_scale([*roll_of(spread_roll()), *burst])

    rankings = rank_group(burst, tuning(), on(scale))

    assert rankings[0].score == rankings[1].score
    assert [ranking.rank for ranking in rankings] == [2, 3, 1]


def test_a_roll_of_one_shot_scores_its_sharpness_at_half() -> None:
    (only,) = roll_of([600.0])

    scale = sharpness_scale([only])
    (ranking,) = rank_group([only], tuning(weights={"sharpness": 1.0, "exposure": 0.0}), on(scale))

    assert scale.high - scale.low == pytest.approx(math.log(4.0))
    assert scale.relative(600.0) == pytest.approx(0.5)
    assert (ranking.score, ranking.suggestion) == (50.0, Suggestion.PICK)


def test_a_roll_of_identical_frames_is_not_stretched() -> None:
    roll = roll_of([600.0] * 6)
    scale = sharpness_scale(roll)

    rankings = rank_group(roll, tuning(), on(scale))

    assert scale.relative(600.0) == pytest.approx(0.5)
    assert len({ranking.score for ranking in rankings}) == 1
    assert [ranking.rank for ranking in rankings] == [1, 2, 3, 4, 5, 6]
    # The narrowest spread is a factor of 4 about the middle: twice the variance is its top.
    assert scale.relative(1200.0) == pytest.approx(1.0 - TAIL, abs=0.001)


def test_a_narrow_roll_is_spread_over_at_least_a_factor_of_four() -> None:
    scale = sharpness_scale(roll_of([600.0, 610.0, 620.0, 630.0]))

    assert scale.high - scale.low == pytest.approx(math.log(4.0))
    assert scale.relative(630.0) - scale.relative(600.0) < 0.05


def test_a_roll_with_no_sharpness_reading_still_has_a_scale() -> None:
    scale = sharpness_scale([candidate(1, None, 1.0)])

    assert scale.relative(0.0) == pytest.approx(0.5)
    assert sharpness_scale([]) == scale


def test_a_roll_blurred_throughout_still_reads_blurry_and_soft() -> None:
    # Every frame is blurred, so the roll's own scale spreads them from near 0 to near 1.
    # The flags read the absolute score, which no roll moves.
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 10.0, 12.0, 15.0]
    roll = roll_of(values)
    scale = sharpness_scale(roll)

    rankings = by_shot(rank_group(roll, tuning(), on(scale)))

    assert scale.relative(15.0) > 1.0 - TAIL
    for index in range(1, 6):
        assert rankings[index].suggestion_reason == REASON_BLURRY, values[index - 1]
    for index in (6, 7, 8):
        assert rankings[index].suggestion is not Suggestion.REJECT
        # From the floor up to 0.15 the signal stored "Soft", which no roll moves either.
        assert DEFAULTS["blur_floor"] <= roll[index - 1].signals[0].score < Sharpness.SOFT_BELOW
    assert Suggestion.PICK in {ranking.suggestion for ranking in rankings.values()}


def test_the_first_real_roll_has_no_blurry_and_no_soft_frame() -> None:
    # Its lowest variance was 41, and John found no skipped frame really blurred.
    assert 41.0 / (41.0 + Sharpness.HALF) > Sharpness.SOFT_BELOW > DEFAULTS["blur_floor"]
    roll = roll_of([41.0, *spread_roll()])

    rankings = rank_group(roll, tuning(), on(sharpness_scale(roll)))

    assert all(ranking.suggestion is not Suggestion.REJECT for ranking in rankings)


def test_the_sharpness_weight_applies_to_the_relative_score_and_exposure_to_its_own() -> None:
    scale = sharpness_scale(roll_of(spread_roll()))
    reading = Candidate(
        1,
        (
            SignalValue("sharpness", 2000.0, 2000.0 / 2100.0),
            SignalValue("exposure", 0.1, 0.8),
        ),
        "a",
    )

    (ranking,) = rank_group([reading], tuning(), on(scale))

    assert ranking.score == pytest.approx(
        round(100 * (0.8 * scale.relative(2000.0) + 0.2 * 0.8), 2)
    )


# --- subject sharpness -----------------------------------------------------------------------


def subject(value: float) -> SignalValue:
    """The subject-sharpness reading of a subject with this Laplacian variance."""
    reading = read_subject_value(value)
    return reading.named(SUBJECT_SHARPNESS)


def read_subject_value(value: float) -> Reading:
    score = value / (value + Sharpness.HALF)
    return Reading(value, score, (REASON_SOFT,) if score < Sharpness.SOFT_BELOW else ())


def whole(value: float) -> SignalValue:
    return SignalValue(SHARPNESS, value, value / (value + Sharpness.HALF))


def shot(shot_id: int, whole_value: float, subject_value: float | None) -> Candidate:
    """A frame with this whole-frame variance, perfect exposure and, unless ``None``, a subject."""
    signals = [whole(whole_value), SignalValue("exposure", 0.0, 1.0)]
    if subject_value is not None:
        signals.append(subject(subject_value))
    return Candidate(shot_id, tuple(signals), f"digest-{shot_id}")


def roll_with_subjects() -> list[Candidate]:
    """The spread roll, each frame with a subject four times as sharp as its whole frame."""
    return [shot(1000 + index, value, 4.0 * value) for index, value in enumerate(spread_roll())]


def test_each_sharpness_ranks_on_a_scale_of_its_own_values() -> None:
    roll = roll_with_subjects()

    scales = roll_scales(roll)

    assert scales.sharpness == sharpness_scale(roll)
    assert scales.subject == sharpness_scale(roll, SUBJECT_SHARPNESS)
    logs = [math.log1p(4.0 * value) for value in spread_roll()]
    assert [scales.subject.low, scales.subject.high] == pytest.approx(np.percentile(logs, (5, 95)))
    assert scales.subject.relative(4.0 * 600.0) == pytest.approx(
        scales.sharpness.relative(600.0), abs=0.001
    )


def test_a_roll_with_no_subject_still_has_a_subject_scale() -> None:
    roll = roll_of(spread_roll())

    scales = roll_scales(roll)

    assert scales.subject == sharpness_scale([])
    assert scales.sharpness == sharpness_scale(roll)


def test_the_frame_with_the_sharper_subject_is_the_pick() -> None:
    # "background" is the sharper frame over all, "subject" has the sharper subject: the
    # shallow depth of field of the measured roll, where John marked the subject's frame better.
    group = [shot(1, 900.0, 600.0), shot(2, 500.0, 1500.0)]
    scales = roll_scales([*roll_with_subjects(), *group])

    rankings = by_shot(rank_group(group, default_tuning(), scales))
    without = by_shot(
        rank_group(
            group, replace(default_tuning(), weights={SHARPNESS: 0.8, "exposure": 0.2}), scales
        )
    )

    assert (rankings[2].rank, rankings[2].suggestion) == (1, Suggestion.PICK)
    assert (without[1].rank, without[1].suggestion) == (1, Suggestion.PICK)


def test_the_subject_counts_on_its_roll_scale_with_its_weight() -> None:
    scales = roll_scales(roll_with_subjects())
    weights = {SHARPNESS: 0.5, "exposure": 0.2, SUBJECT_SHARPNESS: 1.5}

    (ranking,) = rank_group([shot(1, 900.0, 2000.0)], tuning(weights=weights), scales)

    expected = (
        0.5 * scales.sharpness.relative(900.0) + 0.2 * 1.0 + 1.5 * scales.subject.relative(2000.0)
    ) / 2.2
    assert ranking.score == pytest.approx(round(100 * expected, 2))


def test_a_frame_with_no_subject_ranks_on_its_other_signals() -> None:
    scales = roll_scales(roll_with_subjects())

    (ranking,) = rank_group([shot(1, 900.0, None)], default_tuning(), scales)

    weights = default_tuning().weights
    expected = (weights[SHARPNESS] * scales.sharpness.relative(900.0) + weights["exposure"]) / (
        weights[SHARPNESS] + weights["exposure"]
    )
    assert ranking.score == pytest.approx(round(100 * expected, 2))


def test_a_soft_subject_before_a_sharp_background_is_blurry() -> None:
    (ranking,) = rank_group([shot(1, 900.0, 2.0)], tuning(), roll_scales([]))

    assert (ranking.suggestion, ranking.suggestion_reason) == (Suggestion.REJECT, REASON_BLURRY)


def test_a_sharp_subject_before_a_blurred_background_is_not_blurry() -> None:
    (ranking,) = rank_group([shot(1, 2.0, 900.0)], tuning(), roll_scales([]))

    assert (ranking.suggestion, ranking.suggestion_reason) == (Suggestion.PICK, None)


def test_with_no_subject_blurry_reads_the_whole_frame() -> None:
    (ranking,) = rank_group([shot(1, 2.0, None)], tuning(), roll_scales([]))

    assert (ranking.suggestion, ranking.suggestion_reason) == (Suggestion.REJECT, REASON_BLURRY)
