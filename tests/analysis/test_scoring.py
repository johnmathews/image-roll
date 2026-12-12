"""Scoring: the tuning file, the weighted score, ranking and suggestions."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from image_roll.analysis.errors import TuningFileError
from image_roll.analysis.scoring import (
    REASON_BLURRY,
    REASON_DUPLICATE,
    Candidate,
    Tuning,
    default_tuning,
    displayed_reasons,
    load_tuning,
    rank_group,
    save_tuning,
)
from image_roll.analysis.signals import REASON_SOFT, Sharpness
from image_roll.catalogue.analysis_models import ShotRanking, SignalValue, Suggestion
from image_roll.errors import ImageRollError

DEFAULTS: dict[str, Any] = {
    "weights": {"sharpness": 0.8, "exposure": 0.2},
    "blur_floor": 0.05,
    "burst_gap_seconds": 2.0,
    "similar_distance": 8,
}


def candidate(
    shot_id: int,
    sharpness: float | None = 0.9,
    exposure: float | None = 1.0,
    *,
    digest: str | None = None,
) -> Candidate:
    signals: list[SignalValue] = []
    if sharpness is not None:
        signals.append(SignalValue("sharpness", value=sharpness * 1000, score=sharpness))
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
    )


def by_shot(rankings: list[ShotRanking]) -> dict[int, ShotRanking]:
    return {ranking.shot_id: ranking for ranking in rankings}


# --- the tuning file -----------------------------------------------------------------------


def test_the_defaults() -> None:
    assert default_tuning() == tuning()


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
        }
    )
    path.write_text(text, encoding="utf-8")

    loaded = load_tuning(path)

    assert loaded == tuning(
        weights={"sharpness": 1.0, "exposure": 3.5},
        blur_floor=0.2,
        burst_gap_seconds=5.0,
        similar_distance=0,
    )
    assert path.read_text(encoding="utf-8") == text


def test_a_key_left_out_keeps_its_default(tmp_path: Path) -> None:
    path = tmp_path / "weights.json"
    path.write_text('{"weights": {"exposure": 0.5}}', encoding="utf-8")

    loaded = load_tuning(path)

    assert loaded == tuning(weights={"sharpness": 0.8, "exposure": 0.5})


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
        weights={"sharpness": 0.1, "exposure": 0.9}, blur_floor=0.0, similar_distance=12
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
    (ranking,) = rank_group([candidate(1, sharpness=0.5, exposure=1.0)], tuning())

    assert ranking.score == pytest.approx(100 * (0.8 * 0.5 + 0.2 * 1.0))
    assert ranking.rank == 1


def test_weights_need_not_add_up_to_one() -> None:
    (ranking,) = rank_group(
        [candidate(1, sharpness=0.5, exposure=1.0)],
        tuning(weights={"sharpness": 8, "exposure": 2}),
    )

    assert ranking.score == pytest.approx(60.0)


def test_the_score_is_rounded_to_two_places_and_stays_within_0_and_100() -> None:
    rankings = rank_group(
        [candidate(1, 1 / 3, 1 / 3), candidate(2, 1.0, 1.0), candidate(3, 0.0, 0.0)],
        tuning(blur_floor=0.0),
    )

    assert [ranking.score for ranking in rankings] == [33.33, 100.0, 0.0]


def test_with_every_weight_at_zero_the_scores_are_zero_and_capture_order_ranks() -> None:
    rankings = rank_group(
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
        signals=(SignalValue("sharpness", 500.0, 0.5), SignalValue("retired", 1.0, 1.0)),
        proxy_digest="a",
    )

    (ranking,) = rank_group([odd], tuning(weights={"sharpness": 1.0}))

    assert ranking.score == 50.0


# --- ranking -------------------------------------------------------------------------------


def test_the_best_score_ranks_first_and_results_keep_the_input_order() -> None:
    rankings = rank_group([candidate(1, 0.3), candidate(2, 0.9), candidate(3, 0.6)], tuning())

    assert [ranking.shot_id for ranking in rankings] == [1, 2, 3]
    assert [ranking.rank for ranking in rankings] == [3, 1, 2]


def test_capture_order_breaks_a_tie() -> None:
    rankings = rank_group([candidate(1, 0.6), candidate(2, 0.9), candidate(3, 0.6)], tuning())

    assert [ranking.rank for ranking in rankings] == [2, 1, 3]


def test_changing_a_weight_changes_the_order() -> None:
    sharp_but_clipped = candidate(1, sharpness=0.95, exposure=0.1)
    softer_and_clean = candidate(2, sharpness=0.6, exposure=1.0)

    by_sharpness = by_shot(rank_group([sharp_but_clipped, softer_and_clean], tuning()))
    by_exposure = by_shot(
        rank_group(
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
        rank_group([candidate(1, None, None), candidate(2, 0.4), candidate(3, 0.8)], tuning())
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
    rankings = rank_group([candidate(1, 0.3), candidate(2, 0.9), candidate(3, 0.6)], tuning())

    assert [ranking.suggestion for ranking in rankings] == [
        Suggestion.NONE,
        Suggestion.PICK,
        Suggestion.NONE,
    ]
    assert all(ranking.suggestion_reason is None for ranking in rankings)


def test_a_group_of_one_normal_frame_picks_it() -> None:
    (ranking,) = rank_group([candidate(7, 0.5)], tuning())

    assert ranking == ShotRanking(shot_id=7, rank=1, score=60.0, suggestion=Suggestion.PICK)


def test_a_frame_below_the_blur_floor_is_a_suggested_skip() -> None:
    rankings = by_shot(
        rank_group([candidate(1, 0.04), candidate(2, 0.05), candidate(3, 0.9)], tuning())
    )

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

    strict = by_shot(rank_group(members, tuning(blur_floor=0.5)))
    off = by_shot(rank_group([candidate(1, 0.0), candidate(2, 0.9)], tuning(blur_floor=0.0)))

    assert strict[1].suggestion is Suggestion.REJECT
    assert off[1].suggestion is Suggestion.NONE


def test_exposure_alone_never_suggests_a_skip() -> None:
    (ranking,) = rank_group([candidate(1, sharpness=0.9, exposure=0.0)], tuning())

    assert ranking.suggestion is Suggestion.PICK


def test_a_frame_identical_to_a_better_ranked_one_is_a_suggested_skip() -> None:
    rankings = by_shot(
        rank_group(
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
        rank_group([candidate(1, 0.01, digest="same"), candidate(2, 0.01, digest="same")], tuning())
    )

    assert [rankings[i].suggestion_reason for i in (1, 2)] == [REASON_BLURRY, REASON_BLURRY]


def test_when_the_top_frame_is_a_suggested_skip_the_next_one_is_the_pick() -> None:
    # Sharp but below a strict floor on purpose: the pick passes over a suggested skip.
    rankings = by_shot(
        rank_group(
            [candidate(1, 0.4, exposure=1.0), candidate(2, 0.6, exposure=0.0)],
            tuning(weights={"sharpness": 0.0, "exposure": 1.0}, blur_floor=0.5),
        )
    )

    assert (rankings[1].rank, rankings[1].suggestion) == (1, Suggestion.REJECT)
    assert (rankings[2].rank, rankings[2].suggestion) == (2, Suggestion.PICK)


def test_a_group_with_nothing_worth_picking_has_no_pick() -> None:
    rankings = rank_group(
        [candidate(1, 0.01), candidate(2, None, None), candidate(3, 0.02)], tuning()
    )

    assert Suggestion.PICK not in {ranking.suggestion for ranking in rankings}


def test_ranking_no_shots_gives_nothing() -> None:
    assert rank_group([], tuning()) == []


# --- one word for one measurement: Blurry below the floor, Soft up to the soft threshold -------


def shown(sharpness: float, floor: float = 0.05) -> tuple[str, ...]:
    """The reasons a shot shows for one sharpness score, through ranking and display."""
    reading = SignalValue(
        "sharpness",
        value=sharpness * 1000,
        score=sharpness,
        reasons=(REASON_SOFT,) if sharpness < Sharpness.SOFT_BELOW else (),
    )
    (ranking,) = rank_group([Candidate(1, (reading,), "digest-1")], tuning(blur_floor=floor))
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
