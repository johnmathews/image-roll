"""Composition: the subject's placement, size and cut-off, read from the mask U²-Net makes.

Every mask here is generated: a box of subject cells on an empty frame, at the shared mask's
own 64 by 43 cells (a 3:2 frame), or U²-Net's answer faked by ``subject_fakes.MaskSession``.
"""

from __future__ import annotations

import math
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.analysis import composition
from image_roll.analysis.composition import (
    BOTTOM_EDGE_WEIGHT,
    CENTRE_NEAR,
    COMPOSITION,
    CUT_OFF,
    MIN_PLACEMENT_AREA,
    PLACEMENT,
    PLACEMENT_WEIGHT,
    REASON_CUT_OFF,
    SIZE_FULL,
    SUBJECT_SIZE,
    SUBJECT_SIZE_WEIGHT,
    THIRDS_NEAR,
    Composition,
    Edges,
    Geometry,
    Placement,
    centre_distance,
    centroid,
    cut_off_share,
    edge_shares,
    geometry,
    placement,
    read_composition,
    subject_share,
    thirds_distance,
)
from image_roll.analysis.model_passes import (
    DEFAULT_MODEL_SIGNALS,
    SignalPass,
    readings_of,
    run_signal_pass,
    signal_pass,
)
from image_roll.analysis.models import U2NET, ModelFile, OnnxSession
from image_roll.analysis.run import analyse_roll
from image_roll.analysis.scoring import (
    TUNED_SIGNALS,
    Candidate,
    default_tuning,
    displayed_reasons,
    rank_group,
    roll_scales,
)
from image_roll.analysis.signals import SHARPNESS, Reading
from image_roll.analysis.subject import MIN_SUBJECT_AREA, SUBJECT_MASK, SubjectSharpness
from image_roll.catalogue.analysis_models import SignalValue, Suggestion
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.conftest import MakeRoll, at, jpeg_shot, raw_shot, video_shot
from tests.analysis.model_fakes import FakeOpener, place
from tests.analysis.subject_fakes import Box, MaskSession, box_mask, scene

#: The shared mask of a 3:2 frame: 43 rows of 64 cells.
SHAPE = (43, 64)

#: Boxes as fractions of the frame (left, top, right, bottom), one per placement.
CENTRED: Box = (0.4, 0.4, 0.6, 0.6)
ON_A_THIRD: Box = (0.23, 0.23, 0.43, 0.43)
ELSEWHERE: Box = (0.45, 0.08, 0.55, 0.22)
CUT: Box = (0.0, 0.2, 0.15, 0.8)


def mask(box: Box | None, shape: tuple[int, int] = SHAPE, value: int = 255) -> NDArray[np.uint8]:
    """A shared mask with ``value`` in the cells of ``box`` and 0 elsewhere. ``None`` is empty."""
    cells = np.zeros(shape, np.uint8)
    if box is not None:
        rows, columns = shape
        left, top, right, bottom = box
        cells[
            round(top * rows) : round(bottom * rows), round(left * columns) : round(right * columns)
        ] = value
    return cells


def score_of(cells: NDArray[np.uint8]) -> float:
    return read_composition(cells)[PLACEMENT].score


# --- the geometry ----------------------------------------------------------------------------


def test_the_share_is_the_masks_mean_over_255() -> None:
    assert subject_share(mask(None)) == 0.0
    assert subject_share(np.full(SHAPE, 255, np.uint8)) == 1.0
    half = np.full((4, 4), 255, np.uint8)
    half[:, :2] = 0
    assert subject_share(half) == 0.5
    # A cell partly subject counts for its share.
    assert subject_share(np.full((2, 2), 51, np.uint8)) == pytest.approx(0.2)


def test_the_centroid_stands_each_cell_at_its_own_centre() -> None:
    first_column = np.zeros((4, 4), np.uint8)
    first_column[:, 0] = 255

    assert centroid(first_column) == (0.125, 0.5)
    assert centroid(np.full((3, 5), 255, np.uint8)) == pytest.approx((0.5, 0.5))
    assert centroid(mask(None)) is None


def test_the_centroid_weighs_each_cell_by_its_share_of_subject() -> None:
    cells = np.zeros((1, 4), np.uint8)
    cells[0, 0], cells[0, 3] = 255, 85  # three times as much subject on the left

    x, y = centroid(cells) or (math.nan, math.nan)

    assert x == pytest.approx((3 * 0.125 + 1 * 0.875) / 4)
    assert y == 0.5


def test_the_distances_are_in_fractions_of_the_frame() -> None:
    assert thirds_distance((1 / 3, 2 / 3)) == pytest.approx(0.0)
    assert thirds_distance((0.5, 0.5)) == pytest.approx(math.hypot(1 / 6, 1 / 6))
    assert centre_distance((0.5, 0.5)) == 0.0
    assert centre_distance((0.5, 0.2)) == pytest.approx(0.3)


def test_edge_shares_say_how_much_of_each_edge_the_subject_covers() -> None:
    cells = np.zeros((4, 8), np.uint8)
    cells[:, 0] = 255  # the whole left edge
    cells[0, :4] = 255  # half the top edge

    assert edge_shares(cells) == Edges(top=0.5, bottom=0.125, left=1.0, right=0.0)
    assert edge_shares(mask(CENTRED)) == Edges(top=0.0, bottom=0.0, left=0.0, right=0.0)


def test_cut_off_is_the_share_of_the_subjects_border_on_the_frames_edge() -> None:
    assert cut_off_share(mask(CENTRED)) == 0.0
    assert cut_off_share(mask(None)) == 0.0
    # The whole frame: its border is the frame's edge, 210 cells, of which the 62 on the bottom
    # edge alone count three quarters.
    whole = np.full(SHAPE, 255, np.uint8)
    assert cut_off_share(whole) == pytest.approx((210 - 62 * (1 - BOTTOM_EDGE_WEIGHT)) / 210)
    # A 4 by 4 box on the left edge: 12 border cells, 4 of them in the frame's first column.
    cells = np.zeros((10, 10), np.uint8)
    cells[3:7, 0:4] = 255
    assert cut_off_share(cells) == pytest.approx(4 / 12)
    assert cut_off_share(mask(CUT)) >= CUT_OFF


def test_a_border_cell_on_the_bottom_edge_alone_counts_for_less() -> None:
    # The same 4 by 4 box against the bottom edge: its 4 bottom cells count three quarters.
    bottom = np.zeros((10, 10), np.uint8)
    bottom[6:10, 3:7] = 255
    # In the bottom-left corner, the cells on the left edge count in full.
    corner = np.zeros((10, 10), np.uint8)
    corner[6:10, 0:4] = 255

    assert BOTTOM_EDGE_WEIGHT == 0.75
    assert cut_off_share(bottom) == pytest.approx(4 * BOTTOM_EDGE_WEIGHT / 12)
    assert cut_off_share(corner) == pytest.approx((4 + 3 * BOTTOM_EDGE_WEIGHT) / 12)


def test_a_subject_cropped_by_the_bottom_alone_is_framed_not_cut_off() -> None:
    # A wide subject 12 cells tall: a third of its border lies on the edge it meets.
    top = np.zeros(SHAPE, np.uint8)
    top[0:12, 22:42] = 255
    bottom = np.flipud(top)

    assert cut_off_share(top) == pytest.approx(1 / 3)
    assert placement(geometry(top)) is Placement.CUT_OFF
    # At the bottom, a person cropped at the waist, say, the same border reads under the line.
    assert cut_off_share(bottom) == pytest.approx(BOTTOM_EDGE_WEIGHT / 3)
    assert cut_off_share(bottom) < CUT_OFF
    assert placement(geometry(bottom)) is Placement.ELSEWHERE


def test_cells_under_half_subject_are_not_traced_as_its_border() -> None:
    # A faint smear down the left edge is no subject touching it.
    cells = np.zeros(SHAPE, np.uint8)
    cells[:, 0] = 100

    assert cut_off_share(cells) == 0.0
    assert edge_shares(cells).left == pytest.approx(100 / 255)


def test_geometry_gathers_every_measure() -> None:
    found = geometry(mask(CENTRED))

    assert found.area == pytest.approx(subject_share(mask(CENTRED)))
    assert found.centroid == pytest.approx((0.5, 0.5), abs=0.02)
    assert found.centre_distance == pytest.approx(0.0, abs=0.02)
    assert found.thirds_distance == pytest.approx(math.hypot(1 / 6, 1 / 6), abs=0.02)
    assert found.cut_off == 0.0
    empty = geometry(mask(None))
    assert (empty.area, empty.centroid, empty.thirds_distance, empty.centre_distance) == (
        0.0,
        None,
        None,
        None,
    )


# --- the placement ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("box", "verdict"),
    [
        (CENTRED, Placement.CENTRED),
        (ON_A_THIRD, Placement.ON_A_THIRD),
        (ELSEWHERE, Placement.ELSEWHERE),
        (CUT, Placement.CUT_OFF),
        (None, Placement.NO_SUBJECT),
    ],
)
def test_each_mask_gets_the_harness_verdict(box: Box | None, verdict: Placement) -> None:
    assert placement(geometry(mask(box))) is verdict


def test_a_subject_under_the_floor_is_no_subject() -> None:
    # One cell of 2752 is 0.04% of the frame, under even subject sharpness's 0.2% floor.
    speck = np.zeros(SHAPE, np.uint8)
    speck[21, 32] = 255
    # 14 cells are 0.5%: a subject to subject sharpness, too small to place.
    small = np.zeros(SHAPE, np.uint8)
    small[20:22, 29:36] = 255
    # 28 cells are 1.02%, just over the floor.
    placed = np.zeros(SHAPE, np.uint8)
    placed[19:23, 29:36] = 255

    assert MIN_PLACEMENT_AREA == 0.01
    assert subject_share(speck) < MIN_SUBJECT_AREA < subject_share(small) < MIN_PLACEMENT_AREA
    for cells in (speck, small):
        assert placement(geometry(cells)) is Placement.NO_SUBJECT
        assert read_composition(cells) == {}
    assert subject_share(placed) > MIN_PLACEMENT_AREA
    assert placement(geometry(placed)) is Placement.CENTRED
    assert set(read_composition(placed)) == {PLACEMENT, SUBJECT_SIZE}


@pytest.mark.parametrize(
    ("centre", "third", "verdict"),
    [
        (CENTRE_NEAR, 0.2, Placement.CENTRED),
        (CENTRE_NEAR + 0.001, 0.2, Placement.ELSEWHERE),
        (0.2, THIRDS_NEAR, Placement.ON_A_THIRD),
        (0.2, THIRDS_NEAR + 0.001, Placement.ELSEWHERE),
        # Within reach of both, centred keeps priority, even when a third is nearer.
        (0.05, 0.03, Placement.CENTRED),
        (0.07, 0.085, Placement.ON_A_THIRD),
    ],
)
def test_centred_reaches_006_and_a_third_009_and_centred_wins_a_tie(
    centre: float, third: float, verdict: Placement
) -> None:
    edges = Edges(top=0.0, bottom=0.0, left=0.0, right=0.0)
    found = Geometry(
        0.1, (0.5, 0.5), thirds_distance=third, centre_distance=centre, edges=edges, cut_off=0.0
    )

    assert (CENTRE_NEAR, THIRDS_NEAR) == (0.06, 0.09)
    assert placement(found) is verdict
    assert placement(replace(found, cut_off=CUT_OFF)) is Placement.CUT_OFF


def test_a_cut_off_subject_is_cut_off_wherever_its_centroid_is() -> None:
    # Its centroid on the centre, but running off the top and the bottom of the frame.
    cells = mask((0.3, 0.0, 0.7, 1.0))
    assert geometry(cells).centre_distance == pytest.approx(0.0, abs=0.01)

    assert geometry(cells).cut_off >= CUT_OFF
    assert placement(geometry(cells)) is Placement.CUT_OFF


def test_centred_and_thirds_score_above_elsewhere_and_cut_off_scores_lowest() -> None:
    centred, third, elsewhere, cut = (
        score_of(mask(box)) for box in (CENTRED, ON_A_THIRD, ELSEWHERE, CUT)
    )

    # A centred subject and one on a third are equally well placed: both are on a point.
    assert centred == third
    assert centred > elsewhere > cut
    assert all(0.0 <= score <= 1.0 for score in (centred, third, elsewhere, cut))


def test_subject_cut_off_is_the_reason_of_the_cut_mask_only() -> None:
    for box in (CENTRED, ON_A_THIRD, ELSEWHERE):
        readings = read_composition(mask(box))
        assert all(not reading.reasons for reading in readings.values())

    cut = read_composition(mask(CUT))

    assert cut[PLACEMENT].reasons == (REASON_CUT_OFF,) == ("Subject cut off",)
    assert cut[SUBJECT_SIZE].reasons == ()


def test_the_placement_value_is_the_distance_to_the_nearer_point() -> None:
    found = geometry(mask(ON_A_THIRD))

    reading = read_composition(mask(ON_A_THIRD))[PLACEMENT]

    assert found.thirds_distance is not None and found.centre_distance is not None
    assert reading.value == min(found.thirds_distance, found.centre_distance)
    assert reading.value <= THIRDS_NEAR


def test_the_size_reading_is_the_subjects_share_scored_up_to_full() -> None:
    small = read_composition(mask(ELSEWHERE))[SUBJECT_SIZE]
    whole = read_composition(np.full(SHAPE, 255, np.uint8))[SUBJECT_SIZE]

    assert small.value == pytest.approx(subject_share(mask(ELSEWHERE)))
    assert small.score == pytest.approx(small.value / SIZE_FULL)
    assert small.score < 1.0
    assert (whole.value, whole.score) == (1.0, 1.0)


def test_no_subject_gives_no_reading() -> None:
    assert read_composition(mask(None)) == {}


# --- never a suggested skip on its own ------------------------------------------------------


def candidate(shot_id: int, box: Box, digest: str) -> Candidate:
    """A sharp frame whose only other readings are its composition's."""
    readings = read_composition(mask(box))
    return Candidate(
        shot_id=shot_id,
        signals=(
            SignalValue(SHARPNESS, 500.0, 0.83),
            *(reading.named(name) for name, reading in readings.items()),
        ),
        proxy_digest=digest,
    )


def test_a_cut_off_subject_is_never_a_suggested_skip_by_itself() -> None:
    tuning = default_tuning()
    alone = [candidate(1, CUT, "a")]
    pair = [candidate(1, CUT, "a"), candidate(2, CUT, "b")]
    # Placement weighed above all else still only lowers the score.
    heavy = replace(tuning, weights={**tuning.weights, PLACEMENT: 100.0})

    for group, used in ((alone, tuning), (pair, tuning), (alone, heavy)):
        rankings = rank_group(group, used, roll_scales(group))
        assert all(ranking.suggestion is not Suggestion.REJECT for ranking in rankings)
        assert all(ranking.suggestion_reason is None for ranking in rankings)
        assert rankings[0].suggestion is Suggestion.PICK
    # The tile still says why the frame scores lower.
    assert displayed_reasons((REASON_CUT_OFF,), None) == (REASON_CUT_OFF,)


def test_a_well_placed_frame_outranks_a_cut_off_one_on_placement() -> None:
    group = [candidate(1, CUT, "a"), candidate(2, CENTRED, "b")]

    cut, centred = rank_group(group, default_tuning(), roll_scales(group))

    assert (centred.rank, cut.rank) == (1, 2)
    assert cut.suggestion is Suggestion.NONE


# --- the pass --------------------------------------------------------------------------------


def test_composition_is_a_signal_pass_that_reads_the_mask_and_opens_no_model() -> None:
    model: SignalPass = Composition()

    assert isinstance(model, SignalPass)
    assert signal_pass(model) is model
    assert model.name == COMPOSITION == "composition"
    assert (model.files, model.reads, model.gives) == ((), (SUBJECT_MASK,), ())
    assert [(r.name, r.default_weight) for r in model.readings] == [
        (PLACEMENT, PLACEMENT_WEIGHT),
        (SUBJECT_SIZE, SUBJECT_SIZE_WEIGHT),
    ]
    assert (PLACEMENT, SUBJECT_SIZE) == ("placement", "subject_size")


def test_it_runs_by_default_after_the_pass_that_gives_the_mask() -> None:
    passes = [signal_pass(model) for model in DEFAULT_MODEL_SIGNALS]
    names = [model.name for model in passes]

    assert names.index(COMPOSITION) > names.index(SubjectSharpness.name)
    # The run's order rule: every shared result a pass reads, a pass before it gives.
    given: set[str] = set()
    for model in passes:
        assert set(model.reads) <= given
        given.update(model.gives)


def test_the_tuning_and_the_sliders_weigh_both_readings() -> None:
    tuned = {signal.name: signal.default_weight for signal in TUNED_SIGNALS}

    assert tuned[PLACEMENT] == PLACEMENT_WEIGHT
    assert tuned[SUBJECT_SIZE] == SUBJECT_SIZE_WEIGHT
    assert COMPOSITION not in tuned
    assert [r.name for r in readings_of([Composition()])] == [PLACEMENT, SUBJECT_SIZE]
    assert default_tuning().weights[PLACEMENT] == PLACEMENT_WEIGHT


def test_every_threshold_and_weight_is_a_module_constant() -> None:
    # Tuning from G1's marks changes these and nothing else.
    for name in (
        "CENTRE_NEAR",
        "THIRDS_NEAR",
        "CUT_OFF",
        "BOTTOM_EDGE_WEIGHT",
        "MIN_PLACEMENT_AREA",
        "CELL_THRESHOLD",
        "PLACED_SCORE",
        "ELSEWHERE_SCORE",
        "CUT_OFF_SCORE",
        "SIZE_FULL",
        "PLACEMENT_WEIGHT",
        "SUBJECT_SIZE_WEIGHT",
    ):
        assert isinstance(getattr(composition, name), int | float)


def test_its_measure_reads_the_mask_and_says_nothing_without_one() -> None:
    measure = Composition().load([])

    assert measure(scene(subject=True, background=True, size=(48, 32)), {}) == {}
    readings = measure(
        scene(subject=True, background=True, size=(48, 32)), {SUBJECT_MASK: mask(CUT)}
    )
    assert readings[PLACEMENT] == Reading(
        readings[PLACEMENT].value, composition.CUT_OFF_SCORE, (REASON_CUT_OFF,)
    )


def test_a_run_of_it_alone_reads_nothing_and_opens_nothing(tmp_path: Path) -> None:
    preview = tmp_path / "a.jpg"
    scene(subject=True, background=True, size=(48, 32)).save(preview)
    opener = FakeOpener()

    results = run_signal_pass(
        Composition(), [(1, preview)], {}, directory=tmp_path, threads=1, opener=opener
    )

    assert results == {1: ()}
    assert opener.calls == []


# --- through a run ---------------------------------------------------------------------------


class MaskOpener:
    """Opens U²-Net as one :class:`MaskSession` answering ``masks`` in turn."""

    def __init__(self, *masks: NDArray[np.float32]) -> None:
        self.masks = masks

    def __call__(self, file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
        assert file == U2NET
        return MaskSession(*self.masks)


SMALL = (480, 320)


def test_a_run_stores_the_readings_and_skips_shots_with_nothing_to_read(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # Four photos a minute apart, each its own group, then one with no preview and a video.
    boxes: dict[str, Box | None] = {
        "centred": CENTRED,
        "third": ON_A_THIRD,
        "cut": CUT,
        "nothing": None,
    }
    roll = make_roll(
        "2026-12-18_composition_01",
        [
            *(
                jpeg_shot(
                    key,
                    scene(subject=True, background=True, size=SMALL, seed=10 * index + 1),
                    at(60 * index),
                )
                for index, key in enumerate(boxes)
            ),
            raw_shot("unreadable", b"not a RAW file at all" * 50, at(300)),
            video_shot("clip", at(360)),
        ],
    )
    place(settings.models_dir, U2NET)

    summary = analyse_roll(
        settings,
        catalogue,
        roll.name,
        model_signals=(SubjectSharpness(), Composition()),
        look_alikes=None,
        open_model=MaskOpener(*(box_mask(box) for box in boxes.values())),
    )

    results = {
        shot.key: catalogue.get_shot_analysis(shot.id) for shot in catalogue.list_shots(roll.id)
    }
    placed = {}
    for key in boxes:
        result = results[key]
        assert result is not None
        named = {signal.name: signal for signal in result.signals}
        placed[key] = named.get(PLACEMENT)
        # Each photo is alone in its group, sharp, and so its pick: no reading makes it a skip.
        assert (result.suggestion, result.suggestion_reason) == (Suggestion.PICK, None)
    centred, third, cut, nothing = (placed[key] for key in boxes)
    assert centred is not None and third is not None and cut is not None
    assert centred.score == third.score > cut.score
    assert cut.reasons == (REASON_CUT_OFF,)
    assert results["cut"] is not None and REASON_CUT_OFF in results["cut"].reasons
    assert centred.reasons == third.reasons == ()
    # No subject: no composition reading, and the shot is scored on the rest.
    assert nothing is None
    assert results["nothing"] is not None
    assert SUBJECT_SIZE not in {signal.name for signal in results["nothing"].signals}
    # No preview, and a video: no pass looked at them, and the run finished.
    for key in ("unreadable", "clip"):
        result = results[key]
        assert result is not None
        assert not {PLACEMENT, SUBJECT_SIZE} & {signal.name for signal in result.signals}
    assert list(summary.seconds) == ["cheap_pass", SubjectSharpness.name, COMPOSITION, "total"]


def test_a_run_refuses_composition_before_the_pass_that_gives_the_mask(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        "2026-12-18_composition_02",
        [jpeg_shot("a", scene(subject=True, background=True, size=SMALL), at(0))],
    )

    with pytest.raises(ValueError, match=r"'composition' reads the shared result 'subject_mask'"):
        analyse_roll(
            settings,
            catalogue,
            roll.name,
            model_signals=(Composition(), SubjectSharpness()),
            look_alikes=None,
            open_model=MaskOpener(box_mask(CENTRED)),
        )
