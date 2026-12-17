"""Look-alikes: CLIP's input, the embedding pass, and its merges against the harness's.

Every test but the last two runs without a model file or ONNX Runtime: the pass runs on a
session of :class:`EmbeddingSession`, which answers vectors made to order. The last two run the
real CLIP on a public-domain photo when it is fetched.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image, ImageOps

from image_roll.analysis.grouping import Member, difference_hash, group_shots, hamming
from image_roll.analysis.look_alikes import (
    CLIP_OUTPUT,
    LOOK_ALIKES,
    LookAlikes,
    clip_input,
    normalised,
)
from image_roll.analysis.model_passes import DEFAULT_LOOK_ALIKES, ModelPass
from image_roll.analysis.models import (
    CLIP_EDGE,
    CLIP_MEAN,
    CLIP_STD,
    CLIP_VISION,
    open_session,
)
from image_roll.analysis.run import analyse_roll
from image_roll.analysis.scoring import DEFAULT_LOOK_ALIKE_SIMILARITY, DEFAULT_SIMILAR_DISTANCE
from image_roll.catalogue.analysis_models import GroupKind
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from scripts import measure_candidates as mc
from scripts import measure_report as mr
from tests.analysis.conftest import MakeRoll, at, jpeg_shot, scene

FIXTURES = Path(__file__).parents[1] / "fixtures" / "faces"


class EmbeddingSession:
    """Stands in for CLIP's vision tower: answers ``vector`` and notes what it was given."""

    def __init__(self, vector: Sequence[float], *, feed: str = "pixel_values") -> None:
        self.vector = np.asarray(vector, dtype=np.float32)
        self.feed = feed
        #: The output names and the input of each run, in order.
        self.runs: list[tuple[Sequence[str] | None, NDArray[np.float32]]] = []

    def run(self, output_names: Sequence[str] | None, input_feed: Mapping[str, Any]) -> list[Any]:
        (given,) = input_feed.values()
        assert list(input_feed) == [self.feed]
        self.runs.append((output_names, given))
        return [self.vector[np.newaxis]]

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name=self.feed)]

    def get_outputs(self) -> list[Any]:
        return [SimpleNamespace(name="last_hidden_state"), SimpleNamespace(name=CLIP_OUTPUT)]


# --- CLIP's input, as the harness made it -----------------------------------------------------


def harness_preprocessing(tmp_path: Path) -> mc.Preprocessing:
    """The harness's preprocessing, from a config holding the pinned export's values."""
    config = tmp_path / "preprocessor_config.json"
    config.write_text(
        json.dumps(
            {
                "crop_size": {"height": CLIP_EDGE, "width": CLIP_EDGE},
                "do_center_crop": True,
                "do_convert_rgb": True,
                "do_normalize": True,
                "do_rescale": True,
                "do_resize": True,
                "image_mean": list(CLIP_MEAN),
                "image_std": list(CLIP_STD),
                "resample": 3,
                "rescale_factor": 0.00392156862745098,
                "size": {"shortest_edge": CLIP_EDGE},
            }
        )
    )
    return mc.Preprocessing.from_config(config)


@pytest.mark.parametrize("size", [(2048, 1365), (1365, 2048), (640, 640), (301, 225), (225, 999)])
def test_clip_is_given_the_preview_exactly_as_the_harness_measured_it(
    tmp_path: Path, size: tuple[int, int]
) -> None:
    preview = scene(3, size)

    given = clip_input(preview)

    assert given.shape == (1, 3, CLIP_EDGE, CLIP_EDGE)
    assert given.dtype == np.float32
    assert given.flags["C_CONTIGUOUS"]
    assert np.array_equal(given, harness_preprocessing(tmp_path)(preview))


def test_clip_reads_the_centre_of_a_long_preview_scaled_and_normalised() -> None:
    # A wide preview: grey on the left and right thirds, colour in the middle third.
    preview = Image.new("RGB", (900, 300), (128, 128, 128))
    preview.paste((255, 0, 0), (300, 0, 600, 300))

    given = clip_input(preview)

    expected = (np.asarray([255, 0, 0]) / 255.0 - np.asarray(CLIP_MEAN)) / np.asarray(CLIP_STD)
    assert given[0, :, 112, 112] == pytest.approx(expected, abs=1e-5)


# --- the pass --------------------------------------------------------------------------------


def test_an_embedding_is_scaled_to_unit_length() -> None:
    vector = normalised(np.asarray([[3.0, 4.0]], dtype=np.float32))

    assert vector.shape == (2,)
    assert vector.dtype == np.float32
    assert vector.tolist() == pytest.approx([0.6, 0.8])
    assert normalised(np.zeros(3, dtype=np.float32)).tolist() == [0.0, 0.0, 0.0]


def test_look_alikes_is_a_model_pass_on_clip_and_on_by_default() -> None:
    model: ModelPass[NDArray[np.float32]] = LookAlikes()

    assert model.name == LOOK_ALIKES == "look_alikes"
    assert model.files == (CLIP_VISION,)
    assert isinstance(DEFAULT_LOOK_ALIKES, LookAlikes)
    assert DEFAULT_LOOK_ALIKE_SIMILARITY == 0.951


def test_the_pass_asks_for_clips_projected_embedding_and_scales_it() -> None:
    session = EmbeddingSession([0.0, 2.0, 0.0], feed="image")
    preview = scene(1, (800, 600))

    embedding = LookAlikes().load([session])(preview)

    assert embedding.tolist() == [0.0, 1.0, 0.0]
    assert embedding.dtype == np.float32
    ((names, given),) = session.runs
    assert names == [CLIP_OUTPUT] == ["image_embeds"]
    assert np.array_equal(given, clip_input(preview))


def test_the_pass_holds_its_session_in_its_measure_only() -> None:
    model = LookAlikes()

    model.load([EmbeddingSession([1.0])])

    assert vars(model) == {}


# --- the merge rule is the one John marked ---------------------------------------------------


@pytest.mark.parametrize("seed", range(6))
def test_grouping_merges_the_groups_the_harness_merged(seed: int) -> None:
    # Today's groups are bursts. The harness joined two of them when any pair of frames in
    # different groups is at the threshold or above, transitively (scripts/measure_report.py).
    rng = np.random.default_rng(seed)
    count = 120
    centres = rng.normal(size=(15, 24))
    raw = centres[rng.integers(0, 15, size=count)] + rng.normal(scale=0.12, size=(count, 24))
    vectors = (raw / np.linalg.norm(raw, axis=1, keepdims=True)).astype(np.float32)
    clock, times = 0.0, []
    for _ in range(count):
        clock += float(rng.choice([0.5, 1.0, 600.0]))
        times.append(clock)
    today = group_shots(
        [Member(index, at(times[index])) for index in range(count)],
        gap_seconds=2.0,
        max_distance=DEFAULT_SIMILAR_DISTANCE,
        min_similarity=DEFAULT_LOOK_ALIKE_SIMILARITY,
    )
    labels = np.empty(count, dtype=object)
    for number, burst in enumerate(today):
        for index in burst.shot_ids:
            labels[index] = f"g{number}"
    similarity = vectors.astype(np.float64) @ vectors.astype(np.float64).T
    merges = mr._merges(
        similarity, labels[:, None] != labels[None, :], labels, DEFAULT_LOOK_ALIKE_SIMILARITY
    )

    merged = group_shots(
        [Member(index, at(times[index]), embedding=vectors[index]) for index in range(count)],
        gap_seconds=2.0,
        max_distance=DEFAULT_SIMILAR_DISTANCE,
        min_similarity=DEFAULT_LOOK_ALIKE_SIMILARITY,
    )

    assert merges, "the roll has no look-alikes to merge"
    assert len(merged) == len(today) - sum(len(members) - 1 for members, _ in merges)
    joined = {frozenset(members) for members, _ in merges}
    for result in merged:
        names = frozenset(str(labels[index]) for index in result.shot_ids)
        assert len(names) == 1 or names in joined
        assert result.kind is (GroupKind.SIMILAR if len(names) > 1 else result.kind)


# --- the real model, when it is fetched ------------------------------------------------------


def _real_models() -> Path:
    folder = os.environ.get("IMAGE_ROLL_MODELS_DIR", "").strip()
    assert folder, "the requires_models marker skips this test unless the models are fetched"
    return Path(folder)


def _portrait() -> Image.Image:
    with Image.open(FIXTURES / "open.jpg") as image:
        return image.convert("RGB")


@pytest.mark.requires_models
def test_the_real_model_finds_a_mirrored_portrait_alike_and_a_drawn_scene_not() -> None:
    measure = LookAlikes().load([open_session(CLIP_VISION, _real_models(), threads=1)])
    portrait = _portrait()

    original = measure(portrait)
    mirrored = measure(ImageOps.mirror(portrait))
    drawn = measure(scene(1, portrait.size))

    assert float(np.linalg.norm(original)) == pytest.approx(1.0, abs=1e-5)
    assert float(original @ mirrored) >= DEFAULT_LOOK_ALIKE_SIMILARITY
    assert float(original @ drawn) < DEFAULT_LOOK_ALIKE_SIMILARITY


@pytest.mark.requires_models
def test_analyse_groups_a_portrait_with_its_mirror_image_with_the_real_model(
    settings: Settings, catalogue: Catalogue, make_roll: MakeRoll
) -> None:
    # An hour apart, and the mirror image's hash is far from the original's: only CLIP joins
    # them. The drawn scene stays alone.
    portrait = _portrait()
    mirrored = ImageOps.mirror(portrait)
    assert hamming(difference_hash(portrait), difference_hash(mirrored)) > DEFAULT_SIMILAR_DISTANCE
    roll = make_roll(
        "2026-12-01_alike_01",
        [
            jpeg_shot("portrait", portrait, at(0)),
            jpeg_shot("drawn", scene(1, portrait.size), at(3600)),
            jpeg_shot("mirrored", mirrored, at(7200)),
        ],
    )

    summary = analyse_roll(
        replace(settings, models_dir_override=_real_models()), catalogue, roll.name
    )

    keys = {shot.id: shot.key for shot in catalogue.list_shots(roll.id)}
    groups = [
        (group.kind, [keys[shot.shot_id] for shot in group.shots])
        for group in catalogue.list_analysis_groups(roll.id)
    ]
    assert groups == [
        (GroupKind.SIMILAR, ["portrait", "mirrored"]),
        (GroupKind.SINGLE, ["drawn"]),
    ]
    assert LOOK_ALIKES in summary.seconds
