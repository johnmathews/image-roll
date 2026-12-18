"""The demo roll's made-up composition overlays (``image_roll.demo.overlay``)."""

from __future__ import annotations

from pathlib import PurePosixPath

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.analysis.depth import DEPTH_BANDS
from image_roll.analysis.detection import DETECTIONS, Role, unpack
from image_roll.analysis.preview import OVERLAY_PARTS, overlay_path
from image_roll.analysis.subject import MASK_EDGE, SUBJECT_MASK
from image_roll.catalogue.models import ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo.build import DEMO_SHOTS
from image_roll.demo.overlay import NO_OVERLAY, demo_overlay
from image_roll.demo.scenes import SCENES

PICTURED = {"RAW+JPG", "JPG", "HEIC"}


def overlays_of(settings: Settings) -> dict[str, bool]:
    """Each shot's file stem, and whether it has an overlay file."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        (roll,) = catalogue.list_rolls()
        return {
            PurePosixPath(shot.key).name: overlay_path(settings, catalogue, shot.id) is not None
            for shot in catalogue.list_shots(roll.id)
        }


def test_every_photo_but_the_mountain_has_an_overlay(demo: Settings) -> None:
    found = overlays_of(demo)

    with Catalogue.open(demo.catalogue_db) as catalogue:
        (roll,) = catalogue.list_rolls()
        shapes = {PurePosixPath(s.key).name: s.shape for s in catalogue.list_shots(roll.id)}
    for planned in DEMO_SHOTS:
        photo = shapes[planned.stem] in (
            ShotShape.RAW_RENDERED,
            ShotShape.RENDERED,
            ShotShape.LIVE_PHOTO,
        )
        expected = photo and planned.scene not in NO_OVERLAY
        assert found[planned.stem] == expected, planned.stem
    assert sum(found.values()) >= 30
    # The roll keeps one photo with no overlay, for the app's "no overlay" state.
    assert any(not found[p.stem] and shapes[p.stem] is ShotShape.RENDERED for p in DEMO_SHOTS)


@pytest.mark.parametrize("scene", sorted(set(SCENES) - NO_OVERLAY))
def test_each_scene_has_every_part_and_its_maps_lie_cell_on_cell(scene: str) -> None:
    parts = demo_overlay(scene, 0, portrait=scene == "forest")

    assert set(parts) == set(OVERLAY_PARTS)
    mask, bands = parts[SUBJECT_MASK], parts[DEPTH_BANDS]
    assert mask.shape == bands.shape and max(mask.shape) == MASK_EDGE
    assert int(mask.max()) >= 128
    assert set(np.unique(bands).tolist()) <= {0, 1, 2}
    found = unpack(parts[DETECTIONS])
    if found:
        assert sum(each.role is Role.SUBJECT for each in found) == 1


def test_a_scene_with_no_plan_has_no_overlay() -> None:
    assert demo_overlay("mountain", 0) == {}
    assert demo_overlay("no such scene", 0) == {}


def test_the_forest_trunk_meets_the_top_and_bottom_edges() -> None:
    mask = demo_overlay("forest", 0, portrait=True)[SUBJECT_MASK]
    assert mask.shape[0] > mask.shape[1]
    assert mask[0].max() >= 128 and mask[-1].max() >= 128


def test_a_shift_moves_the_subject() -> None:
    still = demo_overlay("street", 0)[SUBJECT_MASK]
    moved = demo_overlay("street", 40)[SUBJECT_MASK]
    assert middle(moved) > middle(still)


def middle(mask: NDArray[np.generic]) -> float:
    """The mean column of the subject's cells."""
    return float(np.flatnonzero(np.asarray(mask).max(axis=0) >= 128).mean())
