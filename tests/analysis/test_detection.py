"""Detection: the objects around the subject, from D-FINE-S, and whether they crowd it.

Every answer here is made to order: the detector's logits and boxes are built by
:func:`answer`, the subject's shared mask by :func:`mask` at its own 64 by 43 cells (a 3:2
frame), and U²-Net's answer by ``subject_fakes.MaskSession``. One test runs a real ONNX Runtime
session on a hand-written graph of the export's input and output names. The tests marked
``requires_models`` run the real D-FINE-S and U²-Net on a public-domain portrait.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis import detection
from image_roll.analysis.detection import (
    CLUTTERED_FROM,
    COCO_NAMES,
    DETECTION,
    DETECTIONS,
    LARGE_BOX,
    MAX_BOXES,
    MIN_SCORE,
    NEAR_SUBJECT,
    OUTPUTS,
    PACKED_COLUMNS,
    REASON_CLUTTERED,
    ROLES,
    SUBJECT_PROMINENCE,
    SUBJECT_PROMINENCE_WEIGHT,
    Box,
    Detected,
    Detection,
    Role,
    Verdict,
    decode,
    dfine_input,
    overlay,
    pack,
    read_detection,
    role_of,
    subject_cells,
    unpack,
    verdict,
)
from image_roll.analysis.model_passes import (
    DEFAULT_MODEL_SIGNALS,
    SHARED_LIMIT,
    SignalPass,
    readings_of,
    run_signal_pass,
    signal_pass,
)
from image_roll.analysis.models import DFINE_EDGE, DFINE_S, U2NET, ModelFile, OnnxSession
from image_roll.analysis.models import open_session as real_open_session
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
from image_roll.analysis.subject import SUBJECT_MASK, SubjectSharpness
from image_roll.catalogue.analysis_models import SignalValue, Suggestion
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.conftest import MakeRoll, at, jpeg_shot, raw_shot, video_shot
from tests.analysis.model_fakes import constant_model, pinned, place
from tests.analysis.subject_fakes import MaskSession, box_mask, scene

#: The shared mask of a 3:2 frame: 43 rows of 64 cells.
SHAPE = (43, 64)
#: A box as fractions of the frame: left, top, right, bottom.
type Corners = tuple[float, float, float, float]

#: The subject, in the middle of the frame.
SUBJECT: Corners = (0.4, 0.4, 0.6, 0.6)
#: A box round the subject: the subject's own.
ROUND_SUBJECT: Corners = (0.38, 0.38, 0.62, 0.62)
#: A small box just right of the subject, 0.03 of the longer edge away: beside it.
BESIDE: Corners = (0.62, 0.4, 0.7, 0.6)
#: Large boxes in two top corners, over 0.1 of the longer edge away: competing.
TOP_LEFT: Corners = (0.0, 0.0, 0.3, 0.3)
TOP_RIGHT: Corners = (0.75, 0.0, 1.0, 0.3)
#: A small box in the bottom-left corner, far away: minor.
CORNER: Corners = (0.0, 0.85, 0.1, 1.0)

PERSON, DOG, CAR = (COCO_NAMES.index(name) for name in ("person", "dog", "car"))


def mask(
    box: Corners | None, shape: tuple[int, int] = SHAPE, value: int = 255
) -> NDArray[np.uint8]:
    """A shared mask with ``value`` in the cells of ``box`` and 0 elsewhere. ``None`` is empty."""
    cells = np.zeros(shape, np.uint8)
    if box is not None:
        rows, columns = shape
        left, top, right, bottom = box
        cells[
            round(top * rows) : round(bottom * rows), round(left * columns) : round(right * columns)
        ] = value
    return cells


def box(corners: Corners, label: int = PERSON, score: float = 0.9) -> Box:
    left, top, right, bottom = corners
    return Box(left, top, right, bottom, score, label)


def logit(probability: float) -> float:
    return math.log(probability / (1.0 - probability))


def answer(
    *found: tuple[Corners, int, float], queries: int = 300
) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
    """D-FINE-S's two outputs for one image, a batch of one: each of ``found`` is one query of
    one class at its score, and every other query and class scores about 0.00005."""
    logits = np.full((1, queries, len(COCO_NAMES)), -10.0, np.float32)
    boxes = np.full((1, queries, 4), 0.5, np.float32)
    for query, ((left, top, right, bottom), label, score) in enumerate(found):
        logits[0, query, label] = logit(score)
        boxes[0, query] = ((left + right) / 2, (top + bottom) / 2, right - left, bottom - top)
    return logits, boxes


def roles(*boxes: Corners, subject: Corners | None = SUBJECT) -> list[Role | None]:
    return [found.role for found in overlay([box(each) for each in boxes], mask(subject))]


def prominence(*boxes: Corners, subject: Corners | None = SUBJECT) -> Reading | None:
    cells = mask(subject)
    return read_detection(overlay([box(each) for each in boxes], cells), cells).get(
        SUBJECT_PROMINENCE
    )


# --- decoding --------------------------------------------------------------------------------


def test_the_input_is_the_whole_frame_squashed_to_640_and_scaled_not_normalised() -> None:
    red = Image.new("RGB", (300, 100), (255, 0, 0))

    tensor = dfine_input(red)

    assert tensor.shape == (1, 3, DFINE_EDGE, DFINE_EDGE) == (1, 3, 640, 640)
    assert tensor.dtype == np.float32
    assert tensor.flags["C_CONTIGUOUS"]
    np.testing.assert_array_equal(tensor[0, 0], 1.0)
    np.testing.assert_array_equal(tensor[0, 1:], 0.0)


def test_the_input_keeps_the_frames_layout_across_the_squash() -> None:
    # The left half black and the right half white: squashed, not cropped or padded.
    image = Image.new("L", (400, 100), 0)
    image.paste(255, (200, 0, 400, 100))

    tensor = dfine_input(image.convert("RGB"))

    assert tensor[0, :, :, :300].max() == 0.0
    assert tensor[0, :, :, 340:].min() == 1.0
    assert float(tensor.min()) >= 0.0 and float(tensor.max()) <= 1.0


def test_decoding_matches_a_case_worked_by_hand() -> None:
    logits = np.full((3, 4), -5.0)
    logits[0, 2] = 2.0  # sigmoid 0.880797
    logits[0, 3] = 1.0  # 0.731059, the same query as a second class
    logits[2, 1] = 1.0  # 0.731059, a tie: the lower flat index (0 * 4 + 3) comes first
    logits[1, 0] = 0.0  # 0.5 exactly: kept, as the floor is "or more"
    boxes = np.asarray(
        [
            [0.5, 0.5, 0.2, 0.4],  # 0.4 to 0.6 across, 0.3 to 0.7 down
            [0.05, 0.95, 0.2, 0.2],  # spills off the left and bottom: clipped
            [0.25, 0.25, 0.1, 0.1],
        ]
    )

    found = decode(logits, boxes)

    assert [(b.label, round(b.score, 6)) for b in found] == [
        (2, 0.880797),
        (3, 0.731059),
        (1, 0.731059),
        (0, 0.5),
    ]
    assert [(b.left, b.top, b.right, b.bottom) for b in found] == [
        pytest.approx((0.4, 0.3, 0.6, 0.7)),
        pytest.approx((0.4, 0.3, 0.6, 0.7)),
        pytest.approx((0.2, 0.2, 0.3, 0.3)),
        pytest.approx((0.0, 0.85, 0.15, 1.0)),
    ]


def test_decoding_keeps_the_best_pairs_at_the_floor_or_more_and_at_most_its_cap() -> None:
    logits = np.full((4, 2), -5.0)
    logits[:, 0] = (3.0, 2.0, 1.0, -0.001)  # the last scores just under 0.5
    boxes = np.full((4, 4), 0.5)

    assert [round(b.score, 4) for b in decode(logits, boxes)] == [0.9526, 0.8808, 0.7311]
    assert len(decode(logits, boxes, most=2)) == 2
    assert len(decode(logits, boxes, min_score=0.9)) == 1
    assert (MIN_SCORE, MAX_BOXES) == (0.5, 300)


def test_decoding_an_answer_with_nothing_in_it_gives_no_box() -> None:
    logits, boxes = answer()

    assert decode(logits[0], boxes[0]) == []
    assert decode(np.zeros((0, 80)), np.zeros((0, 4))) == []
    # Logits far beyond float range neither warn nor fail.
    assert len(decode(np.full((1, 2), 1e6), np.full((1, 4), 0.5))) == 2


def test_a_box_names_its_coco_class_and_measures_its_share_of_the_frame() -> None:
    assert len(COCO_NAMES) == 80
    assert box(SUBJECT, PERSON).name == "person"
    assert box(SUBJECT, 79).name == "toothbrush"
    assert box(SUBJECT, 80).name == "80"
    assert box(SUBJECT).area == pytest.approx(0.04)
    assert Box(0.5, 0.5, 0.4, 0.6, 0.9, 0).area == 0.0


# --- roles -----------------------------------------------------------------------------------


def test_subject_cells_are_those_at_least_half_subject() -> None:
    cells = np.asarray([[127, 128], [0, 255]], np.uint8)

    found = subject_cells(cells)

    assert found is not None
    assert found.tolist() == [[False, True], [False, True]]
    assert subject_cells(None) is None
    assert subject_cells(mask(None)) is None
    assert subject_cells(mask(SUBJECT, value=127)) is None


def test_each_box_takes_its_role_to_the_subject() -> None:
    assert roles(ROUND_SUBJECT, BESIDE, TOP_LEFT, CORNER) == [
        Role.SUBJECT,
        Role.SUPPORTING,
        Role.COMPETING,
        Role.MINOR,
    ]


def test_a_box_is_the_subjects_when_it_is_mostly_subject_or_holds_most_of_it() -> None:
    inside = (0.45, 0.45, 0.55, 0.55)  # all subject, holding a quarter of it
    whole_frame = (0.0, 0.0, 1.0, 1.0)  # mostly not subject, holding all of it

    assert roles(inside, whole_frame) == [Role.SUBJECT, Role.SUBJECT]


def test_nearness_to_the_subject_decides_before_size() -> None:
    # Large boxes to the subject's right, their gap to its nearest cell 0.09 and 0.11 of the
    # frame's longer edge. The subject's rightmost cell centre is 37.5 of 64 cells.
    near_left = (37.5 + 0.09 * 64) / 64
    far_left = (37.5 + 0.11 * 64) / 64
    near = (near_left, 0.4, 1.0, 0.6)
    far = (far_left, 0.4, 1.0, 0.6)
    assert box(near).area >= LARGE_BOX and box(far).area >= LARGE_BOX

    assert roles(near, far) == [Role.SUPPORTING, Role.COMPETING]
    assert NEAR_SUBJECT == 0.1


def test_a_far_box_competes_from_its_share_of_the_frame() -> None:
    # Far from the subject in the top-left corner: 0.05 of the frame competes, less is minor.
    side = math.sqrt(LARGE_BOX)
    big = (0.0, 0.0, side + 1e-6, side + 1e-6)
    small = (0.0, 0.0, side - 0.01, side - 0.01)

    assert roles(big, small) == [Role.COMPETING, Role.MINOR]


def test_a_box_touching_the_subject_supports_it() -> None:
    # Its corner reaches into the subject's cells without holding half of them.
    touching = (0.55, 0.55, 0.9, 0.9)

    assert roles(touching) == [Role.SUPPORTING]


def test_roles_are_read_in_the_masks_own_aspect() -> None:
    # On a tall mask the longer edge is its height, so the same box sits as near.
    tall = mask(SUBJECT, shape=(64, 43))
    subject = subject_cells(tall)
    assert subject is not None

    assert role_of(box(BESIDE), subject) is Role.SUPPORTING
    assert role_of(box(TOP_LEFT), subject) is Role.COMPETING


def test_with_no_subject_no_box_has_a_role() -> None:
    assert roles(ROUND_SUBJECT, TOP_LEFT, subject=None) == [None, None]
    assert overlay([box(TOP_LEFT)], None) == (Detected(box(TOP_LEFT), None),)


# --- the verdict and the reading --------------------------------------------------------------


def test_the_verdict_follows_the_harness() -> None:
    def word(*boxes: Corners, subject: Corners | None = SUBJECT) -> Verdict:
        cells = mask(subject)
        found = overlay([box(each) for each in boxes], cells)
        return verdict(found, has_subject=subject_cells(cells) is not None)

    assert word(TOP_LEFT, subject=None) is Verdict.NO_SUBJECT
    assert word() is Verdict.LONE
    assert word(ROUND_SUBJECT, CORNER) is Verdict.LONE  # minor boxes count toward no verdict
    assert word(ROUND_SUBJECT, BESIDE) is Verdict.WITH_SUPPORTING
    assert word(BESIDE, TOP_LEFT) is Verdict.WITH_COMPETING  # a competing box outweighs
    assert word(TOP_LEFT, TOP_RIGHT) is Verdict.CLUTTERED
    assert CLUTTERED_FROM == 2


def test_one_object_found_as_two_classes_is_one_competing_box_not_clutter() -> None:
    # D-FINE scores every class of a query on its own: a parked pickup can be "car" at 0.62
    # and "truck" at 0.58, two boxes with the same corners, which are one object.
    cells = mask(SUBJECT)
    pickup = [box(TOP_LEFT, label=2, score=0.62), box(TOP_LEFT, label=7, score=0.58)]
    found = overlay(pickup, cells)

    assert [each.role for each in found] == [Role.COMPETING, Role.COMPETING]
    assert verdict(found, has_subject=True) is Verdict.WITH_COMPETING
    assert REASON_CLUTTERED not in str(read_detection(found, cells))


def test_a_lone_subject_scores_above_one_among_competing_boxes() -> None:
    lone = prominence(ROUND_SUBJECT)
    supported = prominence(ROUND_SUBJECT, BESIDE)
    competing = prominence(ROUND_SUBJECT, TOP_LEFT)
    cluttered = prominence(ROUND_SUBJECT, TOP_LEFT, TOP_RIGHT)
    assert lone and supported and competing and cluttered

    assert lone.score == supported.score > competing.score > cluttered.score
    assert all(0.0 <= r.score <= 1.0 for r in (lone, supported, competing, cluttered))
    # The value counts the competing boxes.
    assert (lone.value, competing.value, cluttered.value) == (0.0, 1.0, 2.0)


def test_cluttered_fires_on_two_competing_boxes_and_nowhere_else() -> None:
    cluttered = prominence(TOP_LEFT, TOP_RIGHT)
    assert cluttered is not None
    assert cluttered.reasons == (REASON_CLUTTERED,) == ("Cluttered",)

    for boxes in (
        (),
        (ROUND_SUBJECT,),
        (BESIDE,),
        (TOP_LEFT,),
        (TOP_LEFT, BESIDE, CORNER),
        (CORNER,) * 12,  # many minor boxes are not clutter: G1 marked no line for them
    ):
        reading = prominence(*boxes)
        assert reading is not None
        assert reading.reasons == (), boxes


def test_a_subject_with_no_box_is_a_lone_subject() -> None:
    assert prominence() == Reading(0.0, 1.0, ())


def test_no_mask_or_no_subject_in_it_gives_no_reading() -> None:
    assert prominence(TOP_LEFT, TOP_RIGHT, subject=None) is None
    assert read_detection((), None) == {}
    assert read_detection(overlay([box(TOP_LEFT)], None), None) == {}


# --- never a suggested skip on its own ------------------------------------------------------


def candidate(shot_id: int, boxes: Sequence[Corners], digest: str) -> Candidate:
    """A sharp frame whose only other reading is its subject's prominence."""
    cells = mask(SUBJECT)
    readings = read_detection(overlay([box(each) for each in boxes], cells), cells)
    return Candidate(
        shot_id=shot_id,
        signals=(
            SignalValue(SHARPNESS, 500.0, 0.83),
            *(reading.named(name) for name, reading in readings.items()),
        ),
        proxy_digest=digest,
    )


CLUTTER = (ROUND_SUBJECT, TOP_LEFT, TOP_RIGHT)


def test_a_cluttered_frame_is_never_a_suggested_skip_by_itself() -> None:
    tuning = default_tuning()
    alone = [candidate(1, CLUTTER, "a")]
    pair = [candidate(1, CLUTTER, "a"), candidate(2, CLUTTER, "b")]
    # Prominence weighed above all else still only lowers the score.
    heavy = replace(tuning, weights={**tuning.weights, SUBJECT_PROMINENCE: 100.0})

    for group, used in ((alone, tuning), (pair, tuning), (alone, heavy)):
        rankings = rank_group(group, used, roll_scales(group))
        assert all(ranking.suggestion is not Suggestion.REJECT for ranking in rankings)
        assert all(ranking.suggestion_reason is None for ranking in rankings)
        assert rankings[0].suggestion is Suggestion.PICK
    # The tile still says why the frame scores lower.
    assert displayed_reasons((REASON_CLUTTERED,), None) == (REASON_CLUTTERED,)


def test_a_lone_subject_outranks_a_cluttered_one_on_prominence() -> None:
    group = [candidate(1, CLUTTER, "a"), candidate(2, (ROUND_SUBJECT,), "b")]

    cluttered, lone = rank_group(group, default_tuning(), roll_scales(group))

    assert (lone.rank, cluttered.rank) == (1, 2)
    assert cluttered.suggestion is Suggestion.NONE


# --- the boxes for the overlay --------------------------------------------------------------


def test_the_overlay_gives_each_box_as_frame_fractions_with_class_and_role() -> None:
    found = overlay([box(ROUND_SUBJECT, PERSON, 0.93), box(TOP_LEFT, CAR, 0.6)], mask(SUBJECT))

    assert [each.as_json() for each in found] == [
        {
            "left": 0.38,
            "top": 0.38,
            "right": 0.62,
            "bottom": 0.62,
            "score": 0.93,
            "label": PERSON,
            "name": "person",
            "role": "subject",
        },
        {
            "left": 0.0,
            "top": 0.0,
            "right": 0.3,
            "bottom": 0.3,
            "score": 0.6,
            "label": CAR,
            "name": "car",
            "role": "competing",
        },
    ]
    assert overlay([box(TOP_LEFT)], None)[0].as_json()["role"] is None


def test_packed_boxes_round_trip_with_their_roles() -> None:
    found = overlay(
        [box(ROUND_SUBJECT, PERSON), box(BESIDE, DOG), box(TOP_LEFT, CAR), box(CORNER, 79)],
        mask(SUBJECT),
    )
    # Fractions float32 holds exactly come back exactly.
    plain = overlay([box((0.0, 0.0, 0.25, 0.5), CAR, 0.75)], None)

    packed = pack(found)

    assert packed.dtype == np.float32
    assert packed.shape == (4, len(PACKED_COLUMNS)) == (4, 7)
    back = unpack(packed)
    assert [(each.box.label, each.role) for each in back] == [
        (each.box.label, each.role) for each in found
    ]
    for before, after in zip(found, back, strict=True):
        assert (after.box.left, after.box.top, after.box.right, after.box.bottom) == (
            pytest.approx((before.box.left, before.box.top, before.box.right, before.box.bottom))
        )
        assert after.box.score == pytest.approx(before.box.score)
    assert unpack(pack(plain)) == (Detected(Box(0.0, 0.0, 0.25, 0.5, 0.75, CAR), None),)
    assert ROLES == (Role.SUBJECT, Role.SUPPORTING, Role.COMPETING, Role.MINOR)


def test_no_box_packs_to_an_empty_array_and_a_full_answer_fits_the_shared_limit() -> None:
    empty = pack(())
    full = pack(overlay([box(TOP_LEFT)] * MAX_BOXES, mask(SUBJECT)))

    assert empty.shape == (0, 7)
    assert unpack(empty) == ()
    assert full.nbytes == MAX_BOXES * 7 * 4 <= SHARED_LIMIT


# --- the pass --------------------------------------------------------------------------------


class DetectorSession:
    """Stands in for D-FINE-S: it answers each run with the next of ``answers``, the last one
    again once they run out, and notes each input and the outputs asked for."""

    def __init__(self, *answers: tuple[NDArray[np.float32], NDArray[np.float32]]) -> None:
        self.answers = list(answers) or [answer()]
        #: The array each run was given, in order.
        self.inputs: list[NDArray[np.float32]] = []
        #: The output names each run asked for.
        self.asked: list[list[str] | None] = []

    def run(self, output_names: Sequence[str] | None, input_feed: Mapping[str, Any]) -> list[Any]:
        assert list(input_feed) == ["pixel_values"]
        self.inputs.append(np.asarray(input_feed["pixel_values"]))
        self.asked.append(None if output_names is None else list(output_names))
        logits, boxes = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return [logits, boxes]

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="pixel_values", shape=["batch_size", 3, "height", "width"])]

    def get_outputs(self) -> list[Any]:
        return [SimpleNamespace(name=name) for name in OUTPUTS]


def test_detection_is_a_signal_pass_on_dfine_that_reads_the_mask_and_hands_on_boxes() -> None:
    model: SignalPass = Detection()

    assert isinstance(model, SignalPass)
    assert signal_pass(model) is model
    assert model.name == DETECTION == "detection"
    assert (model.files, model.reads, model.gives) == ((DFINE_S,), (SUBJECT_MASK,), (DETECTIONS,))
    assert model.reads_preview  # D-FINE-S looks at the preview
    assert [(r.name, r.default_weight) for r in model.readings] == [
        (SUBJECT_PROMINENCE, SUBJECT_PROMINENCE_WEIGHT)
    ]
    assert SUBJECT_PROMINENCE == "subject_prominence"
    assert OUTPUTS == ("logits", "pred_boxes")


def test_it_runs_by_default_after_the_pass_that_gives_the_mask() -> None:
    passes = [signal_pass(model) for model in DEFAULT_MODEL_SIGNALS]
    names = [model.name for model in passes]

    assert names.index(DETECTION) > names.index(SubjectSharpness.name)
    given: set[str] = set()
    for model in passes:
        assert set(model.reads) <= given
        given.update(model.gives)


def test_the_tuning_and_the_sliders_weigh_its_reading_modestly() -> None:
    tuned = {signal.name: signal.default_weight for signal in TUNED_SIGNALS}

    assert tuned[SUBJECT_PROMINENCE] == SUBJECT_PROMINENCE_WEIGHT == 0.2
    assert DETECTION not in tuned
    assert [r.name for r in readings_of([Detection()])] == [SUBJECT_PROMINENCE]
    # Modest: under each sharpness weight.
    assert tuned[SHARPNESS] > SUBJECT_PROMINENCE_WEIGHT


def test_every_threshold_score_and_weight_is_a_module_constant() -> None:
    # The next marks change these and nothing else.
    for name in (
        "MIN_SCORE",
        "MAX_BOXES",
        "SUBJECT_OVERLAP",
        "NEAR_SUBJECT",
        "LARGE_BOX",
        "CLUTTERED_FROM",
        "LONE_SCORE",
        "SUPPORTED_SCORE",
        "COMPETING_SCORE",
        "CLUTTERED_SCORE",
        "SUBJECT_PROMINENCE_WEIGHT",
    ):
        assert isinstance(getattr(detection, name), int | float)
    # The harness's numbers, which John's G1 marks validated (16 of 20).
    assert (detection.SUBJECT_OVERLAP, detection.NEAR_SUBJECT, detection.LARGE_BOX) == (
        0.5,
        0.1,
        0.05,
    )


def test_its_measure_reads_the_mask_and_hands_on_the_boxes() -> None:
    session = DetectorSession(answer((ROUND_SUBJECT, PERSON, 0.9), (TOP_LEFT, CAR, 0.8)))
    measure = Detection().load([session])
    shared: dict[str, NDArray[Any]] = {SUBJECT_MASK: mask(SUBJECT)}
    preview = scene(subject=True, background=True, size=(96, 64))

    readings = measure(preview, shared)

    assert readings == {SUBJECT_PROMINENCE: Reading(1.0, detection.COMPETING_SCORE, ())}
    assert session.asked == [["logits", "pred_boxes"]]
    np.testing.assert_array_equal(session.inputs[0], dfine_input(preview))
    handed = unpack(shared[DETECTIONS])
    assert [(each.box.name, each.role) for each in handed] == [
        ("person", Role.SUBJECT),
        ("car", Role.COMPETING),
    ]


def test_with_no_mask_or_no_box_its_measure_says_nothing_or_a_lone_subject() -> None:
    measure = Detection().load([DetectorSession(answer((TOP_LEFT, CAR, 0.8)))])
    preview = scene(subject=True, background=True, size=(96, 64))

    no_mask: dict[str, NDArray[Any]] = {}
    assert measure(preview, no_mask) == {}
    # The boxes are still handed on, with no role.
    assert unpack(no_mask[DETECTIONS])[0].role is None

    empty: dict[str, NDArray[Any]] = {SUBJECT_MASK: mask(None)}
    assert measure(preview, empty) == {}

    nothing = Detection().load([DetectorSession(answer())])
    alone: dict[str, NDArray[Any]] = {SUBJECT_MASK: mask(SUBJECT)}
    assert nothing(preview, alone) == {SUBJECT_PROMINENCE: Reading(0.0, 1.0, ())}
    assert alone[DETECTIONS].shape == (0, 7)


def test_a_real_onnx_session_of_the_exports_names_runs_through_the_pass(tmp_path: Path) -> None:
    # A hand-written graph with D-FINE-S's input and output names, answering made-to-order
    # logits and boxes: what the pass asks ONNX Runtime for, by name, is what it reads.
    logits, boxes = answer(
        (ROUND_SUBJECT, PERSON, 0.9), (TOP_LEFT, CAR, 0.8), (TOP_RIGHT, DOG, 0.7)
    )
    data = constant_model(
        "pixel_values", (1, 3, DFINE_EDGE, DFINE_EDGE), {"logits": logits, "pred_boxes": boxes}
    )
    file = pinned("detector.onnx", data)
    file.path(tmp_path).write_bytes(data)
    measure = Detection().load([real_open_session(file, tmp_path, threads=1)])
    shared: dict[str, NDArray[Any]] = {SUBJECT_MASK: mask(SUBJECT)}

    readings = measure(scene(subject=True, background=True, size=(96, 64)), shared)

    assert readings == {SUBJECT_PROMINENCE: Reading(2.0, 0.0, (REASON_CLUTTERED,))}
    assert [(each.box.name, each.role) for each in unpack(shared[DETECTIONS])] == [
        ("person", Role.SUBJECT),
        ("car", Role.COMPETING),
        ("dog", Role.COMPETING),
    ]


def test_a_run_of_it_hands_on_its_boxes_through_the_shared_results(tmp_path: Path) -> None:
    preview = tmp_path / "a.jpg"
    scene(subject=True, background=True, size=(48, 32)).save(preview)
    shared: dict[int, dict[str, NDArray[Any]]] = {1: {SUBJECT_MASK: mask(SUBJECT)}}
    session = DetectorSession(answer((TOP_LEFT, CAR, 0.8), (TOP_RIGHT, CAR, 0.8)))

    def opener(file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
        assert file == DFINE_S
        return session

    results = run_signal_pass(
        Detection(), [(1, preview)], shared, directory=tmp_path, threads=1, opener=opener
    )

    (stored,) = results[1]
    assert (stored.name, stored.score, stored.reasons) == (SUBJECT_PROMINENCE, 0.0, ("Cluttered",))
    handed = shared[1][DETECTIONS]
    assert handed.shape == (2, 7)
    assert not handed.flags.writeable


# --- through a run ---------------------------------------------------------------------------


class Opener:
    """Opens U²-Net as one :class:`MaskSession` and D-FINE-S as one :class:`DetectorSession`."""

    def __init__(self, masks: Sequence[NDArray[np.float32]], detector: DetectorSession) -> None:
        self.masks = masks
        self.detector = detector

    def __call__(self, file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
        if file == U2NET:
            return MaskSession(*self.masks)
        assert file == DFINE_S
        return self.detector


SMALL = (480, 320)


def test_a_run_stores_the_reading_and_skips_shots_with_nothing_to_read(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # Four photos a minute apart, each its own group, then one with no preview and a video.
    cases: dict[str, tuple[Corners | None, tuple[NDArray[np.float32], NDArray[np.float32]]]] = {
        "lone": (SUBJECT, answer((ROUND_SUBJECT, PERSON, 0.9))),
        "cluttered": (SUBJECT, answer((TOP_LEFT, CAR, 0.8), (TOP_RIGHT, CAR, 0.7))),
        "empty": (SUBJECT, answer()),
        "nothing": (None, answer((TOP_LEFT, CAR, 0.8))),
    }
    roll = make_roll(
        "2026-12-18_detection_01",
        [
            *(
                jpeg_shot(
                    key,
                    scene(subject=True, background=True, size=SMALL, seed=10 * index + 1),
                    at(60 * index),
                )
                for index, key in enumerate(cases)
            ),
            raw_shot("unreadable", b"not a RAW file at all" * 50, at(300)),
            video_shot("clip", at(360)),
        ],
    )
    place(settings.models_dir, U2NET, DFINE_S)
    detector = DetectorSession(*(found for _, found in cases.values()))

    summary = analyse_roll(
        settings,
        catalogue,
        roll.name,
        model_signals=(SubjectSharpness(), Detection()),
        look_alikes=None,
        open_model=Opener([box_mask(subject) for subject, _ in cases.values()], detector),
    )

    results = {
        shot.key: catalogue.get_shot_analysis(shot.id) for shot in catalogue.list_shots(roll.id)
    }
    readings: dict[str, SignalValue | None] = {}
    for key in cases:
        result = results[key]
        assert result is not None
        named = {signal.name: signal for signal in result.signals}
        readings[key] = named.get(SUBJECT_PROMINENCE)
        # Each photo is alone in its group, sharp, and so its pick: no reading makes it a skip.
        assert (result.suggestion, result.suggestion_reason) == (Suggestion.PICK, None)
    lone, cluttered, empty = readings["lone"], readings["cluttered"], readings["empty"]
    assert lone is not None and cluttered is not None and empty is not None
    assert lone.score == empty.score > cluttered.score
    assert cluttered.reasons == (REASON_CLUTTERED,)
    assert results["cluttered"] is not None and REASON_CLUTTERED in results["cluttered"].reasons
    # No subject: no reading, and the shot is scored on the rest.
    assert readings["nothing"] is None
    # The model saw four previews: none for the shot with no preview, none for the video.
    assert len(detector.inputs) == 4
    for key in ("unreadable", "clip"):
        result = results[key]
        assert result is not None
        assert SUBJECT_PROMINENCE not in {signal.name for signal in result.signals}
    assert list(summary.seconds) == ["cheap_pass", SubjectSharpness.name, DETECTION, "total"]


def test_a_run_refuses_detection_before_the_pass_that_gives_the_mask(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll(
        "2026-12-18_detection_02",
        [jpeg_shot("a", scene(subject=True, background=True, size=SMALL), at(0))],
    )
    place(settings.models_dir, U2NET, DFINE_S)

    with pytest.raises(ValueError, match=r"'detection' reads the shared result 'subject_mask'"):
        analyse_roll(
            settings,
            catalogue,
            roll.name,
            model_signals=(Detection(), SubjectSharpness()),
            look_alikes=None,
            open_model=Opener([box_mask(SUBJECT)], DetectorSession()),
        )


# --- the real model, when it is fetched ------------------------------------------------------

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "faces"


def _real_models() -> Path:
    folder = os.environ.get("IMAGE_ROLL_MODELS_DIR", "").strip()
    assert folder, "the requires_models marker skips this test unless the models are fetched"
    return Path(folder)


@pytest.mark.requires_models
def test_the_real_model_finds_the_portraits_person_as_its_subject() -> None:
    models = _real_models()
    subject = SubjectSharpness().load([real_open_session(U2NET, models, threads=1)])
    detect = Detection().load([real_open_session(DFINE_S, models, threads=1)])
    with Image.open(FIXTURES / "open.jpg") as image:
        photo = image.convert("RGB")
    shared: dict[str, NDArray[Any]] = {}

    subject(photo, shared)
    readings = detect(photo, shared)

    found = unpack(shared[DETECTIONS])
    people = [each for each in found if each.box.name == "person"]
    assert people, "no person found in the portrait"
    assert people[0].role is Role.SUBJECT
    assert people[0].box.score >= MIN_SCORE
    # One person and nothing competing with her: a lone subject.
    assert readings == {SUBJECT_PROMINENCE: Reading(0.0, 1.0, ())}
