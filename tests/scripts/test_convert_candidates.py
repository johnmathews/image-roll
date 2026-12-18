"""scripts/convert_candidates.py: the parts that run without PyTorch.

The conversion itself needs PyTorch and the candidates' own libraries, which only the script's
throwaway environment has. These tests cover what the harness relies on and what runs outside
the exported graphs: the manifest (§6 of Phase 2's plan) and its checks, the input preparation
the manifest describes, mapping detections back to the frame, matching two detectors' outputs,
and the pinned downloads. Everything runs on generated arrays and files.
"""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from scripts import convert_candidates as cc

CLIP_MEAN = (0.48145466, 0.4578275, 0.40821073)
CLIP_STD = (0.26862954, 0.26130258, 0.27577711)


def spec(**changes: Any) -> cc.InputSpec:
    values: dict[str, Any] = {
        "edge": 64,
        "resize": "squash",
        "scale": 1 / 255,
        "mean": (0.0, 0.0, 0.0),
        "std": (1.0, 1.0, 1.0),
        "resample": "bilinear",
        "pad": 0,
    }
    values.update(changes)
    return cc.InputSpec(**values)


def solid(size: tuple[int, int], colour: tuple[int, int, int]) -> Image.Image:
    return Image.new("RGB", size, colour)


# --- preparing an image as the manifest says -------------------------------------------------


def test_squash_gives_one_batch_channels_first_scaled_then_normalised() -> None:
    wanted = spec(edge=32, mean=CLIP_MEAN, std=CLIP_STD)
    tensor = cc.prepare(solid((300, 200), (255, 128, 0)), wanted)

    assert tensor.shape == (1, 3, 32, 32)
    assert tensor.dtype == np.float32
    expected = [
        (value / 255 - m) / s
        for value, m, s in zip((255, 128, 0), CLIP_MEAN, CLIP_STD, strict=True)
    ]
    for channel, value in enumerate(expected):
        assert np.allclose(tensor[0, channel], value, atol=1e-6)


def test_squash_ignores_the_aspect_ratio() -> None:
    # Left half black, right half white: squashed, the split stays in the middle.
    pixels = np.zeros((100, 400, 3), np.uint8)
    pixels[:, 200:] = 255
    tensor = cc.prepare(Image.fromarray(pixels), spec(edge=40, resample="nearest"))

    assert np.all(tensor[0, :, :, :20] == 0.0)
    assert np.all(tensor[0, :, :, 20:] == 1.0)


def test_resized_size_keeps_the_aspect_with_the_shorter_side_at_the_edge() -> None:
    # torchvision's Resize(int): the longer side is truncated, not rounded.
    assert cc.resized_size((640, 480), 224) == (298, 224)
    assert cc.resized_size((480, 640), 224) == (224, 298)
    assert cc.resized_size((224, 224), 224) == (224, 224)
    assert cc.resized_size((1000, 3), 2) == (666, 2)


def test_centre_crop_box_rounds_as_torchvision_does() -> None:
    assert cc.centre_crop_box((298, 224), 224) == (37, 0, 261, 224)
    assert cc.centre_crop_box((224, 299), 224) == (0, 38, 224, 262)


def test_shorter_then_centre_crop_keeps_the_middle() -> None:
    # A wide frame: red, green, green, blue quarters. The square from the middle is green.
    pixels = np.zeros((100, 400, 3), np.uint8)
    pixels[:, :100] = (255, 0, 0)
    pixels[:, 100:300] = (0, 255, 0)
    pixels[:, 300:] = (0, 0, 255)
    wanted = spec(edge=50, resize="shorter_then_centre_crop", resample="nearest")
    tensor = cc.prepare(Image.fromarray(pixels), wanted)

    assert tensor.shape == (1, 3, 50, 50)
    assert np.all(tensor[0, 1] == 1.0)
    assert np.all(tensor[0, 0] == 0.0)
    assert np.all(tensor[0, 2] == 0.0)


def test_letterbox_pads_with_the_pad_value_and_centres_the_frame() -> None:
    wanted = spec(edge=64, resize="letterbox", pad=114, resample="nearest")
    tensor = cc.prepare(solid((200, 100), (255, 255, 255)), wanted)

    scale, left, top = cc.letterbox_geometry((200, 100), 64)
    assert (scale, left, top) == (0.32, 0, 16)
    assert np.allclose(tensor[0, :, :16], 114 / 255)
    assert np.allclose(tensor[0, :, 48:], 114 / 255)
    assert np.allclose(tensor[0, :, 16:48], 1.0)


def test_letterbox_geometry_of_a_tall_frame() -> None:
    scale, left, top = cc.letterbox_geometry((300, 600), 640)
    assert scale == pytest.approx(640 / 600)
    assert top == 0
    assert left == (640 - round(300 * 640 / 600)) // 2


def test_prepare_converts_greyscale_and_alpha_to_rgb() -> None:
    grey = Image.new("L", (10, 10), 51)
    rgba = Image.new("RGBA", (10, 10), (51, 51, 51, 0))
    for image in (grey, rgba):
        tensor = cc.prepare(image, spec(edge=8))
        assert tensor.shape == (1, 3, 8, 8)
        assert np.allclose(tensor, 0.2, atol=1e-6)


# --- detections ------------------------------------------------------------------------------


def test_boxes_to_image_undoes_the_letterbox_and_drops_padding_rows() -> None:
    size = (200, 100)  # letterboxed to 64: scale 0.32, top 16
    detections = np.zeros((1, 5, 6), np.float32)
    detections[0, 0] = (16, 24, 32, 40, 0.9, 0)
    detections[0, 1] = (-4, 10, 70, 60, 0.5, 2)  # spills over the frame's edges

    boxes = cc.boxes_to_image(detections, size, 64)

    assert boxes.shape == (2, 6)
    assert np.allclose(boxes[0], (50, 25, 100, 75, 0.9, 0))
    # Clipped to the frame.
    assert np.allclose(boxes[1, :4], (0, 0, 200, 100))
    assert boxes[1, 4] == pytest.approx(0.5)
    assert boxes[1, 5] == 2


def test_match_detections_of_the_same_boxes_in_another_order() -> None:
    reference = np.asarray(
        [[0, 0, 10, 10, 0.9, 1], [20, 20, 40, 40, 0.8, 2], [0, 0, 0, 0, 0, 0]], np.float32
    )
    exported = np.asarray(
        [[20, 20, 40.5, 40, 0.8004, 2], [0, 0, 10, 10, 0.9001, 1], [0, 0, 0, 0, 0, 0]],
        np.float32,
    )
    diff = cc.match_detections(reference, exported)

    assert diff.matched == 2
    assert diff.unmatched == 0
    assert diff.max_score_diff == pytest.approx(0.0004, abs=1e-6)
    assert diff.max_box_diff == pytest.approx(0.5)


def test_match_detections_counts_a_box_only_one_side_has() -> None:
    reference = np.asarray([[0, 0, 10, 10, 0.9, 1], [50, 50, 60, 60, 0.3, 4]], np.float32)
    exported = np.asarray([[0, 0, 10, 10, 0.9, 1], [50, 50, 60, 60, 0.3, 5]], np.float32)
    diff = cc.match_detections(reference, exported)

    # A different class is not a match: one box on each side goes unmatched.
    assert diff.matched == 1
    assert diff.unmatched == 2


def test_match_detections_of_two_empty_outputs() -> None:
    empty = np.zeros((300, 6), np.float32)
    diff = cc.match_detections(empty, empty)
    assert (diff.matched, diff.unmatched, diff.max_score_diff) == (0, 0, 0.0)


# --- comparing scores ------------------------------------------------------------------------


def test_rank_correlation() -> None:
    assert cc.rank_correlation([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert cc.rank_correlation([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    # Ties take their average rank.
    assert cc.rank_correlation([1, 1, 2], [1, 1, 2]) == pytest.approx(1.0)
    assert math.isnan(cc.rank_correlation([1, 1, 1], [1, 2, 3]))


def test_shift_summarises_how_far_one_set_of_scores_moved() -> None:
    result = cc.shift([5.0, 6.0, 7.0], [5.5, 6.0, 6.0])
    assert result["max_abs"] == pytest.approx(1.0)
    assert result["mean_abs"] == pytest.approx(0.5)
    assert -1.0 <= result["spearman"] <= 1.0


# --- the manifest ----------------------------------------------------------------------------


def write_model(folder: Path, name: str, payload: bytes = b"onnx bytes") -> Path:
    path = folder / name
    path.write_bytes(payload)
    return path


def aesthetic_entry(folder: Path, name: str = "laion-b32-linear") -> dict[str, Any]:
    path = write_model(folder, f"{name}.onnx")
    return cc.make_entry(
        name=name,
        kind="aesthetic",
        file=path,
        licence="MIT",
        source="LAION-AI/aesthetic-predictor@6d122ad",
        input=spec(edge=224, resize="shorter_then_centre_crop", mean=CLIP_MEAN, std=CLIP_STD),
        output={"name": "score", "shape": [1], "range": [1.0, 10.0], "higher_is_better": True},
        max_diff=2e-5,
        check={"photos": 20, "score_range": [3.1, 6.2]},
    )


def detection_entry(folder: Path) -> dict[str, Any]:
    path = write_model(folder, "yolo11n.onnx", b"detector")
    return cc.make_entry(
        name="yolo11n",
        kind="detection",
        file=path,
        licence="AGPL-3.0",
        source="ultralytics 8.4.246",
        input=spec(edge=640, resize="letterbox", pad=114),
        output={
            "name": "output0",
            "shape": [1, 300, 6],
            "nms": True,
            "layout": ["x1", "y1", "x2", "y2", "score", "class"],
            "units": "input pixels",
            "classes": 80,
        },
        max_diff=1e-5,
        check={"photos": 20},
    )


def test_make_entry_records_the_file_size_and_hash(tmp_path: Path) -> None:
    entry = aesthetic_entry(tmp_path)

    assert entry["file"] == "laion-b32-linear.onnx"
    assert entry["size"] == len(b"onnx bytes")
    assert entry["sha256"] == hashlib.sha256(b"onnx bytes").hexdigest()
    assert entry["input"] == {
        "edge": 224,
        "resize": "shorter_then_centre_crop",
        "scale": 1 / 255,
        "mean": list(CLIP_MEAN),
        "std": list(CLIP_STD),
        "resample": "bilinear",
        "pad": 0,
    }
    assert set(entry) >= {
        "name",
        "kind",
        "file",
        "size",
        "sha256",
        "licence",
        "source",
        "input",
        "output",
        "max_diff",
    }


def test_a_written_manifest_reads_back_and_verifies(tmp_path: Path) -> None:
    manifest = cc.merge(None, [aesthetic_entry(tmp_path), detection_entry(tmp_path)], [], {})
    path = cc.write_manifest(tmp_path, manifest)

    assert path == tmp_path / "manifest.json"
    read = cc.read_manifest(tmp_path)
    assert [entry["name"] for entry in read["candidates"]] == ["laion-b32-linear", "yolo11n"]
    assert read["schema"] == cc.SCHEMA
    assert read["tolerance"] == cc.TOLERANCE


def test_read_manifest_refuses_a_file_that_changed(tmp_path: Path) -> None:
    cc.write_manifest(tmp_path, cc.merge(None, [aesthetic_entry(tmp_path)], [], {}))
    (tmp_path / "laion-b32-linear.onnx").write_bytes(b"other bytes")

    with pytest.raises(cc.ManifestError, match="laion-b32-linear"):
        cc.read_manifest(tmp_path)
    # Without the file check it reads.
    assert cc.read_manifest(tmp_path, verify_files=False)["candidates"]


def test_read_manifest_refuses_a_missing_file(tmp_path: Path) -> None:
    cc.write_manifest(tmp_path, cc.merge(None, [aesthetic_entry(tmp_path)], [], {}))
    (tmp_path / "laion-b32-linear.onnx").unlink()

    with pytest.raises(cc.ManifestError, match="missing"):
        cc.read_manifest(tmp_path)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda e: e.pop("licence"), "licence"),
        (lambda e: e.update(kind="depth"), "kind"),
        (lambda e: e["input"].update(resize="stretch"), "resize"),
        (lambda e: e["input"].update(edge=0), "edge"),
        (lambda e: e["input"].update(std=[1.0, 0.0, 1.0]), "std"),
        (lambda e: e["input"].update(mean=[0.5, 0.5]), "mean"),
        (lambda e: e["output"].pop("range"), "range"),
        (lambda e: e["output"].update(shape=[1, 2]), "shape"),
        (lambda e: e.update(max_diff="small"), "max_diff"),
        (lambda e: e.update(max_diff=0.01), "tolerance"),
        (lambda e: e.update(file="../elsewhere.onnx"), "file"),
    ],
)
def test_validate_refuses_a_bad_aesthetic_entry(tmp_path: Path, change: Any, message: str) -> None:
    entry = aesthetic_entry(tmp_path)
    change(entry)
    manifest = cc.merge(None, [], [], {})
    manifest["candidates"] = [entry]

    with pytest.raises(cc.ManifestError, match=message):
        cc.validate_manifest(manifest)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda o: o.pop("nms"), "nms"),
        (lambda o: o.update(shape=[1, 300, 5]), "shape"),
        (lambda o: o.update(layout=["cx", "cy", "w", "h", "score", "class"]), "layout"),
    ],
)
def test_validate_refuses_a_bad_detection_output(tmp_path: Path, change: Any, message: str) -> None:
    entry = detection_entry(tmp_path)
    change(entry["output"])
    manifest = cc.merge(None, [], [], {})
    manifest["candidates"] = [entry]

    with pytest.raises(cc.ManifestError, match=message):
        cc.validate_manifest(manifest)


def test_a_raw_detection_output_needs_no_nms_layout(tmp_path: Path) -> None:
    entry = detection_entry(tmp_path)
    entry["output"] = {
        "name": "output0",
        "shape": [1, 84, 8400],
        "nms": False,
        "layout": "cx, cy, w, h, then 80 class scores, per anchor",
        "units": "input pixels",
        "classes": 80,
    }
    manifest = cc.merge(None, [entry], [], {})
    cc.validate_manifest(manifest)


def test_validate_refuses_a_name_twice(tmp_path: Path) -> None:
    entry = aesthetic_entry(tmp_path)
    failure = cc.make_failure("laion-b32-linear", "aesthetic", "MIT", "source", "reason")
    manifest = cc.merge(None, [], [], {})
    manifest["candidates"] = [entry]
    manifest["failed"] = [failure]

    with pytest.raises(cc.ManifestError, match="twice"):
        cc.validate_manifest(manifest)


def test_a_failure_needs_its_reason_licence_and_source() -> None:
    manifest = cc.merge(None, [], [cc.make_failure("nima", "aesthetic", "MIT", "src", "")], {})
    with pytest.raises(cc.ManifestError, match="reason"):
        cc.validate_manifest(manifest)


def test_merge_replaces_a_candidate_run_again_and_keeps_the_rest(tmp_path: Path) -> None:
    first = cc.merge(
        None,
        [aesthetic_entry(tmp_path)],
        [cc.make_failure("yolo11n", "detection", "AGPL-3.0", "src", "export failed")],
        {"torch": "2.16.0"},
    )
    again = cc.merge(first, [detection_entry(tmp_path)], [], {"torch": "2.16.1"})

    assert [e["name"] for e in again["candidates"]] == ["laion-b32-linear", "yolo11n"]
    assert again["failed"] == []
    assert again["environment"] == {"torch": "2.16.1"}

    # A candidate that now fails leaves the list of candidates.
    worse = cc.merge(again, [], [cc.make_failure("yolo11n", "detection", "AGPL", "src", "no")], {})
    assert [e["name"] for e in worse["candidates"]] == ["laion-b32-linear"]
    assert [f["name"] for f in worse["failed"]] == ["yolo11n"]


def test_write_manifest_refuses_an_invalid_one_and_leaves_the_old(tmp_path: Path) -> None:
    good = cc.merge(None, [aesthetic_entry(tmp_path)], [], {})
    cc.write_manifest(tmp_path, good)
    bad = json.loads(json.dumps(good))
    bad["candidates"][0]["kind"] = "nonsense"

    with pytest.raises(cc.ManifestError):
        cc.write_manifest(tmp_path, bad)
    assert cc.read_manifest(tmp_path)["candidates"][0]["kind"] == "aesthetic"


# --- the candidates --------------------------------------------------------------------------


def test_every_candidate_is_described_well_enough_for_the_manifest() -> None:
    assert set(cc.CANDIDATES) == {
        "laion-b32-linear",
        "laion-improved-l14",
        "topiq-iaa",
        "musiq-ava",
        "nima",
        "aesthetic-v2-5",
        "yolo11n",
        "yolo11s",
    }
    for name, candidate in cc.CANDIDATES.items():
        assert candidate.name == name
        assert candidate.kind in ("aesthetic", "detection")
        assert candidate.licence
        assert candidate.source
        cc.validate_input(candidate.input.to_json(), name)
        cc.validate_output(candidate.kind, candidate.output, name)
        for key in candidate.upstream:
            assert key in cc.UPSTREAM, f"{name} needs {key}"


def test_every_upstream_file_is_pinned() -> None:
    for key, upstream in cc.UPSTREAM.items():
        assert upstream.name == key
        assert upstream.url.startswith("https://")
        assert len(upstream.sha256) == 64
        assert upstream.size > 0
        assert upstream.licence


# --- pinned downloads ------------------------------------------------------------------------


def pinned(tmp_path: Path, payload: bytes, *, sha256: str | None = None) -> cc.Upstream:
    source = tmp_path / "source.bin"
    source.write_bytes(payload)
    return cc.Upstream(
        name="weights.pth",
        url=source.as_uri(),
        sha256=sha256 or hashlib.sha256(payload).hexdigest(),
        size=len(payload),
        licence="MIT",
    )


def test_fetch_keeps_a_download_that_matches_its_pin(tmp_path: Path) -> None:
    upstream = pinned(tmp_path, b"weights")
    folder = tmp_path / "downloads"

    path = cc.fetch(upstream, folder)

    assert path == folder / "weights.pth"
    assert path.read_bytes() == b"weights"
    # A second fetch keeps the file it has.
    (tmp_path / "source.bin").unlink()
    assert cc.fetch(upstream, folder) == path


def test_fetch_refuses_a_download_that_does_not_match(tmp_path: Path) -> None:
    upstream = pinned(tmp_path, b"weights", sha256="0" * 64)
    folder = tmp_path / "downloads"

    with pytest.raises(cc.ConversionError, match="SHA-256"):
        cc.fetch(upstream, folder)
    assert list(folder.iterdir()) == []


def test_fetch_replaces_a_cached_file_that_changed(tmp_path: Path) -> None:
    upstream = pinned(tmp_path, b"weights")
    folder = tmp_path / "downloads"
    folder.mkdir()
    (folder / "weights.pth").write_bytes(b"corrupt")

    assert cc.fetch(upstream, folder).read_bytes() == b"weights"


# --- the network watch -----------------------------------------------------------------------


def test_network_watch_ignores_loopback_and_records_the_rest() -> None:
    watch = cc.NetworkWatch(sampler=lambda: {"203.0.113.7:443"})
    watch.record(("127.0.0.1", 8000))
    watch.record(("::1", 8000, 0, 0))
    watch.record(("198.51.100.1", 443))
    watch.sample()

    result = watch.result()
    assert result["python_connects"] == ["198.51.100.1:443"]
    assert result["native_sockets"] == ["203.0.113.7:443"]
    assert result["clean"] is False


def test_network_watch_of_a_quiet_run_is_clean() -> None:
    with cc.NetworkWatch(sampler=set).watching() as watch:
        pass
    assert watch.result()["clean"] is True
    assert watch.result()["samples"] >= 1


def test_network_watch_reports_sockets_open_before_it_started_apart() -> None:
    open_sockets = {"192.0.2.10:443"}
    with cc.NetworkWatch(sampler=lambda: set(open_sockets)).watching() as watch:
        open_sockets.add("192.0.2.11:443")

    result = watch.result()
    assert result["open_before"] == ["192.0.2.10:443"]
    assert result["native_sockets"] == ["192.0.2.11:443"]
    assert result["clean"] is False


def test_network_watch_with_only_older_sockets_is_clean() -> None:
    with cc.NetworkWatch(sampler=lambda: {"192.0.2.10:443"}).watching() as watch:
        pass
    assert watch.result()["clean"] is True
    assert watch.result()["open_before"] == ["192.0.2.10:443"]


# --- the command line ------------------------------------------------------------------------


def test_list_prints_every_candidate(capsys: pytest.CaptureFixture[str]) -> None:
    assert cc.main(["list"]) == 0
    out = capsys.readouterr().out
    for name in cc.CANDIDATES:
        assert name in out


def test_verify_checks_a_written_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cc.write_manifest(tmp_path, cc.merge(None, [aesthetic_entry(tmp_path)], [], {}))
    assert cc.main(["verify", "--out", str(tmp_path)]) == 0
    assert "laion-b32-linear" in capsys.readouterr().out

    (tmp_path / "laion-b32-linear.onnx").write_bytes(b"changed")
    assert cc.main(["verify", "--out", str(tmp_path)]) == 1


def test_a_detector_export_whose_boxes_match_none_fails() -> None:
    """Score differences cover matched boxes only, so no match at all must fail (review)."""
    assert cc.detection_mismatch({"matched": 0, "unmatched": 6}) is not None
    assert cc.detection_mismatch({"matched": 100, "unmatched": 10}) is not None
    assert cc.detection_mismatch({"matched": 150, "unmatched": 2}) is None
    assert cc.detection_mismatch({"matched": 0, "unmatched": 0}) is None
    assert cc.detection_mismatch({"score_range": [1.0, 2.0]}) is None
