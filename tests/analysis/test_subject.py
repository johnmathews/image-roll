"""Subject sharpness: the mask, the floor, the reading, and the signal on a fake U²-Net.

Every test but the last two runs on :class:`tests.analysis.subject_fakes.MaskSession`: no model
file, no ONNX Runtime. The last two run the real U²-Net on a public-domain photo when it is
fetched.
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageFilter

from image_roll.analysis.eyes import CLOSED_EYES
from image_roll.analysis.model_passes import DEFAULT_MODEL_SIGNALS, ModelSignal
from image_roll.analysis.models import U2NET, ModelFile, OnnxSession, open_session
from image_roll.analysis.run import analyse_roll
from image_roll.analysis.scoring import REASON_BLURRY
from image_roll.analysis.signals import (
    FRAME_EDGE,
    REASON_SOFT,
    SHARPNESS,
    Reading,
    Sharpness,
    frame_of,
    laplacian,
    load_frame,
)
from image_roll.analysis.subject import (
    MIN_SUBJECT_AREA,
    SUBJECT_SHARPNESS,
    U2NET_EDGE,
    U2NET_MEAN,
    U2NET_STD,
    SubjectSharpness,
    read_subject,
    soft_on_subject,
    subject_mask,
    u2net_input,
)
from image_roll.catalogue.analysis_models import SignalValue, Suggestion
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.conftest import MakeRoll, at, jpeg_shot
from tests.analysis.model_fakes import place
from tests.analysis.subject_fakes import CENTRE, INSET, PREVIEW, MaskSession, box_mask, scene

FIXTURES = Path(__file__).parents[1] / "fixtures" / "faces"


def measured(preview: Image.Image, mask: np.ndarray) -> Reading | None:
    """The signal's reading of ``preview`` when U²-Net answers ``mask``."""
    measure = SubjectSharpness().load([MaskSession(mask)])
    return measure(preview)


def inside_variance(preview: Image.Image, box: tuple[float, float, float, float]) -> float:
    """The Laplacian variance of the frame's inner pixels inside ``box``, worked out here."""
    grey = frame_of(preview).grey
    height, width = grey.shape
    rows, columns = np.mgrid[0:height, 0:width]
    inside = (
        (columns >= box[0] * width)
        & (columns < box[2] * width)
        & (rows >= box[1] * height)
        & (rows < box[3] * height)
    )
    return float(laplacian(grey)[inside[1:-1, 1:-1]].var())


# --- the floor -------------------------------------------------------------------------------


def test_the_subject_floor_is_the_one_john_picked() -> None:
    assert MIN_SUBJECT_AREA == 0.002


def test_a_mask_with_nothing_in_it_is_no_subject() -> None:
    preview = scene(subject=True, background=True)

    assert measured(preview, box_mask(None)) is None
    # U²-Net's answer is stretched to 0..1 as rembg does: a flat answer stays empty.
    assert measured(preview, box_mask(None, low=0.4)) is None


def test_a_subject_under_the_floor_is_no_subject_and_one_at_it_is() -> None:
    grey = np.asarray(scene(subject=True, background=True, size=(1002, 1002)).convert("L"))
    inner = 1000 * 1000
    at_floor = round(MIN_SUBJECT_AREA * inner)

    def with_pixels(count: int) -> Reading | None:
        subject = np.zeros(grey.shape, bool)
        subject[1:-1, 1:-1].flat[:count] = True
        return read_subject(subject, grey.astype(np.float32))

    assert with_pixels(at_floor - 1) is None
    reading = with_pixels(at_floor)
    assert reading is not None and reading.value > 0


def test_a_frame_too_small_to_measure_has_no_reading() -> None:
    subject = np.ones((2, 2), bool)

    assert read_subject(subject, np.zeros((2, 2), np.float32)) is None


# --- the reading -----------------------------------------------------------------------------


def test_a_sharp_subject_on_a_soft_background_reads_sharp() -> None:
    preview = scene(subject=True, background=False)

    reading = measured(preview, box_mask(CENTRE))

    assert reading is not None
    whole = Sharpness().measure(frame_of(preview))
    assert reading.value == pytest.approx(inside_variance(preview, CENTRE), rel=0.02)
    # The subject is a sixth of the frame, so the whole frame holds a sixth of its detail.
    assert reading.value > 5 * whole.value
    assert reading.score == pytest.approx(reading.value / (reading.value + Sharpness.HALF))
    assert reading.reasons == ()


def test_a_soft_subject_on_a_sharp_background_reads_soft() -> None:
    preview = scene(subject=False, background=True)

    reading = measured(preview, box_mask(INSET))

    assert reading is not None
    whole = Sharpness().measure(frame_of(preview))
    assert reading.value < whole.value / 10
    assert reading.score < Sharpness.SOFT_BELOW
    assert reading.reasons == (REASON_SOFT,)


def test_a_faint_answer_is_stretched_as_rembg_does() -> None:
    preview = scene(subject=True, background=False)

    faint = measured(preview, box_mask(CENTRE, low=0.01, high=0.2))
    full = measured(preview, box_mask(CENTRE))

    assert faint == full


def test_the_mask_is_laid_on_the_frame_the_whole_frame_sharpness_reads() -> None:
    preview = scene(subject=True, background=False)
    frame = frame_of(preview)

    subject = subject_mask(box_mask(CENTRE), frame.image.size)

    assert max(frame.image.size) == FRAME_EDGE
    assert subject.shape == frame.grey.shape
    assert subject.mean() == pytest.approx(0.16, abs=0.01)


def test_a_preview_reduces_to_the_frame_a_cached_preview_loads_as(tmp_path: Path) -> None:
    preview = scene(subject=True, background=True)
    path = tmp_path / "preview.jpg"
    preview.save(path, quality=85)

    with Image.open(path) as opened:
        decoded = opened.convert("RGB")

    assert np.array_equal(frame_of(decoded).grey, load_frame(path).grey)


def test_u2net_is_given_the_preview_as_rembg_prepares_it() -> None:
    preview = Image.new("RGB", PREVIEW, (100, 150, 200))
    session = MaskSession(box_mask(CENTRE))

    SubjectSharpness().load([session])(preview)

    (given,) = session.inputs
    assert given.shape == (1, 3, U2NET_EDGE, U2NET_EDGE)
    assert given.dtype == np.float32
    # Divided by the image's brightest value, then normalised per channel.
    expected = (np.asarray([100, 150, 200]) / 200.0 - U2NET_MEAN) / U2NET_STD
    assert given[0, :, 160, 160] == pytest.approx(expected, abs=1e-5)
    assert np.array_equal(u2net_input(preview), given)


# --- Soft reads the subject when one is found -----------------------------------------------


def soft(name: str, value: float) -> SignalValue:
    score = value / (value + Sharpness.HALF)
    return SignalValue(name, value, score, (REASON_SOFT,) if score < Sharpness.SOFT_BELOW else ())


def test_with_a_subject_the_whole_frame_says_nothing_about_soft() -> None:
    signals = (
        soft(SHARPNESS, 5.0),
        SignalValue("exposure", 0.0, 1.0),
        soft(SUBJECT_SHARPNESS, 900),
    )

    settled = soft_on_subject(signals)

    assert [signal.reasons for signal in settled] == [(), (), ()]
    assert [(signal.name, signal.value) for signal in settled] == [
        (signal.name, signal.value) for signal in signals
    ]


def test_a_soft_subject_says_soft_once() -> None:
    signals = (soft(SHARPNESS, 5.0), soft(SUBJECT_SHARPNESS, 3.0))

    assert [signal.reasons for signal in soft_on_subject(signals)] == [(), (REASON_SOFT,)]


def test_with_no_subject_the_whole_frame_keeps_its_soft() -> None:
    signals = (soft(SHARPNESS, 5.0), SignalValue("exposure", 0.0, 1.0))

    assert soft_on_subject(signals) == signals


# --- the signal ------------------------------------------------------------------------------


def test_subject_sharpness_is_a_model_signal_on_u2net() -> None:
    signal: ModelSignal = SubjectSharpness()

    assert signal.name == SUBJECT_SHARPNESS == "subject_sharpness"
    assert signal.files == (U2NET,)
    assert signal.default_weight == 2.4


def test_subject_sharpness_is_on_by_default_before_closed_eyes() -> None:
    # The order of the sliders mockup: sharpness, exposure, subject sharpness, closed eyes.
    assert [signal.name for signal in DEFAULT_MODEL_SIGNALS] == [SUBJECT_SHARPNESS, CLOSED_EYES]


def test_the_signal_holds_its_session_in_its_measure_only() -> None:
    signal = SubjectSharpness()

    signal.load([MaskSession(box_mask(CENTRE))])

    assert vars(signal) == {}


class MaskOpener:
    """Opens U²-Net as one :class:`MaskSession` answering ``masks`` in turn."""

    def __init__(self, *masks: np.ndarray) -> None:
        self.masks = masks

    def __call__(self, file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
        assert file == U2NET
        return MaskSession(*self.masks)


def test_analyse_suggests_the_frame_with_the_sharper_subject_and_reads_blurry_on_it(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # A burst of three. "background" is the sharpest frame over all, but its subject is soft.
    # "subject" has the sharp subject on a soft background. "nothing" has no subject at all.
    small = (480, 320)
    roll = make_roll(
        "2026-12-01_subject_01",
        [
            jpeg_shot("background", scene(subject=False, background=True, size=small), at(0)),
            jpeg_shot("subject", scene(subject=True, background=False, size=small), at(1)),
            jpeg_shot("nothing", scene(subject=False, background=False, size=small), at(2)),
        ],
    )
    place(settings.models_dir, U2NET)

    analyse_roll(
        settings,
        catalogue,
        roll.name,
        model_signals=(SubjectSharpness(),),
        look_alikes=None,
        open_model=MaskOpener(box_mask(INSET), box_mask(INSET), box_mask(None)),
    )

    results = {
        shot.key: catalogue.get_shot_analysis(shot.id) for shot in catalogue.list_shots(roll.id)
    }
    background, subject, nothing = results["background"], results["subject"], results["nothing"]
    assert background is not None and subject is not None and nothing is not None
    assert subject.suggestion is Suggestion.PICK
    # The soft subject is "Blurry", though the whole frame is the sharpest of the three.
    assert (background.suggestion, background.suggestion_reason) == (
        Suggestion.REJECT,
        REASON_BLURRY,
    )
    assert [signal.name for signal in subject.signals][-1] == SUBJECT_SHARPNESS
    # With no subject the frame has no reading, and the whole frame says "Soft" or "Blurry".
    assert SUBJECT_SHARPNESS not in {signal.name for signal in nothing.signals}
    assert nothing.suggestion_reason == REASON_BLURRY
    # With a sharp subject, the soft whole frame says nothing.
    assert REASON_SOFT not in subject.reasons


# --- the real model, when it is fetched ------------------------------------------------------


def _real_models() -> Path:
    folder = os.environ.get("IMAGE_ROLL_MODELS_DIR", "").strip()
    assert folder, "the requires_models marker skips this test unless the models are fetched"
    return Path(folder)


@pytest.mark.requires_models
def test_the_real_model_finds_the_subject_and_its_blur() -> None:
    measure = SubjectSharpness().load([open_session(U2NET, _real_models(), threads=1)])
    with Image.open(FIXTURES / "open.jpg") as image:
        photo = image.convert("RGB")
    blurred = photo.filter(ImageFilter.GaussianBlur(4))

    sharp, soft_reading = measure(photo), measure(blurred)

    assert sharp is not None and soft_reading is not None, "no subject found in the portrait"
    assert soft_reading.value < sharp.value / 4


@pytest.mark.requires_models
def test_analyse_picks_the_sharp_portrait_with_the_real_model(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    with Image.open(FIXTURES / "open.jpg") as image:
        photo = image.convert("RGB")
    roll = make_roll(
        "2026-12-01_subject_02",
        [
            jpeg_shot("soft", photo.filter(ImageFilter.GaussianBlur(3)), at(0)),
            jpeg_shot("sharp", photo, at(1)),
        ],
    )

    analyse_roll(replace(settings, models_dir_override=_real_models()), catalogue, roll.name)

    results = {
        shot.key: catalogue.get_shot_analysis(shot.id) for shot in catalogue.list_shots(roll.id)
    }
    sharp, blurred = results["sharp"], results["soft"]
    assert sharp is not None and blurred is not None
    assert sharp.suggestion is Suggestion.PICK
    assert SUBJECT_SHARPNESS in {signal.name for signal in sharp.signals}
