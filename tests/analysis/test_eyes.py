"""Closed eyes: which faces are judged, the reading, and the signal on fake face models.

Every test but the last runs on :mod:`tests.analysis.face_fakes`: no model file, no ONNX
Runtime. The last runs the real models on two public-domain photos when they are fetched.
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path

import pytest
from PIL import Image

from image_roll.analysis import eyes
from image_roll.analysis.eyes import (
    BLINK_THRESHOLD,
    CLOSED_EYES,
    MIN_FACE_WIDTH,
    PITCH_CUTOFF,
    REASON_EYES_CLOSED,
    ClosedEyes,
    read_eyes,
)
from image_roll.analysis.faces import Face, HeadPose
from image_roll.analysis.model_passes import DEFAULT_MODEL_SIGNALS, ModelSignal
from image_roll.analysis.models import (
    FACE_BLENDSHAPES,
    FACE_DETECTOR,
    FACE_LANDMARKS,
    open_session,
)
from image_roll.analysis.run import analyse_roll
from image_roll.analysis.signals import Reading
from image_roll.catalogue.analysis_models import Suggestion
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from tests.analysis.conftest import MakeRoll, at, jpeg_shot
from tests.analysis.face_fakes import FaceModels, Posed

PREVIEW = (2048, 1365)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "faces"


def face(
    blink: float = 0.05, *, width: float = 300.0, pitch: float = 0.0, other_eye: float = 0.0
) -> Face:
    return Face(
        box=(100.0, 100.0, width, width * 1.4),
        blink_left=blink,
        blink_right=other_eye,
        head=HeadPose(yaw=0.0, pitch=pitch, roll=0.0),
    )


def measured(*posed: Posed) -> Reading | None:
    """The signal's reading of a grey preview holding ``posed``, through fake sessions."""
    models = FaceModels(PREVIEW, posed)
    measure = ClosedEyes().load(models.sessions)
    return measure(Image.new("RGB", PREVIEW, (120, 120, 120)))


# --- which faces are judged ------------------------------------------------------------------


def test_the_thresholds_are_the_ones_john_picked() -> None:
    assert (BLINK_THRESHOLD, PITCH_CUTOFF, MIN_FACE_WIDTH) == (0.5, 10.0, 160.0)


def test_a_frame_with_no_face_has_no_reading() -> None:
    assert read_eyes([]) is None
    assert measured() is None


def test_a_face_narrower_than_the_minimum_is_not_judged() -> None:
    assert read_eyes([face(0.9, width=MIN_FACE_WIDTH - 1)]) is None
    assert read_eyes([face(0.9, width=MIN_FACE_WIDTH)]) is not None
    assert measured(Posed((500, 500), 120, blink=(0.9, 0.9))) is None


def test_a_face_tipped_down_to_the_cutoff_is_not_judged_and_one_tipped_up_is() -> None:
    assert read_eyes([face(0.9, pitch=PITCH_CUTOFF)]) is None
    assert read_eyes([face(0.9, pitch=PITCH_CUTOFF - 0.1)]) is not None
    assert measured(Posed((500, 500), 300, pitch=20, blink=(0.9, 0.9))) is None
    # Tipped up: the eyelids do not drop, so the blink score still counts.
    tipped_up = measured(Posed((500, 500), 300, pitch=-20, blink=(0.9, 0.9)))
    assert tipped_up is not None and tipped_up.reasons == (REASON_EYES_CLOSED,)


# --- the reading -----------------------------------------------------------------------------


def test_open_eyes_score_high_with_no_reason() -> None:
    reading = measured(Posed((800, 600), 300, blink=(0.1, 0.2)))

    assert reading is not None
    assert reading.value == pytest.approx(0.2)
    assert reading.score == pytest.approx(0.8)
    assert reading.reasons == ()


def test_shut_eyes_score_low_and_say_eyes_closed() -> None:
    reading = measured(Posed((800, 600), 300, blink=(0.82, 0.78)))

    assert reading is not None
    assert reading.value == pytest.approx(0.82)
    assert reading.score == pytest.approx(0.18)
    assert reading.reasons == ("Eyes closed",)


def test_one_shut_eye_is_enough_and_the_threshold_itself_counts_as_shut() -> None:
    assert read_eyes([face(0.0, other_eye=BLINK_THRESHOLD)]) == Reading(
        BLINK_THRESHOLD, 1 - BLINK_THRESHOLD, (REASON_EYES_CLOSED,)
    )
    just_open = read_eyes([face(BLINK_THRESHOLD - 0.01)])
    assert just_open is not None and just_open.reasons == ()


def test_several_faces_say_how_many_of_them_have_their_eyes_shut() -> None:
    reading = measured(
        Posed((200, 400), 250, blink=(0.05, 0.1), score=0.95),
        Posed((600, 400), 250, blink=(0.7, 0.75), score=0.94),
        Posed((1000, 400), 250, blink=(0.2, 0.1), score=0.93),
        Posed((1400, 400), 250, blink=(0.6, 0.55), score=0.92),
        Posed((1800, 400), 250, blink=(0.3, 0.3), score=0.91),
    )

    assert reading is not None
    assert reading.reasons == ("Eyes closed (2 of 5 faces)",)
    assert reading.value == pytest.approx(0.75)  # the worst of the five
    assert reading.score == pytest.approx(0.25)


def test_only_judged_faces_are_counted_and_set_the_value() -> None:
    reading = read_eyes(
        [
            face(0.1),
            face(0.6),
            face(0.95, pitch=25),  # looking down: not judged
            face(0.99, width=100),  # too small: not judged
        ]
    )

    assert reading is not None
    assert (reading.value, reading.reasons) == (0.6, ("Eyes closed (1 of 2 faces)",))
    assert reading.score == pytest.approx(0.4)


def test_several_faces_with_open_eyes_have_no_reason() -> None:
    reading = read_eyes([face(0.1), face(0.3)])

    assert reading is not None and reading.reasons == () and reading.value == 0.3


def test_the_score_stays_between_0_and_1() -> None:
    reading = read_eyes([face(1.2)])

    assert reading is not None and reading.score == 0.0


# --- the signal ------------------------------------------------------------------------------


def test_closed_eyes_is_a_model_signal_on_the_three_face_models() -> None:
    signal: ModelSignal = ClosedEyes()

    assert signal.name == CLOSED_EYES == "closed_eyes"
    assert signal.default_weight == 0.1
    assert signal.files == (FACE_DETECTOR, FACE_LANDMARKS, FACE_BLENDSHAPES)


def test_closed_eyes_is_on_by_default() -> None:
    assert CLOSED_EYES in [signal.name for signal in DEFAULT_MODEL_SIGNALS]


def test_the_signal_holds_its_sessions_in_its_measure_only() -> None:
    signal = ClosedEyes()
    models = FaceModels(PREVIEW)

    signal.load(models.sessions)

    assert not any(isinstance(value, FaceModels) for value in vars(signal).values())
    assert vars(signal) == {}


# --- the real models, when they are fetched --------------------------------------------------


def _real_models() -> Path | None:
    folder = os.environ.get("IMAGE_ROLL_MODELS_DIR", "").strip()
    return Path(folder) if folder else None


@pytest.mark.requires_models
@pytest.mark.parametrize(("photo", "shut"), [("open.jpg", False), ("shut.jpg", True)])
def test_the_real_models_tell_open_eyes_from_shut_ones(photo: str, shut: bool) -> None:
    directory = _real_models()
    assert directory is not None
    sessions = [open_session(file, directory, threads=1) for file in ClosedEyes.files]
    measure = ClosedEyes().load(sessions)
    with Image.open(FIXTURES / photo) as image:
        reading = measure(image.convert("RGB"))

    assert reading is not None, f"no face judged in {photo}"
    assert (reading.value >= eyes.BLINK_THRESHOLD) is shut
    assert reading.reasons == ((REASON_EYES_CLOSED,) if shut else ())


@pytest.mark.requires_models
def test_analyse_suggests_skipping_the_shut_frame_with_the_real_models(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    directory = _real_models()
    assert directory is not None
    with Image.open(FIXTURES / "open.jpg") as open_eyes, Image.open(FIXTURES / "shut.jpg") as shut:
        roll = make_roll(
            "2026-12-01_faces_01",
            [
                jpeg_shot("open", open_eyes.convert("RGB"), at(0)),
                jpeg_shot("shut", shut.convert("RGB"), at(600)),
            ],
        )

    # The default model signals, closed eyes among them, on the fetched models.
    analyse_roll(replace(settings, models_dir_override=directory), catalogue, roll.name)

    results = {
        shot.key: catalogue.get_shot_analysis(shot.id) for shot in catalogue.list_shots(roll.id)
    }
    opened, closed = results["open"], results["shut"]
    assert opened is not None and closed is not None
    assert CLOSED_EYES in {signal.name for signal in closed.signals}
    assert (closed.suggestion, closed.suggestion_reason) == (Suggestion.REJECT, "Eyes closed")
    assert opened.suggestion is Suggestion.PICK
    (eyes_open,) = [signal for signal in opened.signals if signal.name == CLOSED_EYES]
    assert eyes_open.reasons == ()
