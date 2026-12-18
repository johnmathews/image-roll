"""``GET /api/shots/{id}/overlay``: what the composition overlay draws, traced on the server.

The demo roll's photos carry made-up overlays (``image_roll.demo.overlay``), except the
mountain's, which stands for a shot analysed before the overlay was kept. ``docs/api.md`` §4.17.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from numpy.typing import NDArray

from image_roll.analysis.depth import DEPTH_BANDS
from image_roll.analysis.detection import DETECTIONS, Box, Detected, Role, pack
from image_roll.analysis.preview import overlay_path, write_overlay
from image_roll.analysis.subject import SUBJECT_MASK
from image_roll.catalogue.models import Shot, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.web.app import create_app
from image_roll.web.overlay import (
    contours,
    depth_of,
    edges_of,
    objects_of,
    overlay_payload,
    simplified,
    subject_of,
)
from tests.web.support import error_of, shots_of

PAYLOAD_KEYS = {"aspect", "objects", "subject", "depth"}


def shot_named(settings: Settings, stem: str) -> Shot:
    return next(shot for shot in shots_of(settings) if shot.key.rsplit("/", 1)[-1] == stem)


def file_of(settings: Settings, shot: Shot) -> Path:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        path = overlay_path(settings, catalogue, shot.id)
    assert path is not None
    return path


def points_of(lines: list[list[list[float]]]) -> list[list[float]]:
    return [point for line in lines for point in line]


# --- the endpoint ----------------------------------------------------------------------------


def test_a_photo_with_an_overlay_gets_its_boxes_outline_and_bands(
    reader: TestClient, shared: Settings
) -> None:
    # The cafe's sharpest frame: a diner, a table beside them, an umbrella and a second diner.
    shot = shot_named(shared, "DEMO0032")

    response = reader.get(f"/api/shots/{shot.id}/overlay")

    assert response.status_code == 200
    overlay = response.json()["overlay"]
    assert set(overlay) == PAYLOAD_KEYS
    assert overlay["aspect"] == pytest.approx(1.5, abs=0.05)
    assert [(each["name"], each["role"]) for each in overlay["objects"]] == [
        ("person", "subject"),
        ("diningtable", "supporting"),
        ("umbrella", "competing"),
        ("person", "competing"),
    ]
    for each in overlay["objects"]:
        assert set(each) == {"left", "top", "right", "bottom", "name", "role"}
        assert 0 <= each["left"] < each["right"] <= 1 and 0 <= each["top"] < each["bottom"] <= 1
    subject = overlay["subject"]
    assert set(subject) == {"outlines", "box", "edges"}
    assert len(subject["outlines"]) == 1 and subject["outlines"][0][0] == subject["outlines"][0][-1]
    assert all(0 <= x <= 1 and 0 <= y <= 1 for x, y in points_of(subject["outlines"]))
    left, top, right, bottom = subject["box"]
    assert left < 0.27 < right and top < 0.7 < bottom
    assert subject["edges"] == []
    depth = overlay["depth"]
    assert set(depth) == {"lines", "bands", "regions"}
    assert [band["band"] for band in depth["bands"]] == ["foreground", "middle", "background"]
    assert [region["band"] for region in depth["regions"]] == [
        "foreground",
        "middle",
        "background",
    ]
    for region in depth["regions"]:
        assert set(region) == {"band", "outlines"}
        assert region["outlines"] and all(each[0] == each[-1] for each in region["outlines"])
    assert sum(band["share"] for band in depth["bands"]) == pytest.approx(1, abs=0.001)
    assert [band["subject"] for band in depth["bands"]] == [False, True, False]
    assert len(depth["lines"]) == 2
    # Small enough to fetch on every move: about 2 KB with the regions.
    assert len(response.content) < 4096


def test_a_subject_at_the_edge_says_which_side_and_where(
    reader: TestClient, shared: Settings
) -> None:
    # The forest: an upright photo whose trunk runs from the top edge to the bottom.
    shot = shot_named(shared, "DEMO0019")

    overlay = reader.get(f"/api/shots/{shot.id}/overlay").json()["overlay"]

    assert overlay["aspect"] == pytest.approx(2 / 3, abs=0.05)
    assert [edge["side"] for edge in overlay["subject"]["edges"]] == ["top", "bottom"]
    for edge in overlay["subject"]["edges"]:
        assert 0.45 < edge["from"] < edge["to"] < 0.7
    assert overlay["objects"] == []


@pytest.mark.parametrize(
    ("stem", "why"),
    [
        ("IMG_0002", "the mountain: analysed with no overlay kept"),
        ("DEMO0018", "a video, with a poster"),
        ("DEMO0008", "a RAW alone, with no preview"),
        ("INDEX", "a file of no known type"),
    ],
)
def test_a_shot_with_no_overlay_answers_null_not_an_error(
    reader: TestClient, shared: Settings, stem: str, why: str
) -> None:
    shot = shot_named(shared, stem)

    response = reader.get(f"/api/shots/{shot.id}/overlay")

    assert response.status_code == 200, why
    assert response.json() == {"overlay": None}


def test_a_video_never_has_an_overlay(reader: TestClient, shared: Settings) -> None:
    video = next(shot for shot in shots_of(shared) if shot.shape is ShotShape.VIDEO)
    assert reader.get(f"/api/shots/{video.id}/overlay").json() == {"overlay": None}


def test_deleting_the_file_leaves_the_shot_with_no_overlay(
    client: TestClient, dataset: Settings
) -> None:
    shot = shot_named(dataset, "DEMO0032")
    path = file_of(dataset, shot)
    path.unlink()

    assert client.get(f"/api/shots/{shot.id}/overlay").json() == {"overlay": None}
    # The preview is still served.
    assert client.get(f"/api/shots/{shot.id}/preview").status_code == 200


def test_a_damaged_file_is_no_overlay(client: TestClient, dataset: Settings) -> None:
    shot = shot_named(dataset, "DEMO0032")
    file_of(dataset, shot).write_bytes(b"not an archive")

    assert client.get(f"/api/shots/{shot.id}/overlay").json() == {"overlay": None}


def test_a_file_that_leads_outside_the_cache_is_not_read(
    client: TestClient, dataset: Settings, tmp_path: Path
) -> None:
    shot = shot_named(dataset, "DEMO0032")
    path = file_of(dataset, shot)
    elsewhere = tmp_path / "elsewhere.npz"
    elsewhere.write_bytes(path.read_bytes())
    path.unlink()
    path.symlink_to(elsewhere)

    assert client.get(f"/api/shots/{shot.id}/overlay").json() == {"overlay": None}


def test_a_file_with_one_part_answers_that_part_alone(
    client: TestClient, dataset: Settings
) -> None:
    shot = shot_named(dataset, "DEMO0032")
    with Catalogue.open(dataset.catalogue_db) as catalogue:
        result = catalogue.get_shot_analysis(shot.id)
        roll = catalogue.get_roll_by_id(shot.roll_id)
    assert result is not None and result.source_sha256 is not None
    write_overlay(dataset, roll.name, result.source_sha256, {DEPTH_BANDS: bands()})

    overlay = client.get(f"/api/shots/{shot.id}/overlay").json()["overlay"]

    assert overlay["objects"] is None and overlay["subject"] is None
    assert [band["subject"] for band in overlay["depth"]["bands"]] == [False, False, False]


def test_an_unknown_shot_is_a_404(reader: TestClient) -> None:
    error_of(reader.get("/api/shots/999999/overlay"), 404, "unknown_shot")


def test_the_overlay_needs_a_session(shared: Settings) -> None:
    shot = shot_named(shared, "DEMO0032")
    with TestClient(create_app(shared, static_dir=None), base_url="http://127.0.0.1:8420") as app:
        error_of(app.get(f"/api/shots/{shot.id}/overlay"), 401, "login_required")


# --- what is traced --------------------------------------------------------------------------


def square_mask(
    rows: slice, columns: slice, shape: tuple[int, int] = (40, 60)
) -> NDArray[np.uint8]:
    mask = np.zeros(shape, dtype=np.uint8)
    mask[rows, columns] = 255
    return mask


def bands(shape: tuple[int, int] = (40, 60)) -> NDArray[np.uint8]:
    labels = np.full(shape, 1, dtype=np.uint8)
    labels[:10] = 2
    labels[30:] = 0
    return labels


def test_a_square_subject_is_one_closed_outline_round_its_cells() -> None:
    subject = subject_of(square_mask(slice(10, 20), slice(30, 45)))

    (outline,) = subject["outlines"]
    assert outline[0] == outline[-1]
    xs = [x for x, _ in outline]
    ys = [y for _, y in outline]
    # Each cell stands at its centre, so the outline crosses halfway between cells.
    assert min(xs) == pytest.approx(30 / 60, abs=0.01) and max(xs) == pytest.approx(
        45 / 60, abs=0.01
    )
    assert min(ys) == pytest.approx(10 / 40, abs=0.02) and max(ys) == pytest.approx(
        20 / 40, abs=0.02
    )
    # A square needs few points once the straight runs are dropped.
    assert len(outline) <= 12
    assert subject["box"] == [0.5, 0.25, 0.75, 0.5]
    assert subject["edges"] == []


def test_a_subject_on_the_right_edge_is_closed_along_it_and_names_the_side() -> None:
    subject = subject_of(square_mask(slice(5, 35), slice(50, 60)))

    (outline,) = subject["outlines"]
    assert max(x for x, _ in outline) == 1.0
    assert subject["edges"] == [{"side": "right", "from": 0.125, "to": 0.875}]


def test_every_side_and_every_stretch_is_listed() -> None:
    cells = np.zeros((4, 6), dtype=bool)
    cells[0, 1:3] = cells[0, 4] = True
    cells[:, 0] = True
    cells[3, 5] = True

    assert edges_of(cells) == [
        {"side": "top", "from": 0.0, "to": 0.5},
        {"side": "top", "from": 0.6667, "to": 0.8333},
        {"side": "right", "from": 0.75, "to": 1.0},
        {"side": "bottom", "from": 0.0, "to": 0.1667},
        {"side": "bottom", "from": 0.8333, "to": 1.0},
        {"side": "left", "from": 0.0, "to": 1.0},
    ]


def test_a_mask_with_no_subject_cell_has_no_outline() -> None:
    assert subject_of(np.full((40, 60), 100, dtype=np.uint8)) == {
        "outlines": [],
        "box": None,
        "edges": [],
    }


def test_two_subjects_are_two_outlines() -> None:
    mask = square_mask(slice(5, 15), slice(5, 15)) | square_mask(slice(20, 30), slice(40, 50))
    assert len(subject_of(mask)["outlines"]) == 2


def test_the_band_lines_run_edge_to_edge_and_each_band_has_its_share_and_place() -> None:
    labels = bands()
    mask = square_mask(slice(15, 25), slice(20, 30))

    depth = depth_of(labels, mask)

    assert len(depth["lines"]) == 2
    for line in depth["lines"]:
        assert {line[0][0], line[-1][0]} == {0.0, 1.0}
    heights = sorted(round(y, 2) for line in depth["lines"] for _, y in line)
    assert heights[0] == pytest.approx(0.25, abs=0.01) and heights[-1] == pytest.approx(
        0.75, abs=0.01
    )
    assert depth["bands"] == [
        {"band": "foreground", "share": 0.25, "top": 0.75, "subject": False},
        {"band": "middle", "share": 0.5, "top": 0.25, "subject": True},
        {"band": "background", "share": 0.25, "top": 0.0, "subject": False},
    ]


def test_with_the_middle_band_empty_the_line_is_traced_once_and_the_band_left_out() -> None:
    labels = np.full((40, 60), 2, dtype=np.uint8)
    labels[25:] = 0

    depth = depth_of(labels, None)

    assert len(depth["lines"]) == 1
    assert [band["band"] for band in depth["bands"]] == ["foreground", "background"]
    assert all(band["subject"] is False for band in depth["bands"])


def test_a_band_never_most_of_a_row_is_placed_at_its_first_cell() -> None:
    labels = np.full((40, 60), 2, dtype=np.uint8)
    labels[20:24, 50:56] = 0

    (foreground, _background) = depth_of(labels, None)["bands"]

    assert foreground["band"] == "foreground" and foreground["top"] == 0.5


def test_only_the_subjects_the_supporting_and_the_competing_boxes_are_drawn() -> None:
    packed = pack(
        [
            Detected(Box(0.1, 0.1, 0.4, 0.9, 0.9, 0), Role.SUBJECT),
            Detected(Box(0.4, 0.6, 0.5, 0.9, 0.8, 16), Role.SUPPORTING),
            Detected(Box(0.6, 0.1, 0.9, 0.5, 0.7, 2), Role.COMPETING),
            Detected(Box(0.95, 0.1, 0.97, 0.12, 0.6, 41), Role.MINOR),
            Detected(Box(0.0, 0.0, 0.1, 0.1, 0.6, 1), None),
        ]
    )

    assert [(each["name"], each["role"]) for each in objects_of(packed)] == [
        ("person", "subject"),
        ("dog", "supporting"),
        ("car", "competing"),
    ]


def test_a_payload_names_a_missing_part_as_null() -> None:
    assert overlay_payload({SUBJECT_MASK: square_mask(slice(1, 3), slice(1, 3))}) == {
        "aspect": 1.5,
        "objects": None,
        "subject": subject_of(square_mask(slice(1, 3), slice(1, 3))),
        "depth": None,
    }
    assert overlay_payload({DETECTIONS: pack([])})["aspect"] is None


def test_marching_squares_keeps_two_facing_corners_apart_by_the_middle() -> None:
    # Two corners above the level face each other across a middle below it: two pieces.
    # The pieces are checked by their ends, worked by hand, so a swapped saddle table fails.
    def ends(lines: list[list[tuple[float, float]]]) -> set[frozenset[tuple[float, float]]]:
        return {
            frozenset((round(float(x), 3), round(float(y), 3)) for x, y in line) for line in lines
        }

    apart = np.array([[1.0, 0.0], [0.0, 1.0]])
    # Each corner above the level is cut off alone: top left by the left and top sides, bottom
    # right by the bottom and right sides.
    assert ends(contours(apart, 0.6)) == {
        frozenset({(0.0, 0.4), (0.4, 0.0)}),
        frozenset({(0.6, 1.0), (1.0, 0.6)}),
    }
    # With the middle above it the same corners join, and the pieces cut off the other two.
    joined = np.array([[1.0, 0.4], [0.4, 1.0]])
    assert ends(contours(joined, 0.5)) == {
        frozenset({(0.833, 0.0), (1.0, 0.167)}),
        frozenset({(0.0, 0.833), (0.167, 1.0)}),
    }


def test_simplifying_drops_points_on_a_straight_run_and_keeps_corners() -> None:
    line = [(0.0, 0.0), (0.25, 0.0), (0.5, 0.0), (0.5, 0.5), (0.5, 1.0)]
    assert simplified(line, 0.001) == [(0.0, 0.0), (0.5, 0.0), (0.5, 1.0)]
    assert simplified(line[:2], 0.001) == line[:2]


def test_the_payload_is_plain_json(shared: Settings) -> None:
    shot = shot_named(shared, "DEMO0010")
    with Catalogue.open(shared.catalogue_db) as catalogue:
        path = overlay_path(shared, catalogue, shot.id)
    assert path is not None
    with np.load(path) as archive:
        parts: dict[str, NDArray[Any]] = {name: archive[name] for name in archive.files}
    assert json.loads(json.dumps(overlay_payload(parts))) == overlay_payload(parts)
