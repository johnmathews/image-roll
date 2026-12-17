"""MediaPipe Face Landmarker's wiring: the detector's decoding, the crop and the head's angles.

Adapted from the harness's tests (``tests/scripts/test_measure_models.py``), on the package's
port. No model file is read: the last tests run :class:`FaceLandmarker` on fake sessions.
"""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from image_roll.analysis import faces
from image_roll.analysis.faces import (
    BLENDSHAPE_LANDMARKS,
    BLENDSHAPE_NAMES,
    PROCRUSTES_BASIS,
    Detection,
    Letterbox,
    Roi,
    blazeface_anchors,
    blendshape_input,
    decode_detections,
    face_roi,
    head_pose,
    landmark_box,
    project_landmarks,
    weighted_nms,
)
from tests.analysis.face_fakes import FaceModels, Posed, canonical_points

PREVIEW = (1024, 683)


def grey(size: tuple[int, int] = PREVIEW) -> Image.Image:
    return Image.new("RGB", size, (120, 120, 120))


def test_blazeface_anchors_are_the_896_of_the_short_range_detector() -> None:
    anchors = blazeface_anchors()

    assert anchors.shape == (896, 2)
    # 16 by 16 cells of stride 8 with two anchors each, then 8 by 8 cells with six each.
    assert anchors[0] == pytest.approx((0.5 / 16, 0.5 / 16))
    assert anchors[1] == pytest.approx((0.5 / 16, 0.5 / 16))
    assert anchors[2] == pytest.approx((1.5 / 16, 0.5 / 16))
    assert anchors[512] == pytest.approx((0.5 / 8, 0.5 / 8))
    assert anchors[517] == pytest.approx((0.5 / 8, 0.5 / 8))
    assert anchors[518] == pytest.approx((1.5 / 8, 0.5 / 8))
    assert anchors[-1] == pytest.approx((7.5 / 8, 7.5 / 8))


def test_letterbox_maps_the_detector_tensor_back_to_image_pixels() -> None:
    # A 200 by 100 frame fills the 128 square's width and the middle half of its height.
    box = Letterbox.of((200, 100), 128)

    assert box.scale == pytest.approx(0.64)
    assert (box.pad_x, box.pad_y) == pytest.approx((0.0, 32.0))
    assert box.to_image(np.asarray([[0.5, 0.5], [0.0, 0.25], [1.0, 0.75]])) == pytest.approx(
        np.asarray([[100.0, 50.0], [0.0, 0.0], [200.0, 100.0]])
    )
    assert box.affine() == pytest.approx((1 / 0.64, 0.0, 0.0, 0.0, 1 / 0.64, -32 / 0.64))


def test_decode_detections_reads_boxes_keypoints_and_scores_off_their_anchors() -> None:
    anchors = blazeface_anchors()
    regressors = np.zeros((896, 16), np.float32)
    logits = np.full(896, -10.0, np.float32)
    # Anchor 600: a 32 by 16 box shifted 12.8 px right, keypoints 0 and 1 either side of the
    # anchor (MediaPipe reads keypoints off the anchor, not off the box).
    regressors[600, :4] = (12.8, 0.0, 32.0, 16.0)
    regressors[600, 4:8] = (-6.4, 0.0, 6.4, 0.0)
    logits[600] = 2.0
    logits[601] = 1000.0  # clipped to 100, then the sigmoid: a score of 1
    logits[10] = -0.1  # under 0.5: dropped
    box = Letterbox.of((256, 256), 128)

    found = decode_detections(regressors, logits, anchors, box, min_score=0.5)

    assert [round(d.score, 4) for d in found] == [round(1 / (1 + np.exp(-2.0)), 4), 1.0]
    first = found[0]
    centre = anchors[600] * 256 + (25.6, 0.0)
    assert first.box == pytest.approx((centre[0] - 32, centre[1] - 16, 64.0, 32.0))
    assert first.keypoints[0] == pytest.approx(anchors[600] * 256 - (12.8, 0.0))
    assert first.keypoints[1] == pytest.approx(anchors[600] * 256 + (12.8, 0.0))


def detection(x: float, y: float, size: float, score: float) -> Detection:
    keypoints = np.asarray([[x + 0.3 * size, y + 0.4 * size], [x + 0.7 * size, y + 0.4 * size]])
    return Detection(box=(x, y, size, size), keypoints=keypoints, score=score)


def test_weighted_nms_merges_overlapping_boxes_by_score_and_keeps_the_rest() -> None:
    strong = detection(100, 100, 50, 0.9)
    weaker = detection(110, 100, 50, 0.6)  # IoU 0.67 with the strong one
    apart = detection(400, 400, 50, 0.7)

    kept = weighted_nms([weaker, apart, strong], threshold=0.3)

    assert [d.score for d in kept] == [0.9, 0.7]
    assert kept[0].box[0] == pytest.approx((100 * 0.9 + 110 * 0.6) / 1.5)
    assert kept[0].keypoints[0, 0] == pytest.approx((115 * 0.9 + 125 * 0.6) / 1.5)
    assert kept[1].box == apart.box


def test_face_roi_is_the_detection_box_grown_and_turned_to_the_eye_line() -> None:
    level = face_roi(detection(100, 200, 40, 0.9))
    assert (level.cx, level.cy, level.side, level.angle) == pytest.approx((120, 220, 60, 0))

    # The eye on the image's right sits lower: the face leans that way, a positive angle.
    leaning = Detection(
        box=(100, 200, 40, 30),
        keypoints=np.asarray([[110.0, 210.0], [130.0, 230.0]]),
        score=0.9,
    )
    roi = face_roi(leaning)
    assert roi.angle == pytest.approx(np.pi / 4)
    assert roi.side == pytest.approx(60)


def test_a_crop_point_maps_to_the_same_image_point_by_the_affine_and_the_projection() -> None:
    roi = Roi(cx=300.0, cy=200.0, side=128.0, angle=np.pi / 6)
    crop = 256
    points = np.asarray([[128.0, 128.0, 0.0], [256.0, 128.0, 25.6], [0.0, 0.0, -12.8]])

    projected = project_landmarks(points, roi, crop)

    assert projected[0] == pytest.approx((300.0, 200.0, 0.0))
    half = 64.0
    assert projected[1] == pytest.approx(
        (300 + half * np.cos(np.pi / 6), 200 + half * np.sin(np.pi / 6), 12.8)
    )
    a, b, c, d, e, f = roi.affine(crop)
    for u, v, _ in points:
        assert (a * u + b * v + c, d * u + e * v + f) == pytest.approx(
            tuple(project_landmarks(np.asarray([[u, v, 0.0]]), roi, crop)[0, :2])
        )


@pytest.mark.parametrize(("yaw", "pitch"), [(0, 0), (25, 0), (-30, 0), (0, 20), (0, -15), (20, 25)])
def test_head_pose_finds_the_turn_of_the_canonical_face(yaw: float, pitch: float) -> None:
    points = 12.0 * canonical_points(yaw, pitch) + (640.0, 400.0, 0.0)

    pose = head_pose(points)

    assert (pose.yaw, pose.pitch, pose.roll) == pytest.approx((yaw, pitch, 0.0), abs=1e-6)


def test_the_canonical_face_keeps_mediapipes_33_basis_points() -> None:
    assert len(PROCRUSTES_BASIS) == 33
    assert [entry[0] for entry in PROCRUSTES_BASIS][:3] == [4, 6, 10]
    # The face is symmetric: each point on its left has its mirror on its right.
    places = {(x, y, z) for _, _, x, y, z in PROCRUSTES_BASIS}
    assert all((-x, y, z) in places for x, y, z in places)


def test_blendshape_input_takes_the_146_landmarks_in_mediapipes_order() -> None:
    points = np.arange(478 * 3, dtype=np.float64).reshape(478, 3)

    tensor = blendshape_input(points)

    assert len(BLENDSHAPE_LANDMARKS) == 146 and len(BLENDSHAPE_NAMES) == 52
    assert tensor.shape == (1, 146, 2) and tensor.dtype == np.float32
    assert tensor[0, 0] == pytest.approx(points[0, :2])
    assert tensor[0, -1] == pytest.approx(points[477, :2])
    assert BLENDSHAPE_NAMES[9:11] == ("eyeBlinkLeft", "eyeBlinkRight")


def test_the_landmark_box_stays_inside_the_frame() -> None:
    points = np.asarray([[-20.0, 10.0, 0.0], [50.0, 90.0, 0.0], [130.0, 40.0, 0.0]])

    assert landmark_box(points, (100, 80)) == pytest.approx((0.0, 10.0, 100.0, 70.0))


# --- the three models together, on fake sessions ---------------------------------------------


def test_a_frame_with_no_face_gives_no_face_and_runs_only_the_detector() -> None:
    models = FaceModels(PREVIEW)

    assert models.landmarker()(grey()) == ()
    assert len(models.detector.inputs) == 1
    assert models.landmarks.inputs == [] and models.blendshapes.inputs == []


def test_the_detector_reads_the_frame_letterboxed_to_128_and_scaled_to_minus_1_to_1() -> None:
    models = FaceModels((200, 100))
    frame = Image.new("RGB", (200, 100), (255, 255, 255))

    models.landmarker()(frame)

    (tensor,) = models.detector.inputs
    assert tensor.shape == (1, 128, 128, 3) and tensor.dtype == np.float32
    assert tensor[0, 64, 64] == pytest.approx((1.0, 1.0, 1.0))  # the frame: white
    assert tensor[0, 5, 64] == pytest.approx((-1.0, -1.0, -1.0))  # the padding: black


def test_each_face_gets_its_box_blink_scores_and_head_angles() -> None:
    models = FaceModels(
        PREVIEW,
        [
            Posed((300, 300), 200, pitch=-12, blink=(0.1, 0.7), score=0.95),
            Posed((750, 320), 180, pitch=15, blink=(0.2, 0.3), score=0.8),
        ],
    )

    first, second = models.landmarker()(grey())

    assert (first.blink_left, first.blink_right, first.blink) == pytest.approx((0.1, 0.7, 0.7))
    assert first.head.pitch == pytest.approx(-12, abs=0.01)
    assert first.width == pytest.approx(200, rel=0.01)
    left, top, width, height = first.box
    assert left + width / 2 == pytest.approx(300, abs=1)
    assert top < 300 < top + height
    assert second.head.pitch == pytest.approx(15, abs=0.01)
    assert second.width == pytest.approx(180, rel=0.01)
    # The landmarks model reads a 256 px crop in 0..1, the blendshapes model 146 points.
    assert [tensor.shape for tensor in models.landmarks.inputs] == [(1, 256, 256, 3)] * 2
    assert 0.4 < float(models.landmarks.inputs[0].mean()) < 0.5
    assert [tensor.shape for tensor in models.blendshapes.inputs] == [(1, 146, 2)] * 2


def test_a_detection_the_landmarks_model_sees_no_face_in_is_dropped() -> None:
    models = FaceModels(
        PREVIEW,
        [Posed((300, 300), 200, score=0.9, presence=0.3), Posed((750, 300), 200, score=0.8)],
    )

    (face,) = models.landmarker()(grey())

    assert face.box[0] > 600
    assert len(models.landmarks.inputs) == 2 and len(models.blendshapes.inputs) == 1


def test_a_weak_detection_is_not_a_face() -> None:
    models = FaceModels(PREVIEW, [Posed((300, 300), 200, score=0.4)])

    assert models.landmarker()(grey()) == ()


def test_the_landmarker_takes_a_frame_in_any_mode() -> None:
    models = FaceModels(PREVIEW, [Posed((300, 300), 200)])

    (face,) = models.landmarker()(grey().convert("L"))

    assert face.width == pytest.approx(200, rel=0.01)


def test_at_most_twenty_faces_are_read() -> None:
    posed = [Posed((60 + 90 * (i % 10), 150 + 300 * (i // 10)), 60) for i in range(22)]
    models = FaceModels(PREVIEW, posed)

    assert len(models.landmarker()(grey())) == faces.FaceLandmarker.MAX_FACES
