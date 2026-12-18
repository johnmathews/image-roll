"""Depth: the band split, each band's detail, the subject's band, the reading and the pass.

Every map here is generated: planes of nearness made to order, answered by
:class:`NearnessSession` in MiDaS's place, on scenes whose planes are each sharp or soft. The
last test runs the real MiDaS on a public-domain photo when the models are fetched.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from image_roll.analysis import depth
from image_roll.analysis.depth import (
    BACKGROUND,
    BAND_MIN_PIXELS,
    DEPTH,
    DEPTH_BANDS,
    DEPTH_WEIGHT,
    FLAT_SEPARATION,
    FLAT_SHARE,
    FOREGROUND,
    FULL_SEPARATION,
    MIDDLE,
    REASON_FLAT,
    REASON_SOFTER_LAYER,
    SHARPER_BY,
    Bands,
    Depth,
    band_map,
    band_sharpness,
    depth_bands,
    is_flat,
    layering,
    midas_input,
    nearness_on_frame,
    read_depth,
    sharpest_band,
    subject_band,
)
from image_roll.analysis.model_passes import (
    DEFAULT_MODEL_SIGNALS,
    SHARED_LIMIT,
    Shared,
    SignalPass,
    readings_of,
    signal_pass,
)
from image_roll.analysis.models import (
    MIDAS_EDGE,
    MIDAS_MEAN,
    MIDAS_SMALL,
    MIDAS_STD,
    U2NET,
    ModelFile,
    OnnxSession,
    open_session,
)
from image_roll.analysis.run import analyse_roll
from image_roll.analysis.scoring import (
    TUNED_SIGNALS,
    Candidate,
    default_tuning,
    rank_group,
    roll_scales,
)
from image_roll.analysis.signals import SHARPNESS, Reading
from image_roll.analysis.subject import (
    MIN_SUBJECT_AREA,
    SUBJECT_MASK,
    SubjectSharpness,
    shared_mask,
)
from image_roll.catalogue.analysis_models import SignalValue, Suggestion
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.conftest import MakeRoll, at, jpeg_shot, raw_shot, video_shot
from tests.analysis.model_fakes import place
from tests.analysis.subject_fakes import MaskSession, box_mask

FIXTURES = Path(__file__).parents[1] / "fixtures" / "faces"

#: A small 3:2 preview: the frame keeps its size, so every pixel is the one measured.
SMALL = (480, 320)
#: A plane of nearness: from this fraction of the height to that, at this value.
type Plane = tuple[float, float, float]
#: Far at the top, middle across the centre, near at the bottom: three clean layers.
THREE_PLANES: tuple[Plane, ...] = ((0.0, 1 / 3, 0.0), (1 / 3, 2 / 3, 0.5), (2 / 3, 1.0, 1.0))
#: The subject, as fractions (left, top, right, bottom): inside the middle plane.
SUBJECT = (0.3, 0.4, 0.7, 0.6)


class NearnessSession:
    """Stands in for MiDaS: it answers each run with the next of ``maps``, the last one again
    once they run out, as a batch of one map, and notes each input."""

    def __init__(self, *maps: NDArray[np.float32]) -> None:
        self.maps = list(maps)
        self.inputs: list[NDArray[np.float32]] = []

    def run(self, output_names: Sequence[str] | None, input_feed: Mapping[str, Any]) -> list[Any]:
        (fed,) = input_feed.values()
        self.inputs.append(np.asarray(fed))
        answer = self.maps.pop(0) if len(self.maps) > 1 else self.maps[0]
        return [answer[np.newaxis]]

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="0", shape=[1, 3, MIDAS_EDGE, MIDAS_EDGE])]

    def get_outputs(self) -> list[Any]:
        return [SimpleNamespace(name="797", shape=[1, MIDAS_EDGE, MIDAS_EDGE])]


def planes(*found: Plane, edge: int = MIDAS_EDGE) -> NDArray[np.float32]:
    """MiDaS's answer for horizontal planes: each band of rows at its own nearness."""
    answer = np.zeros((edge, edge), np.float32)
    for top, bottom, value in found:
        answer[round(top * edge) : round(bottom * edge)] = value
    return answer


def flat(edge: int = MIDAS_EDGE) -> NDArray[np.float32]:
    """MiDaS's answer for a frame at one depth."""
    return np.full((edge, edge), 3.0, np.float32)


def texture(size: tuple[int, int], *, sharp: bool, seed: int) -> Image.Image:
    """Grey noise, as it is when sharp and blurred when soft: soft, not so blurred that the
    subject sharpness of a soft subject says "Blurry" and makes the shot a skip."""
    noise = np.random.default_rng(seed).integers(40, 216, (size[1], size[0]), dtype=np.uint8)
    image = Image.fromarray(noise, "L")
    return (image if sharp else image.filter(ImageFilter.GaussianBlur(2))).convert("RGB")


def layered(sharp: Sequence[bool], size: tuple[int, int] = SMALL, seed: int = 1) -> Image.Image:
    """A preview of three horizontal planes, far to near, each sharp when ``sharp`` says so."""
    image = Image.new("RGB", size)
    width, height = size
    for index, (top, bottom, _) in enumerate(THREE_PLANES):
        box = (0, round(top * height), width, round(bottom * height))
        plane = texture(size, sharp=sharp[index], seed=seed + index).crop(box)
        image.paste(plane, box[:2])
    return image


def subject_mask_of(box: tuple[float, float, float, float], size: tuple[int, int] = SMALL) -> Any:
    """The shared mask subject sharpness hands on for a subject filling ``box``."""
    width, height = size
    marked = np.zeros((height, width), bool)
    left, top, right, bottom = box
    marked[
        round(top * height) : round(bottom * height), round(left * width) : round(right * width)
    ] = True
    return shared_mask(marked)


def bands_of(shares: tuple[float, float, float], separation: float) -> Bands:
    """A split with these shares and separation; its labels are not read."""
    return Bands(np.zeros((1, 1), np.uint8), shares, separation)


# --- the split -------------------------------------------------------------------------------


def test_a_map_with_no_spread_is_all_middle_with_no_separation() -> None:
    bands = depth_bands(np.full((40, 60), 7.5))

    assert (bands.labels == MIDDLE).all()
    assert bands.shares == (0.0, 1.0, 0.0)
    assert bands.separation == 0.0


def test_larger_is_nearer_and_two_planes_leave_the_middle_empty() -> None:
    values = np.zeros((10, 20))
    values[:, 10:] = 4.0  # the right half is nearer

    bands = depth_bands(values)

    assert (bands.labels[:, 10:] == FOREGROUND).all()
    assert (bands.labels[:, :10] == BACKGROUND).all()
    assert bands.shares == (0.5, 0.0, 0.5)
    assert bands.separation == pytest.approx(1.0)


def test_three_clean_planes_are_three_bands_of_a_third() -> None:
    values = np.repeat(np.asarray([[1.0], [2.0], [3.0]]), 30, axis=0) * np.ones((1, 12))

    bands = depth_bands(values)

    assert bands.labels[:30].max() == BACKGROUND and bands.labels[:30].min() == BACKGROUND
    assert (bands.labels[30:60] == MIDDLE).all()
    assert (bands.labels[60:] == FOREGROUND).all()
    assert bands.shares == pytest.approx((1 / 3, 1 / 3, 1 / 3))
    assert bands.separation == pytest.approx(1.0)


def test_the_split_is_a_k_means_not_thirds_by_quantile() -> None:
    # Stretched: 40% at 0, 20% at 0.25 and 40% at 1. The first cut starts at 1/3, so 0.25 joins
    # the far cluster, whose centre moves to about 0.085; the middle stays empty at 1/2, and the
    # cut settles near 0.29, still above 0.25. By hand, the separation is
    # 0.6 * (1/12 - 0.45)^2 + 0.4 * (1 - 0.45)^2 over the variance 0.21: 0.2016667 / 0.21.
    values = np.concatenate([np.zeros(400), np.full(200, 0.25), np.ones(400)]).reshape(20, 50)

    bands = depth_bands(values)

    assert bands.shares == pytest.approx((0.4, 0.0, 0.6))
    assert (bands.labels.reshape(-1)[400:600] == BACKGROUND).all()
    assert bands.separation == pytest.approx(0.2016667 / 0.21, abs=1e-6)


def test_a_value_past_the_first_cut_moves_to_the_middle() -> None:
    # 0.4 sits between the starting cuts of 1/3 and 2/3, so it is the middle band of its own.
    values = np.concatenate([np.zeros(400), np.full(200, 0.4), np.ones(400)]).reshape(20, 50)

    bands = depth_bands(values)

    assert bands.shares == pytest.approx((0.4, 0.2, 0.4))
    assert bands.separation == pytest.approx(1.0)


def test_stray_extremes_are_clipped_by_the_stretch() -> None:
    # 1% of the pixels far beyond each end: the 2nd and 98th percentiles are the two planes, so
    # the strays join the plane on their side and do not take a band of their own.
    values = np.concatenate(
        [np.full(10, -1000.0), np.zeros(490), np.full(490, 10.0), np.full(10, 1000.0)]
    ).reshape(20, 50)

    bands = depth_bands(values)

    assert bands.shares == pytest.approx((0.5, 0.0, 0.5))
    assert bands.separation == pytest.approx(1.0)


def test_an_even_ramp_splits_into_thirds_with_the_separation_of_a_uniform() -> None:
    # Three levels of a uniform's best split leave a ninth of its variance within them.
    values = np.tile(np.linspace(0.0, 1.0, 900)[:, np.newaxis], (1, 4))

    bands = depth_bands(values)

    assert bands.shares == pytest.approx((1 / 3, 1 / 3, 1 / 3), abs=0.01)
    assert bands.separation == pytest.approx(8 / 9, abs=0.005)


def test_the_split_reads_relative_depth_so_scale_and_shift_change_nothing() -> None:
    values = np.random.default_rng(3).gamma(2.0, size=(40, 60))

    bands = depth_bands(values)
    moved = depth_bands(37.0 * values + 900.0)

    assert np.array_equal(bands.labels, moved.labels)
    assert moved.separation == pytest.approx(bands.separation)


def test_pure_noise_is_flat_and_clean_planes_are_not() -> None:
    noise = depth_bands(np.random.default_rng(5).normal(size=(300, 400)))
    ramp = depth_bands(np.tile(np.linspace(0.0, 1.0, 300)[:, np.newaxis], (1, 4)))

    assert noise.separation < FLAT_SEPARATION < ramp.separation
    assert is_flat(noise)
    assert not is_flat(depth_bands(planes(*THREE_PLANES)))


# --- each band's detail and the subject's band -----------------------------------------------


def test_each_band_has_the_laplacian_variance_of_its_pixels() -> None:
    # A checkerboard of 0 and 100 on the left, flat grey on the right. Inside the checkerboard
    # each Laplacian is ±400 in equal numbers: a variance of 160,000.
    rows, columns = 40, 64
    grey = np.full((rows, columns), 50.0, np.float32)
    grey[:, :32] = 100.0 * ((np.indices((rows, 32)).sum(axis=0)) % 2)
    labels = np.full((rows, columns), MIDDLE, np.uint8)
    labels[:, 1:17] = FOREGROUND
    labels[:, 40:] = BACKGROUND

    near, middle, far = band_sharpness(labels, grey)

    assert near == pytest.approx(160_000.0)
    assert middle is not None and middle > 0.0
    assert far == 0.0
    assert sharpest_band((near, middle, far)) == FOREGROUND


def test_a_band_under_the_pixel_floor_has_no_sharpness() -> None:
    grey = np.random.default_rng(1).uniform(0, 255, (20, 20)).astype(np.float32)
    labels = np.full((20, 20), BACKGROUND, np.uint8)
    labels[5:12, 5:14] = FOREGROUND  # 63 inner pixels, one under the floor
    assert BAND_MIN_PIXELS - 1 == 7 * 9

    near, middle, far = band_sharpness(labels, grey)

    assert (near, middle) == (None, None)
    assert far is not None
    assert band_sharpness(labels[:2, :2], grey[:2, :2]) == (None, None, None)


def test_the_sharpest_band_is_the_nearer_on_a_tie_and_none_with_nothing_measured() -> None:
    assert sharpest_band((5.0, 9.0, 9.0)) == MIDDLE
    assert sharpest_band((None, 1.0, 3.0)) == BACKGROUND
    assert sharpest_band((None, None, None)) is None


def test_the_subjects_band_is_the_one_holding_most_of_it() -> None:
    labels = np.full((43, 64), BACKGROUND, np.uint8)
    labels[:, :21] = FOREGROUND
    labels[:, 21:42] = MIDDLE
    on_left = np.zeros((43, 64), np.uint8)
    on_left[10:30, 2:15] = 255
    across = np.zeros((43, 64), np.uint8)
    across[10:30, 5:59] = 255  # 16 columns near, 21 in the middle, 17 far

    assert subject_band(labels, on_left) == FOREGROUND
    assert subject_band(labels, across) == MIDDLE


def test_two_people_apart_are_read_in_their_own_band_not_the_gap_between_them() -> None:
    # Both people stand in the foreground at the edges; the background shows between them,
    # where their centroid falls.
    labels = np.full((43, 64), FOREGROUND, np.uint8)
    labels[:, 16:48] = BACKGROUND
    two = np.zeros((43, 64), np.uint8)
    two[5:40, 0:14] = 255
    two[5:40, 50:64] = 255

    assert subject_band(labels, two) == FOREGROUND


def test_the_subjects_band_reads_the_frames_labels_or_the_small_map_alike() -> None:
    bands = depth_bands(nearness_on_frame(planes(*THREE_PLANES), SMALL))
    mask = subject_mask_of(SUBJECT)

    assert subject_band(bands.labels, mask) == MIDDLE
    assert subject_band(band_map(bands.labels), mask) == MIDDLE


def test_no_subject_and_a_subject_under_the_floor_have_no_band() -> None:
    labels = np.zeros((43, 64), np.uint8)
    tiny = np.zeros((43, 64), np.uint8)
    tiny[20, 30] = 1  # far under 0.2% of the frame

    assert float(tiny.mean()) / 255.0 < MIN_SUBJECT_AREA
    assert subject_band(labels, np.zeros((43, 64), np.uint8)) is None
    assert subject_band(labels, tiny) is None
    assert subject_band(labels, np.zeros((0, 0), np.uint8)) is None


# --- the band map handed on ------------------------------------------------------------------


def test_the_band_map_is_the_masks_size_with_the_frames_aspect() -> None:
    for rows, columns in ((683, 1024), (1024, 683), (40, 50)):
        labels = np.full((rows, columns), BACKGROUND, np.uint8)
        labels[:, : columns // 2] = FOREGROUND

        small = band_map(labels)

        assert small.shape == shared_mask(np.zeros((rows, columns), bool)).shape
        assert small.dtype == np.uint8
        assert small.nbytes <= SHARED_LIMIT
        assert set(np.unique(small)) == {FOREGROUND, BACKGROUND}
        assert (small[:, 0] == FOREGROUND).all() and (small[:, -1] == BACKGROUND).all()
    assert band_map(np.zeros((683, 1024), np.uint8)).shape == (43, 64)


# --- the reading -----------------------------------------------------------------------------


def test_a_low_separation_is_flat_with_no_score() -> None:
    reading = read_depth(bands_of((0.3, 0.4, 0.3), 0.8), (10.0, 900.0, 10.0), MIDDLE)

    assert reading == Reading(0.8, 0.0, (REASON_FLAT,))


def test_one_band_filling_nearly_the_frame_is_flat_however_well_it_separates() -> None:
    assert is_flat(bands_of((0.05, FLAT_SHARE, 0.1), 0.99))
    assert not is_flat(bands_of((0.05, FLAT_SHARE - 0.01, 0.11), 0.99))
    reading = read_depth(bands_of((0.9, 0.0, 0.1), 1.0), (5.0, None, 500.0), FOREGROUND)
    # On a flat map the bands say little of the focus: no word on the subject's layer.
    assert reading.reasons == (REASON_FLAT,)


def test_the_flat_line_is_its_separation_and_the_full_line_scores_one() -> None:
    assert is_flat(bands_of((0.3, 0.4, 0.3), FLAT_SEPARATION - 1e-9))
    assert not is_flat(bands_of((0.3, 0.4, 0.3), FLAT_SEPARATION))
    assert layering(bands_of((0.3, 0.4, 0.3), FLAT_SEPARATION)) == 0.0
    assert layering(bands_of((0.9, 0.05, 0.05), 1.0)) == 0.0  # flat by its share
    halfway = (FLAT_SEPARATION + FULL_SEPARATION) / 2
    assert layering(bands_of((0.3, 0.4, 0.3), halfway)) == pytest.approx(0.5)
    assert layering(bands_of((0.3, 0.4, 0.3), FULL_SEPARATION)) == 1.0
    assert layering(bands_of((0.3, 0.4, 0.3), 1.0)) == 1.0


def test_a_subject_in_the_sharpest_layer_of_clear_layers_scores_one() -> None:
    reading = read_depth(bands_of((0.3, 0.4, 0.3), 0.99), (50.0, 900.0, 40.0), MIDDLE)

    assert reading == Reading(0.99, 1.0, ())


def test_a_subject_in_a_layer_with_a_quarter_of_the_detail_is_in_a_softer_layer() -> None:
    sharp = 400.0
    quarter = read_depth(bands_of((0.3, 0.4, 0.3), 0.99), (sharp / SHARPER_BY, 10.0, sharp), 0)
    more = read_depth(bands_of((0.3, 0.4, 0.3), 0.99), (sharp / SHARPER_BY + 1, 10.0, sharp), 0)

    assert quarter.reasons == (REASON_SOFTER_LAYER,)
    assert quarter.score == pytest.approx((1.0 + 1 / SHARPER_BY) / 2)
    assert more.reasons == ()
    assert more.score > quarter.score


def test_with_no_subject_the_score_is_the_layering_alone() -> None:
    bands = bands_of((0.3, 0.4, 0.3), (FLAT_SEPARATION + FULL_SEPARATION) / 2)

    no_subject = read_depth(bands, (1.0, 900.0, 1.0), None)
    unmeasured = read_depth(bands, (None, 900.0, 1.0), FOREGROUND)

    assert no_subject.score == pytest.approx(0.5)
    assert (no_subject.value, no_subject.reasons) == (bands.separation, ())
    assert unmeasured == no_subject


def test_a_frame_with_no_detail_anywhere_has_no_softer_layer() -> None:
    reading = read_depth(bands_of((0.3, 0.4, 0.3), 0.99), (0.0, 0.0, 0.0), MIDDLE)

    assert reading == Reading(0.99, 1.0, ())


# --- the model's input and answer ------------------------------------------------------------


def test_the_input_is_the_preview_squashed_to_256_scaled_and_normalised() -> None:
    fed = midas_input(Image.new("RGB", (300, 200), (128, 64, 200)))

    assert fed.shape == (1, 3, 256, 256)
    assert fed.dtype == np.float32
    assert fed.flags["C_CONTIGUOUS"]
    for channel, value in enumerate((128, 64, 200)):
        expected = (value / 255 - MIDAS_MEAN[channel]) / MIDAS_STD[channel]
        assert fed[0, channel] == pytest.approx(np.full((256, 256), expected), abs=1e-5)


def test_the_answer_is_laid_back_on_the_frame_in_its_place() -> None:
    answer = planes((0.0, 0.5, 0.0), (0.5, 1.0, 1.0))[np.newaxis]

    on_frame = nearness_on_frame(answer, (480, 320))

    assert on_frame.shape == (320, 480)
    assert (on_frame[:150] == 0.0).all() and (on_frame[170:] == 1.0).all()
    same = np.ones((320, 480), np.float32)
    assert np.array_equal(nearness_on_frame(same[np.newaxis, np.newaxis], (480, 320)), same)


# --- the pass on a fake MiDaS ----------------------------------------------------------------


def measure_with(*maps: NDArray[np.float32]) -> Any:
    return Depth().load([NearnessSession(*maps)])


def test_three_layers_with_a_sharp_middle_subject_outscore_a_flat_frame() -> None:
    measure = measure_with(planes(*THREE_PLANES), flat())
    scene = layered((False, True, False))

    layers_shared: Shared = {SUBJECT_MASK: subject_mask_of(SUBJECT)}
    flat_shared: Shared = {SUBJECT_MASK: subject_mask_of(SUBJECT)}
    layers = measure(scene, layers_shared)[DEPTH]
    one_depth = measure(scene, flat_shared)[DEPTH]

    assert layers.score == pytest.approx(1.0) and layers.reasons == ()
    assert one_depth == Reading(0.0, 0.0, (REASON_FLAT,))
    assert layers.score > one_depth.score
    for shared in (layers_shared, flat_shared):
        assert shared[DEPTH_BANDS].shape == (43, 64)  # 64 cells on the frame's longer edge
    assert (layers_shared[DEPTH_BANDS][:5] == BACKGROUND).all()
    assert (layers_shared[DEPTH_BANDS][-5:] == FOREGROUND).all()
    assert (flat_shared[DEPTH_BANDS] == MIDDLE).all()


def test_a_soft_subject_before_a_sharp_background_is_in_a_softer_layer() -> None:
    measure = measure_with(planes(*THREE_PLANES))
    soft_subject = layered((True, False, False))

    reading = measure(soft_subject, {SUBJECT_MASK: subject_mask_of(SUBJECT)})[DEPTH]
    in_focus = measure(layered((False, True, False)), {SUBJECT_MASK: subject_mask_of(SUBJECT)})

    assert reading.reasons == (REASON_SOFTER_LAYER,)
    assert reading.score < in_focus[DEPTH].score


def test_a_shot_with_no_mask_gets_no_word_on_its_subjects_layer() -> None:
    measure = measure_with(planes(*THREE_PLANES))
    shared: Shared = {}

    reading = measure(layered((True, False, False)), shared)[DEPTH]

    assert reading.reasons == ()
    assert reading.score == pytest.approx(1.0)  # its layering alone
    assert DEPTH_BANDS in shared


def test_an_answer_that_is_not_a_map_of_numbers_gives_no_reading() -> None:
    broken = planes(*THREE_PLANES)
    broken[10, 10] = np.nan
    shared: Shared = {}

    assert measure_with(broken)(layered((True, True, True)), shared) == {}
    assert shared == {}


def test_a_tiny_preview_is_measured_without_a_fault() -> None:
    measure = measure_with(planes(*THREE_PLANES))
    shared: Shared = {SUBJECT_MASK: np.full((1, 2), 255, np.uint8)}

    readings = measure(Image.new("RGB", (2, 1), (90, 90, 90)), shared)

    assert set(readings) == {DEPTH}
    assert shared[DEPTH_BANDS].shape == (1, 2)


def test_the_model_sees_the_preview_as_midas_takes_it() -> None:
    session = NearnessSession(flat())
    preview = layered((True, True, True))

    Depth().load([session])(preview, {})

    (fed,) = session.inputs
    assert np.array_equal(fed, midas_input(preview))


# --- never a skip, and the tuning ------------------------------------------------------------


def candidate(shot_id: int, reading: Reading, digest: str) -> Candidate:
    """A sharp frame whose only other reading is its depth."""
    return Candidate(
        shot_id=shot_id,
        signals=(SignalValue(SHARPNESS, 500.0, 0.83), reading.named(DEPTH)),
        proxy_digest=digest,
    )


def test_depth_is_never_a_suggested_skip_by_itself() -> None:
    worst = [
        Reading(0.5, 0.0, (REASON_FLAT,)),
        Reading(0.99, 0.5, (REASON_SOFTER_LAYER,)),
    ]
    tuning = default_tuning()
    heavy = replace(tuning, weights={**tuning.weights, DEPTH: 100.0})

    for used in (tuning, heavy):
        for reading in worst:
            alone = [candidate(1, reading, "a")]
            pair = [candidate(1, reading, "a"), candidate(2, reading, "b")]
            for group in (alone, pair):
                rankings = rank_group(group, used, roll_scales(group))
                assert all(r.suggestion is not Suggestion.REJECT for r in rankings)
                assert all(r.suggestion_reason is None for r in rankings)
                assert rankings[0].suggestion is Suggestion.PICK


def test_a_layered_frame_outranks_a_flat_one_on_depth() -> None:
    group = [
        candidate(1, Reading(0.6, 0.0, (REASON_FLAT,)), "a"),
        candidate(2, Reading(0.99, 1.0), "b"),
    ]

    flat_frame, layers = rank_group(group, default_tuning(), roll_scales(group))

    assert (layers.rank, flat_frame.rank) == (1, 2)


def test_depth_is_a_signal_pass_that_reads_the_mask_and_hands_on_the_bands() -> None:
    model: SignalPass = Depth()

    assert isinstance(model, SignalPass)
    assert signal_pass(model) is model
    assert model.name == DEPTH == "depth"
    assert model.files == (MIDAS_SMALL,)
    assert (model.reads, model.gives) == ((SUBJECT_MASK,), (DEPTH_BANDS,))
    assert [(r.name, r.default_weight) for r in model.readings] == [(DEPTH, DEPTH_WEIGHT)]


def test_it_runs_by_default_after_the_pass_that_gives_the_mask() -> None:
    passes = [signal_pass(model) for model in DEFAULT_MODEL_SIGNALS]
    names = [model.name for model in passes]

    assert names.index(DEPTH) > names.index(SubjectSharpness.name)
    given: set[str] = set()
    for model in passes:
        assert set(model.reads) <= given
        given.update(model.gives)


def test_the_tuning_weighs_it_low() -> None:
    tuned = {signal.name: signal.default_weight for signal in TUNED_SIGNALS}

    assert tuned[DEPTH] == DEPTH_WEIGHT == 0.1
    assert tuned["placement"] > DEPTH_WEIGHT
    assert [r.name for r in readings_of([Depth()])] == [DEPTH]


def test_every_threshold_and_weight_is_a_module_constant() -> None:
    for name in (
        "BAND_MIN_PIXELS",
        "FLAT_SEPARATION",
        "FULL_SEPARATION",
        "FLAT_SHARE",
        "SHARPER_BY",
        "DEPTH_WEIGHT",
    ):
        assert isinstance(getattr(depth, name), int | float)
    assert 0 < FLAT_SEPARATION < FULL_SEPARATION <= 1
    assert 0.5 < FLAT_SHARE < 1


# --- through a run ---------------------------------------------------------------------------


class Opener:
    """Opens U²-Net as one :class:`MaskSession` and MiDaS as one :class:`NearnessSession`."""

    def __init__(
        self, masks: Sequence[NDArray[np.float32]], maps: Sequence[NDArray[np.float32]]
    ) -> None:
        self.masks = masks
        self.maps = maps

    def __call__(self, file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
        if file == U2NET:
            return MaskSession(*self.masks)
        assert file == MIDAS_SMALL
        return NearnessSession(*self.maps)


def test_a_run_stores_the_reading_and_skips_shots_with_nothing_to_read(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # Three photos a minute apart, each its own group, then one with no preview and a video.
    scenes = {
        "layers": (layered((False, True, False), seed=1), planes(*THREE_PLANES)),
        "flat": (layered((False, True, False), seed=11), flat()),
        "soft": (layered((True, False, False), seed=21), planes(*THREE_PLANES)),
    }
    roll = make_roll(
        "2026-12-18_depth_01",
        [
            *(
                jpeg_shot(key, image, at(60 * index))
                for index, (key, (image, _)) in enumerate(scenes.items())
            ),
            raw_shot("unreadable", b"not a RAW file at all" * 50, at(300)),
            video_shot("clip", at(360)),
        ],
    )
    place(settings.models_dir, U2NET, MIDAS_SMALL)
    subject = box_mask(SUBJECT)

    summary = analyse_roll(
        settings,
        catalogue,
        roll.name,
        model_signals=(SubjectSharpness(), Depth()),
        look_alikes=None,
        open_model=Opener([subject], [answer for _, answer in scenes.values()]),
    )

    results = {
        shot.key: catalogue.get_shot_analysis(shot.id) for shot in catalogue.list_shots(roll.id)
    }
    found = {}
    for key in scenes:
        result = results[key]
        assert result is not None
        found[key] = {signal.name: signal for signal in result.signals}.get(DEPTH)
        # Each photo is alone in its group, sharp, and so its pick: no reading makes it a skip.
        assert (result.suggestion, result.suggestion_reason) == (Suggestion.PICK, None)
    layers, one_depth, soft = (found[key] for key in scenes)
    assert layers is not None and one_depth is not None and soft is not None
    assert layers.score > soft.score > one_depth.score
    assert (layers.reasons, one_depth.reasons, soft.reasons) == (
        (),
        (REASON_FLAT,),
        (REASON_SOFTER_LAYER,),
    )
    assert results["flat"] is not None and REASON_FLAT in results["flat"].reasons
    # No preview, and a video: no pass looked at them, and the run finished.
    for key in ("unreadable", "clip"):
        result = results[key]
        assert result is not None
        assert DEPTH not in {signal.name for signal in result.signals}
    assert list(summary.seconds) == ["cheap_pass", SubjectSharpness.name, DEPTH, "total"]


def test_a_run_refuses_depth_before_the_pass_that_gives_the_mask(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    roll = make_roll("2026-12-18_depth_02", [jpeg_shot("a", layered((True, True, True)), at(0))])

    with pytest.raises(ValueError, match=r"'depth' reads the shared result 'subject_mask'"):
        analyse_roll(
            settings,
            catalogue,
            roll.name,
            model_signals=(Depth(), SubjectSharpness()),
            look_alikes=None,
            open_model=Opener([box_mask(None)], [flat()]),
        )


# --- the real model, when it is fetched ------------------------------------------------------


def _real_models() -> Path:
    folder = os.environ.get("IMAGE_ROLL_MODELS_DIR", "").strip()
    assert folder, "the requires_models marker skips this test unless the models are fetched"
    return Path(folder)


@pytest.mark.requires_models
def test_the_real_model_splits_the_portrait_with_its_subject_nearest() -> None:
    models = _real_models()
    subject = SubjectSharpness().load([open_session(U2NET, models, threads=1)])
    measure = Depth().load([open_session(MIDAS_SMALL, models, threads=1)])
    with Image.open(FIXTURES / "open.jpg") as image:
        photo = image.convert("RGB")

    shared: Shared = {}
    subject(photo, shared)
    reading = measure(photo, shared).get(DEPTH)

    assert reading is not None
    assert 0.0 <= reading.score <= 1.0 and 0.0 <= reading.value <= 1.0
    bands = shared[DEPTH_BANDS]
    assert bands.shape == shared[SUBJECT_MASK].shape
    assert set(np.unique(bands)) <= {FOREGROUND, MIDDLE, BACKGROUND}
    # A face close to the camera: MiDaS puts it in the nearest band.
    assert subject_band(bands, np.asarray(shared[SUBJECT_MASK])) == FOREGROUND
