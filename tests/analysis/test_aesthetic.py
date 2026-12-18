"""The aesthetic score: NIMA's input, its reading, and how it ranks (``docs/analysis.md`` §4.5).

No test reads the real ``nima.onnx``. A tiny graph written by hand
(``model_fakes.mean_model``) stands in for it under a real ONNX Runtime session: its output
``score`` is the mean of its input plus an offset, so a test knows what it must give. Every
image is generated.
"""

from __future__ import annotations

import itertools
import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from image_roll.analysis import aesthetic
from image_roll.analysis.aesthetic import (
    AESTHETIC,
    AESTHETIC_HIGH,
    AESTHETIC_LOW,
    AESTHETIC_WEIGHT,
    NIMA_OUTPUT,
    Aesthetic,
    aesthetic_score,
    nima_input,
    read_aesthetic,
)
from image_roll.analysis.model_passes import (
    DEFAULT_MODEL_SIGNALS,
    ModelSignal,
    SignalPass,
    readings_of,
    signal_pass,
)
from image_roll.analysis.models import NIMA, NIMA_EDGE, ModelFile, OnnxSession, open_session
from image_roll.analysis.run import analyse_roll
from image_roll.analysis.scoring import (
    TUNED_SIGNALS,
    Candidate,
    default_tuning,
    rank_group,
    roll_scales,
)
from image_roll.analysis.signals import SHARPNESS
from image_roll.catalogue.analysis_models import SignalValue, Suggestion
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.conftest import MakeRoll, at, jpeg_shot, raw_shot, scene, video_shot
from tests.analysis.model_fakes import mean_model, pinned

#: What the tiny graph adds to its input's mean, which runs from -1 to 1 once normalised: its
#: score so lands between 3.6 and 5.6, across the roll's mapped spread of 4.006 to 5.243.
OFFSET = 4.6


def tiny_nima(folder: Path) -> ModelFile:
    """The tiny graph, written to ``folder`` and pinned there, with NIMA's input and output."""
    data = mean_model(output=NIMA_OUTPUT, offset=OFFSET)
    file = pinned("tiny_nima.onnx", data)
    folder.mkdir(parents=True, exist_ok=True)
    file.path(folder).write_bytes(data)
    return file


def gradient(size: tuple[int, int]) -> Image.Image:
    """A frame whose every pixel differs from its neighbours: red runs across, green down."""
    width, height = size
    x = np.arange(width)[np.newaxis, :] * np.ones((height, 1), dtype=np.int64)
    y = np.arange(height)[:, np.newaxis] * np.ones((1, width), dtype=np.int64)
    pixels = np.stack([x % 256, y % 256, (x + 2 * y) % 256], axis=-1).astype(np.uint8)
    return Image.fromarray(pixels)


def normalised(pixels: np.ndarray) -> np.ndarray:
    """Rows by columns by RGB, as NIMA takes them: NCHW, over 255, less 0.5, over 0.5."""
    scaled = (pixels.astype(np.float64) / 255.0 - 0.5) / 0.5
    return scaled.transpose(2, 0, 1)[np.newaxis]


# --- the signal ------------------------------------------------------------------------------


def test_it_is_a_model_signal_of_nima_with_a_modest_weight() -> None:
    signal: ModelSignal = Aesthetic()

    assert (signal.name, signal.files, signal.default_weight) == (AESTHETIC, (NIMA,), 0.1)
    assert AESTHETIC == "aesthetic"
    assert AESTHETIC_WEIGHT == 0.1
    assert not isinstance(signal, SignalPass)
    assert [reading.name for reading in signal_pass(signal).readings] == [AESTHETIC]
    for name in ("AESTHETIC_LOW", "AESTHETIC_HIGH", "AESTHETIC_WEIGHT"):
        assert isinstance(getattr(aesthetic, name), float)


def test_it_runs_last_by_default_and_the_tuning_weighs_it() -> None:
    assert DEFAULT_MODEL_SIGNALS[-1].name == AESTHETIC
    assert readings_of(DEFAULT_MODEL_SIGNALS)[-1].name == AESTHETIC
    tuned = {signal.name: signal.default_weight for signal in TUNED_SIGNALS}
    assert tuned[AESTHETIC] == AESTHETIC_WEIGHT
    assert default_tuning().weights[AESTHETIC] == AESTHETIC_WEIGHT


# --- NIMA's input ----------------------------------------------------------------------------


def test_a_wide_frame_at_299_px_is_cropped_to_its_centre_and_normalised() -> None:
    # 400 by 299: no resize, and the crop starts at round(101 / 2) = round(50.5) = 50, rounded
    # to even as torchvision's crop rounds it.
    image = gradient((400, 299))

    found = nima_input(image)

    want = normalised(np.asarray(image)[:, 50:349])
    assert found.shape == (1, 3, NIMA_EDGE, NIMA_EDGE)
    assert found.dtype == np.float32
    assert found.flags.c_contiguous
    np.testing.assert_allclose(found, want, atol=1e-6)


def test_a_tall_frame_at_299_px_is_cropped_to_its_centre() -> None:
    # 299 by 402: the crop starts at round(103 / 2) = round(51.5) = 52.
    image = gradient((299, 402))

    np.testing.assert_allclose(
        nima_input(image), normalised(np.asarray(image)[52:351, :]), atol=1e-6
    )


def test_a_larger_frame_has_its_shorter_side_resized_to_299_bilinear() -> None:
    # 600 by 900: the shorter side to 299 and the longer to int(299 * 900 / 600) = 448, then
    # the crop starts at round(149 / 2) = round(74.5) = 74 down.
    image = gradient((600, 900))

    resized = image.resize((299, 448), Image.Resampling.BILINEAR)
    want = normalised(np.asarray(resized)[74:373, :])
    np.testing.assert_allclose(nima_input(image), want, atol=1e-6)


def test_a_flat_grey_frame_of_any_shape_normalises_to_one_value() -> None:
    for size in ((37, 19), (19, 37), (299, 299), (1000, 300)):
        found = nima_input(Image.new("RGB", size, (51, 51, 51)))

        assert found.shape == (1, 3, NIMA_EDGE, NIMA_EDGE)
        np.testing.assert_allclose(found, (51 / 255 - 0.5) / 0.5, atol=1e-6)


def test_a_frame_not_in_rgb_is_taken_as_rgb() -> None:
    grey = Image.new("L", (320, 299), 200)

    np.testing.assert_allclose(nima_input(grey), (200 / 255 - 0.5) / 0.5, atol=1e-6)


# --- the reading ------------------------------------------------------------------------------


def test_the_reading_is_the_graphs_score_on_the_prepared_frame(tmp_path: Path) -> None:
    file = tiny_nima(tmp_path)
    session = open_session(file, tmp_path, threads=1)
    image = scene(7, (480, 320))

    reading = Aesthetic().load([session])(image)

    assert reading is not None
    prepared = nima_input(image)
    (direct,) = session.run([NIMA_OUTPUT], {"image": prepared})
    assert reading.value == pytest.approx(float(direct[0]), abs=1e-4)
    assert reading.value == pytest.approx(float(prepared.mean()) + OFFSET, abs=1e-4)
    assert reading.score == aesthetic_score(reading.value)
    assert reading.reasons == ()


def test_the_score_maps_the_rolls_spread_from_0_to_1_clipped() -> None:
    assert (AESTHETIC_LOW, AESTHETIC_HIGH) == (4.006, 5.243)
    assert aesthetic_score(AESTHETIC_LOW) == 0.0
    assert aesthetic_score(AESTHETIC_HIGH) == 1.0
    assert aesthetic_score((AESTHETIC_LOW + AESTHETIC_HIGH) / 2) == pytest.approx(0.5)
    # NIMA's whole scale, and the real roll's ends: 2.922 and 5.945.
    assert aesthetic_score(1.0) == aesthetic_score(2.922) == 0.0
    assert aesthetic_score(5.945) == aesthetic_score(10.0) == 1.0


def test_the_score_never_falls_as_the_raw_score_rises() -> None:
    values = np.linspace(0.0, 11.0, 2201)
    scores = [aesthetic_score(float(value)) for value in values]

    assert all(0.0 <= score <= 1.0 for score in scores)
    assert all(later >= earlier for earlier, later in itertools.pairwise(scores))
    inside = [s for v, s in zip(values, scores, strict=True) if AESTHETIC_LOW < v < AESTHETIC_HIGH]
    assert all(later > earlier for earlier, later in itertools.pairwise(inside))


def test_a_score_that_is_no_number_is_a_fault() -> None:
    for value in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match="not a finite number"):
            read_aesthetic(value)


# --- never a skip ----------------------------------------------------------------------------


def sharp(value: float = 5000.0) -> SignalValue:
    return SignalValue(SHARPNESS, value, value / (value + 100.0))


def aesthetic_of(value: float) -> SignalValue:
    return read_aesthetic(value).named(AESTHETIC)


def test_the_lowest_aesthetic_score_alone_is_never_a_suggested_skip() -> None:
    worst = Candidate(1, (sharp(), aesthetic_of(1.0)))
    best = Candidate(2, (sharp(), aesthetic_of(10.0)))
    alone = Candidate(3, (aesthetic_of(1.0),))
    tuning = default_tuning()

    ranked = rank_group([worst, best], tuning, roll_scales([worst, best]))
    single = rank_group([alone], tuning, roll_scales([alone]))

    # The aesthetic score orders the group, and the worse frame is no skip, only second.
    assert [(r.rank, r.suggestion, r.suggestion_reason) for r in ranked] == [
        (2, Suggestion.NONE, None),
        (1, Suggestion.PICK, None),
    ]
    assert [(r.rank, r.suggestion, r.suggestion_reason) for r in single] == [
        (1, Suggestion.PICK, None),
    ]


# --- through a run ---------------------------------------------------------------------------


class TinyNimaOpener:
    """Opens the tiny graph, through ``open_session``, wherever the run asks for NIMA."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.file = tiny_nima(folder)
        self.opened: list[str] = []

    def __call__(self, file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
        assert file == NIMA
        self.opened.append(file.name)
        return open_session(self.file, self.folder, threads=threads)


def test_a_run_stores_the_readings_and_skips_shots_with_no_preview(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll, tmp_path: Path
) -> None:
    # One scene three times, darker to lighter, then a shot with no preview and a video.
    shifts = {"dark": -60, "mid": 0, "light": 60}
    roll = make_roll(
        "2026-12-18_aesthetic_01",
        [
            *(
                jpeg_shot(key, scene(5, (480, 320), shift=shift), at(index))
                for index, (key, shift) in enumerate(shifts.items())
            ),
            raw_shot("unreadable", b"not a RAW file at all" * 50, at(60)),
            video_shot("clip", at(120)),
        ],
    )
    # The run checks NIMA's size before it opens anything: a sparse file of that size will do.
    settings.models_dir.mkdir(parents=True, exist_ok=True)
    with NIMA.path(settings.models_dir).open("wb") as stub:
        stub.truncate(NIMA.size)
    opener = TinyNimaOpener(tmp_path / "tiny")

    summary = analyse_roll(
        settings,
        catalogue,
        roll.name,
        model_signals=(Aesthetic(),),
        look_alikes=None,
        open_model=opener,
    )

    assert opener.opened == [NIMA.name]
    results = {
        shot.key: catalogue.get_shot_analysis(shot.id) for shot in catalogue.list_shots(roll.id)
    }
    found = {}
    for key in shifts:
        result = results[key]
        assert result is not None
        named = {signal.name: signal for signal in result.signals}
        found[key] = named[AESTHETIC]
        assert found[key].reasons == ()
        # One scene, lifted: the three are one group. A lower aesthetic score makes no skip.
        assert result.suggestion is not Suggestion.REJECT
        assert result.suggestion_reason is None
    dark, mid, light = (found[key] for key in shifts)
    assert dark.value < mid.value < light.value
    assert dark.score < mid.score < light.score
    assert all(0.0 < reading.score < 1.0 for reading in found.values())
    # No preview, and a video: the pass looked at neither, and the run finished.
    for key in ("unreadable", "clip"):
        result = results[key]
        assert result is not None
        assert AESTHETIC not in {signal.name for signal in result.signals}
    assert list(summary.seconds) == ["cheap_pass", AESTHETIC, "total"]
