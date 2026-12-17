"""Model passes: one model at a time over the cached previews (``docs/analysis.md`` §4.1).

No test here reads a real model file or opens an ONNX Runtime session: the fakes in
``tests/analysis/model_fakes.py`` stand in for both. ``test_run.py`` runs a real session.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from image_roll.analysis.model_passes import (
    DEFAULT_MODEL_SIGNALS,
    ModelPass,
    ModelSignal,
    files_not_ready,
    open_preview,
    required_files,
    run_model_pass,
)
from image_roll.analysis.models import ModelState
from image_roll.analysis.scoring import TUNED_SIGNALS
from image_roll.analysis.signals import DEFAULT_SIGNALS, Reading, Weighted
from tests.analysis.conftest import jpeg_bytes, scene
from tests.analysis.model_fakes import FakeModelSignal, FakeOpener, fake_file, in_turn, place

A, B, C = fake_file("a.onnx"), fake_file("b.onnx", 80), fake_file("c.onnx", 96)


def previews(folder: Path, *images: Image.Image) -> list[tuple[int, Path]]:
    """Each image as a cached preview, under shot ids from 11 up."""
    folder.mkdir(parents=True, exist_ok=True)
    found: list[tuple[int, Path]] = []
    for shot_id, image in enumerate(images, start=11):
        path = folder / f"{shot_id}.preview.jpg"
        path.write_bytes(jpeg_bytes(image))
        found.append((shot_id, path))
    return found


def test_a_pass_opens_its_files_in_order_measures_each_preview_and_lets_its_sessions_go(
    tmp_path: Path,
) -> None:
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (A, B), opener=opener, score=in_turn(0.1, 0.6, 0.9))
    models = tmp_path / "models"
    seen = previews(tmp_path / "previews", scene(1), scene(2), scene(3))
    measured: list[int] = []

    results = run_model_pass(
        faces,
        seen,
        directory=models,
        threads=3,
        opener=opener,
        measured=lambda: measured.append(len(measured) + 1),
    )

    assert list(results) == [11, 12, 13]
    assert [None if r is None else (r.score, r.reasons) for r in results.values()] == [
        (0.1, ("faces low",)),
        (0.6, ()),
        (0.9, ()),
    ]
    assert opener.calls == [("a.onnx", models, 3), ("b.onnx", models, 3)]
    assert faces.loads == [["a.onnx", "b.onnx"]]
    # Both of the signal's sessions are open while it measures, and none once it is done.
    assert set(faces.live) == {frozenset({"a.onnx", "b.onnx"})}
    assert opener.live == set()
    assert [kind for kind, _ in opener.events] == ["load", "load", "release", "release"]
    assert measured == [1, 2, 3]


def test_two_passes_in_turn_never_hold_their_sessions_at_once(tmp_path: Path) -> None:
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (A, B), opener=opener)
    subject = FakeModelSignal("subject", (C,), opener=opener)
    seen = previews(tmp_path / "previews", scene(1), scene(2))

    for model in (faces, subject):
        run_model_pass(model, seen, directory=tmp_path, threads=1, opener=opener)

    assert opener.events[:2] == [("load", "a.onnx"), ("load", "b.onnx")]
    assert set(opener.events[2:4]) == {("release", "a.onnx"), ("release", "b.onnx")}
    assert opener.events[4:] == [("load", "c.onnx"), ("release", "c.onnx")]
    assert set(subject.live) == {frozenset({"c.onnx"})}


def test_a_pass_with_no_preview_to_look_at_opens_no_model(tmp_path: Path) -> None:
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (A,), opener=opener)

    assert run_model_pass(faces, [], directory=tmp_path, threads=2, opener=opener) == {}
    assert opener.events == []
    assert faces.loads == []


def test_a_reading_of_none_is_kept_as_none(tmp_path: Path) -> None:
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (A,), opener=opener, score=lambda _preview: None)

    results = run_model_pass(
        faces, previews(tmp_path, scene(1)), directory=tmp_path, threads=1, opener=opener
    )

    assert results == {11: None}


def test_a_pass_sees_the_cached_preview_at_its_own_size_in_rgb(tmp_path: Path) -> None:
    grey = scene(4, (2048, 1365)).convert("L")
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (A,), opener=opener)
    seen = previews(tmp_path, grey)

    run_model_pass(faces, seen, directory=tmp_path, threads=1, opener=opener)

    assert faces.sizes == [(2048, 1365)]
    opened = open_preview(seen[0][1])
    assert (opened.mode, opened.size) == ("RGB", (2048, 1365))


def test_required_files_names_each_file_once_in_the_order_the_passes_need_them() -> None:
    opener = FakeOpener()
    first = FakeModelSignal("first", (A, B), opener=opener)
    second = FakeModelSignal("second", (B, C), opener=opener)

    assert required_files([first, second]) == (A, B, C)
    assert required_files([]) == ()


def test_files_not_ready_names_each_file_that_is_missing_or_the_wrong_size(
    tmp_path: Path,
) -> None:
    opener = FakeOpener()
    passes = [FakeModelSignal("first", (A, B), opener=opener)]
    place(tmp_path, A)
    C.path(tmp_path).write_bytes(b"short")
    passes.append(FakeModelSignal("second", (C,), opener=opener))

    found = files_not_ready(passes, tmp_path)

    assert [(check.file, check.state) for check in found] == [
        (B, ModelState.MISSING),
        (C, ModelState.WRONG),
    ]
    assert found[1].detail == f"5 bytes, expected {C.size}"
    assert files_not_ready([], tmp_path / "nowhere") == []


def test_the_model_signals_and_the_tuning_knows_every_signal() -> None:
    assert [signal.name for signal in DEFAULT_MODEL_SIGNALS] == [
        "subject_sharpness",
        "closed_eyes",
    ]
    assert (*DEFAULT_SIGNALS, *DEFAULT_MODEL_SIGNALS) == TUNED_SIGNALS


def test_a_fake_model_signal_has_the_shape_of_a_model_signal() -> None:
    """Checked by mypy as much as at run time: the fakes must fit the protocols."""
    opener = FakeOpener()
    signal: ModelSignal = FakeModelSignal("faces", (A,), opener=opener, default_weight=0.3)
    model: ModelPass[Reading | None] = signal
    weighted: Weighted = signal

    assert (model.name, model.files, weighted.default_weight) == ("faces", (A,), 0.3)


def test_a_pass_whose_measure_fails_stops_with_the_fault(tmp_path: Path) -> None:
    def broken(_preview: Image.Image) -> float:
        raise ZeroDivisionError("a fault in the model signal")

    opener = FakeOpener()
    faces = FakeModelSignal("faces", (A,), opener=opener, score=broken)

    with pytest.raises(ZeroDivisionError):
        run_model_pass(
            faces, previews(tmp_path, scene(1)), directory=tmp_path, threads=1, opener=opener
        )
