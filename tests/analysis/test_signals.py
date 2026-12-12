"""Signals: what each one measures on a decoded proxy, and the frame they share."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from image_roll.analysis.signals import (
    DEFAULT_SIGNALS,
    EXPOSURE,
    FRAME_EDGE,
    REASON_HIGHLIGHTS,
    REASON_SHADOWS,
    REASON_SOFT,
    SHARPNESS,
    Exposure,
    Frame,
    Reading,
    Sharpness,
    Signal,
    load_frame,
)
from tests.analysis.conftest import blurred, jpeg_bytes, scene, with_white_block


def frame(image: Image.Image) -> Frame:
    return Frame(image)


# --- the frame -----------------------------------------------------------------------------


def test_a_frame_offers_the_image_and_a_greyscale_array() -> None:
    picture = scene(1)

    subject = frame(picture)

    assert subject.image.mode == "RGB"
    assert subject.grey.shape == (picture.height, picture.width)
    assert subject.grey.dtype == np.float32
    assert 0.0 <= float(subject.grey.min()) <= float(subject.grey.max()) <= 255.0
    assert subject.grey is subject.grey  # computed once


def test_load_frame_reduces_a_cached_preview_and_closes_the_file(tmp_path: Path) -> None:
    path = tmp_path / "preview.jpg"
    path.write_bytes(jpeg_bytes(scene(2, (2048, 1366))))

    loaded = load_frame(path)

    assert loaded.image.mode == "RGB"
    assert max(loaded.image.size) == FRAME_EDGE == 1024
    assert loaded.image.size == (1024, 683)
    path.unlink()  # nothing holds the file open
    assert loaded.grey.shape == (683, 1024)


def test_load_frame_never_enlarges_a_small_preview(tmp_path: Path) -> None:
    path = tmp_path / "preview.jpg"
    path.write_bytes(jpeg_bytes(scene(2, (200, 120))))

    assert load_frame(path).image.size == (200, 120)


# --- sharpness -----------------------------------------------------------------------------


def test_sharpness_falls_as_the_blur_grows() -> None:
    picture = scene(3)
    signal = Sharpness()

    readings = [
        signal.measure(frame(image))
        for image in (picture, blurred(picture, 1.0), blurred(picture, 2.0), blurred(picture, 4.0))
    ]

    values = [reading.value for reading in readings]
    scores = [reading.score for reading in readings]
    assert values == sorted(values, reverse=True)
    assert scores == sorted(scores, reverse=True)
    assert len(set(scores)) == 4
    assert all(0.0 <= score <= 1.0 for score in scores)
    assert scores[0] > 0.9
    assert scores[-1] < 0.05


def test_sharpness_names_a_soft_frame_and_says_nothing_about_a_sharp_one() -> None:
    picture = scene(3)
    signal = Sharpness()

    assert signal.measure(frame(picture)).reasons == ()
    assert signal.measure(frame(blurred(picture, 4.0))).reasons == (REASON_SOFT,)
    assert REASON_SOFT == "Frame soft"


def test_sharpness_of_a_flat_frame_is_zero() -> None:
    reading = Sharpness().measure(frame(Image.new("RGB", (64, 48), (128, 128, 128))))

    assert reading == Reading(value=0.0, score=0.0, reasons=(REASON_SOFT,))


@pytest.mark.parametrize("size", [(1, 1), (2, 2), (2, 40), (40, 2)])
def test_sharpness_of_a_frame_too_small_to_measure_is_zero(size: tuple[int, int]) -> None:
    reading = Sharpness().measure(frame(Image.new("RGB", size, (200, 10, 10))))

    assert reading.value == 0.0
    assert reading.score == 0.0


def test_the_sharpness_value_is_the_variance_of_the_laplacian() -> None:
    pixels = np.zeros((5, 5), dtype=np.uint8)
    pixels[2, 2] = 100
    picture = Image.fromarray(pixels).convert("RGB")
    # The 3 by 3 interior of the Laplacian: -400 in the middle, 100 at its four neighbours.
    interior = np.array([[0, 100, 0], [100, -400, 100], [0, 100, 0]], dtype=np.float64)

    reading = Sharpness().measure(frame(picture))

    assert reading.value == pytest.approx(float(interior.var()), rel=1e-4)
    assert reading.score == pytest.approx(reading.value / (reading.value + 100.0))


# --- exposure ------------------------------------------------------------------------------


def test_exposure_of_a_frame_with_nothing_clipped_is_perfect() -> None:
    reading = Exposure().measure(frame(scene(4)))

    assert reading == Reading(value=0.0, score=1.0, reasons=())


def test_exposure_counts_blown_highlights() -> None:
    reading = Exposure().measure(frame(with_white_block(scene(4), 0.25)))

    assert reading.value == pytest.approx(0.25, abs=0.01)
    assert reading.score == pytest.approx(0.5, abs=0.02)
    assert reading.reasons == (REASON_HIGHLIGHTS,)
    assert REASON_HIGHLIGHTS == "Highlights clipped"


def test_exposure_counts_crushed_shadows() -> None:
    dark = scene(4)
    dark.paste((0, 0, 0), (0, 0, dark.width * 3 // 10, dark.height))

    reading = Exposure().measure(frame(dark))

    assert reading.value == pytest.approx(0.30, abs=0.01)
    assert reading.reasons == (REASON_SHADOWS,)
    assert REASON_SHADOWS == "Shadows crushed"


def test_a_few_clipped_pixels_lower_the_score_without_a_reason() -> None:
    picture = scene(4)
    picture.paste((255, 255, 255), (0, 0, picture.width // 50, picture.height))  # 2% white
    picture.paste(
        (0, 0, 0), (picture.width // 2, 0, picture.width * 6 // 10, picture.height)
    )  # 10%

    reading = Exposure().measure(frame(picture))

    assert reading.reasons == ()
    assert 0.7 < reading.score < 0.8


def test_exposure_names_both_ends_and_its_score_stops_at_zero() -> None:
    picture = Image.new("RGB", (100, 100), (255, 255, 255))
    picture.paste((0, 0, 0), (0, 0, 40, 100))

    reading = Exposure().measure(frame(picture))

    assert reading.value == pytest.approx(1.0)
    assert reading.score == 0.0
    assert reading.reasons == (REASON_HIGHLIGHTS, REASON_SHADOWS)


# --- the set of signals --------------------------------------------------------------------


def test_the_default_signals_are_sharpness_and_exposure() -> None:
    assert [signal.name for signal in DEFAULT_SIGNALS] == [SHARPNESS, EXPOSURE]
    assert (SHARPNESS, EXPOSURE) == ("sharpness", "exposure")
    assert [signal.default_weight for signal in DEFAULT_SIGNALS] == [0.8, 0.2]


def test_any_object_with_a_name_a_weight_and_measure_is_a_signal() -> None:
    class Redness:
        name = "redness"
        default_weight = 0.5

        def measure(self, frame: Frame) -> Reading:
            red = float(np.asarray(frame.image)[..., 0].mean()) / 255.0
            return Reading(value=red, score=red, reasons=("Very red",) if red > 0.9 else ())

    signal: Signal = Redness()

    reading = signal.measure(frame(Image.new("RGB", (8, 8), (255, 0, 0))))

    assert reading == Reading(value=1.0, score=1.0, reasons=("Very red",))
