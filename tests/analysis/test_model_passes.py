"""Model passes: one model at a time over the cached previews (``docs/analysis.md`` §4.1).

No test here reads a real model file or opens an ONNX Runtime session: the fakes in
``tests/analysis/model_fakes.py`` stand in for both. ``test_run.py`` runs a real session.
"""

from __future__ import annotations

import gc
import weakref
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.composition import PLACEMENT, Composition
from image_roll.analysis.model_passes import (
    DEFAULT_MODEL_SIGNALS,
    SHARED_LIMIT,
    ModelPass,
    ModelSignal,
    Shared,
    SignalPass,
    files_not_ready,
    no_preview,
    open_preview,
    readings_of,
    required_files,
    run_model_pass,
    run_signal_pass,
    signal_pass,
)
from image_roll.analysis.models import ModelState
from image_roll.analysis.scoring import TUNED_SIGNALS
from image_roll.analysis.signals import DEFAULT_SIGNALS, Reading, Weighted
from image_roll.analysis.subject import SUBJECT_MASK, SubjectSharpness
from image_roll.catalogue.analysis_models import SignalValue
from tests.analysis.conftest import ImageOpens, jpeg_bytes, scene
from tests.analysis.model_fakes import (
    FakeModelSignal,
    FakeOpener,
    FakeSignalPass,
    Weight,
    fake_file,
    in_turn,
    place,
)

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
    second = FakeSignalPass("second", (B, C), opener=opener)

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
        "composition",
        "detection",
        "depth",
        "aesthetic",
    ]
    assert [signal.name for signal in TUNED_SIGNALS] == [
        "sharpness",
        "exposure",
        "subject_sharpness",
        "closed_eyes",
        "placement",
        "subject_size",
        "subject_prominence",
        "depth",
        "aesthetic",
    ]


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


# --- signal passes: several readings, and results handed to later passes --------------------


def test_a_signal_pass_gives_each_shot_its_readings_in_the_order_it_declares_them(
    tmp_path: Path,
) -> None:
    opener = FakeOpener()
    given = iter(
        [
            {"place": Reading(1.0, 0.1), "size": Reading(2.0, 0.2, ("Small",))},
            {},
            {"size": Reading(3.0, 0.3)},
        ]
    )
    composition = FakeSignalPass(
        "composition",
        (A, B),
        opener=opener,
        readings=(Weight("size"), Weight("place")),
        look=lambda _preview, _shared: next(given),
    )
    measured: list[int] = []

    results = run_signal_pass(
        composition,
        previews(tmp_path, scene(1), scene(2), scene(3)),
        {},
        directory=tmp_path,
        threads=2,
        opener=opener,
        measured=lambda: measured.append(len(measured) + 1),
    )

    assert results == {
        11: (SignalValue("size", 2.0, 0.2, ("Small",)), SignalValue("place", 1.0, 0.1)),
        12: (),
        13: (SignalValue("size", 3.0, 0.3),),
    }
    assert opener.calls == [("a.onnx", tmp_path, 2), ("b.onnx", tmp_path, 2)]
    # Both sessions are open while it measures, and none once it is done.
    assert set(composition.live) == {frozenset({"a.onnx", "b.onnx"})}
    assert opener.live == set()
    assert measured == [1, 2, 3]


def test_a_signal_pass_may_give_only_the_readings_it_declares(tmp_path: Path) -> None:
    opener = FakeOpener()
    loose = FakeSignalPass(
        "loose",
        (A,),
        opener=opener,
        readings=(Weight("size"),),
        look=lambda _preview, _shared: {"size": Reading(1.0, 1.0), "other": Reading(1.0, 1.0)},
    )

    with pytest.raises(ValueError, match=r"'loose'.*'other'"):
        run_signal_pass(
            loose, previews(tmp_path, scene(1)), {}, directory=tmp_path, threads=1, opener=opener
        )

    assert opener.live == set()  # the fault let its sessions go


def test_a_later_pass_reads_what_an_earlier_pass_handed_on_for_the_same_shot(
    tmp_path: Path,
) -> None:
    opener = FakeOpener()
    seen = previews(tmp_path, scene(1), scene(2), scene(3))
    shots = iter([11, 12, 13])

    def hand_on(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        shot_id = next(shots)
        if shot_id != 12:  # nothing to hand on for the second shot
            shared["mask"] = np.full((2, 3), shot_id, np.uint8)
        return {}

    def read(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        mask = shared.get("mask")
        return {} if mask is None else {"masked": Reading(float(mask[0, 0]), 1.0)}

    subject = FakeSignalPass("subject", (A,), opener=opener, gives=("mask",), look=hand_on)
    placement = FakeSignalPass(
        "placement",
        (B,),
        opener=opener,
        readings=(Weight("masked"),),
        reads=("mask",),
        look=read,
    )
    table: dict[int, dict[str, NDArray[Any]]] = {}

    first = run_signal_pass(subject, seen, table, directory=tmp_path, threads=1, opener=opener)
    second = run_signal_pass(placement, seen, table, directory=tmp_path, threads=1, opener=opener)

    assert first == {11: (), 12: (), 13: ()}
    assert second == {
        11: (SignalValue("masked", 11.0, 1.0),),
        12: (),
        13: (SignalValue("masked", 13.0, 1.0),),
    }
    assert table[11]["mask"].tolist() == [[11, 11, 11], [11, 11, 11]]
    assert "mask" not in table.get(12, {})


def test_a_shared_result_is_kept_as_a_small_read_only_copy_that_lets_its_source_go(
    tmp_path: Path,
) -> None:
    opener = FakeOpener()
    sources: list[weakref.ref[NDArray[np.uint8]]] = []

    def hand_on(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        whole = np.zeros((2048, 2048), np.uint8)  # 4 MiB
        sources.append(weakref.ref(whole))
        shared["mask"] = whole[::32, ::32]  # a 64 by 64 view of it
        return {}

    subject = FakeSignalPass("subject", (A,), opener=opener, gives=("mask",), look=hand_on)
    table: dict[int, dict[str, NDArray[Any]]] = {}

    run_signal_pass(
        subject, previews(tmp_path, scene(1)), table, directory=tmp_path, threads=1, opener=opener
    )
    gc.collect()

    kept = table[11]["mask"]
    assert (kept.shape, kept.dtype, kept.nbytes) == ((64, 64), np.dtype(np.uint8), 4096)
    assert kept.base is None  # it owns its memory, so it pins nothing else
    assert [source() for source in sources] == [None]  # the 4 MiB array is gone
    assert not kept.flags.writeable
    with pytest.raises(ValueError, match="read-only"):
        kept[0, 0] = 1


@pytest.mark.parametrize(
    ("given", "why"),
    [
        (np.zeros(SHARED_LIMIT + 1, np.uint8), "16385 bytes"),
        (np.zeros((64, 64), np.float64), "32768 bytes"),
        (np.asarray([object(), object()], dtype=object), "Python objects"),
    ],
    ids=["one byte over", "a 64 px map of float64", "objects"],
)
def test_a_shared_result_too_large_or_of_python_objects_stops_the_pass(
    tmp_path: Path, given: NDArray[Any], why: str
) -> None:
    opener = FakeOpener()

    def hand_on(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        shared["mask"] = given
        return {}

    subject = FakeSignalPass("subject", (A,), opener=opener, gives=("mask",), look=hand_on)
    table: dict[int, dict[str, NDArray[Any]]] = {}

    with pytest.raises(ValueError, match=r"'subject'.*'mask'") as caught:
        run_signal_pass(
            subject,
            previews(tmp_path, scene(1)),
            table,
            directory=tmp_path,
            threads=1,
            opener=opener,
        )

    assert why in str(caught.value)
    assert "mask" not in table.get(11, {})
    assert SHARED_LIMIT == 16 * 1024


def test_a_pass_may_read_and_hand_on_only_the_results_it_declares(tmp_path: Path) -> None:
    opener = FakeOpener()
    seen = previews(tmp_path, scene(1))

    def peek(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        shared.get("mask")
        return {}

    def hand_on(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        shared["depth"] = np.zeros(4, np.uint8)
        return {}

    def take_away(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        del shared["mask"]
        return {}

    table: dict[int, dict[str, NDArray[Any]]] = {11: {"mask": np.zeros(4, np.uint8)}}
    for model, doing in (
        (FakeSignalPass("peek", (A,), opener=opener, look=peek), "reads"),
        (FakeSignalPass("hand", (A,), opener=opener, gives=("mask",), look=hand_on), "hands on"),
        (FakeSignalPass("take", (A,), opener=opener, reads=("mask",), look=take_away), "away"),
    ):
        with pytest.raises(ValueError, match=f"{model.name!r}.*{doing}"):
            run_signal_pass(model, seen, table, directory=tmp_path, threads=1, opener=opener)

    assert list(table[11]) == ["mask"]


def test_a_pass_sees_only_the_shared_results_it_reads(tmp_path: Path) -> None:
    opener = FakeOpener()
    seen: list[tuple[list[str], int, bool]] = []

    def look(_preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        seen.append((list(shared), len(shared), "mask" in shared))
        # Asking for a result it does not read is an error, as reading one is.
        with pytest.raises(ValueError, match="'reader' reads the shared result 'depth'"):
            _ = "depth" in shared
        return {}

    table: dict[int, dict[str, NDArray[Any]]] = {
        11: {"mask": np.zeros(4, np.uint8), "depth": np.zeros(4, np.uint8)},
        12: {"depth": np.zeros(4, np.uint8)},
    }
    reader = FakeSignalPass("reader", (A,), opener=opener, reads=("mask",), look=look)
    run_signal_pass(
        reader,
        previews(tmp_path, scene(1), scene(2)),
        table,
        directory=tmp_path,
        threads=1,
        opener=opener,
    )

    # The depth map is there for both shots, but this pass does not read it: it sees no more
    # than the mask, and only for the shot that has one.
    assert seen == [(["mask"], 1, True), ([], 0, False)]


def test_a_model_signal_runs_as_a_signal_pass_of_its_one_reading(tmp_path: Path) -> None:
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (A,), opener=opener, score=in_turn(0.2, None))

    model = signal_pass(faces)
    results = run_signal_pass(
        model,
        previews(tmp_path, scene(1), scene(2)),
        {},
        directory=tmp_path,
        threads=1,
        opener=opener,
    )

    assert (model.name, model.files, model.readings, model.reads, model.gives) == (
        "faces",
        (A,),
        (faces,),
        (),
        (),
    )
    assert model.reads_preview
    assert results == {11: (SignalValue("faces", 2.0, 0.2, ("faces low",)),), 12: ()}
    assert faces.loads == [["a.onnx"]]
    assert opener.live == set()


# --- a pass that reads no preview ------------------------------------------------------------


def test_a_pass_that_reads_no_preview_never_opens_one(tmp_path: Path, opens: ImageOpens) -> None:
    opener = FakeOpener()
    folder = tmp_path / "previews"
    shots = previews(folder, scene(1), scene(2), scene(3))
    seen: list[tuple[int, int]] = []

    def count(preview: Image.Image, shared: Shared) -> dict[str, Reading]:
        seen.append(preview.size)
        mask = shared.get("mask")
        return {} if mask is None else {"covered": Reading(float(mask.mean()), 1.0)}

    blind = FakeSignalPass(
        "placement",
        (),
        opener=opener,
        readings=(Weight("covered"),),
        reads=("mask",),
        reads_preview=False,
        look=count,
    )
    # The first shot has a mask, the second none; the third has a mask but no preview.
    table: dict[int, dict[str, NDArray[Any]]] = {
        11: {"mask": np.full((2, 2), 3, np.uint8)},
        99: {"mask": np.full((2, 2), 5, np.uint8)},
    }
    opens.clear()

    results = run_signal_pass(blind, shots[:2], table, directory=tmp_path, threads=1, opener=opener)

    assert opens.under(folder) == []
    assert seen == [(0, 0), (0, 0)]
    # Only the shots with a preview are measured: one with none still gets no reading.
    assert results == {11: (SignalValue("covered", 3.0, 1.0),), 12: ()}
    assert 99 not in results
    assert opener.calls == []


def test_a_pass_that_reads_the_preview_opens_each_once(tmp_path: Path, opens: ImageOpens) -> None:
    opener = FakeOpener()
    folder = tmp_path / "previews"
    shots = previews(folder, scene(1), scene(2))
    looking = FakeSignalPass("subject", (A,), opener=opener)
    opens.clear()

    run_signal_pass(looking, shots, {}, directory=tmp_path, threads=1, opener=opener)

    assert opens.under(folder) == [path for _shot_id, path in shots]
    assert looking.sizes == [scene(1).size, scene(2).size]


def test_composition_reads_no_preview_and_every_other_default_pass_does() -> None:
    passes = {model.name: signal_pass(model) for model in DEFAULT_MODEL_SIGNALS}

    assert {name: model.reads_preview for name, model in passes.items()} == {
        "subject_sharpness": True,
        "closed_eyes": True,
        "composition": False,
        "detection": True,
        "depth": True,
        "aesthetic": True,
    }
    assert SubjectSharpness().reads_preview
    assert no_preview().size == (0, 0)
    assert no_preview().mode == "RGB"


def test_composition_measures_from_the_mask_without_opening_the_preview(
    tmp_path: Path, opens: ImageOpens
) -> None:
    folder = tmp_path / "previews"
    shots = previews(folder, scene(1))
    mask = np.zeros((43, 64), np.uint8)
    mask[17:26, 26:38] = 255
    opens.clear()

    results = run_signal_pass(
        Composition(),
        shots,
        {11: {SUBJECT_MASK: mask}},
        directory=tmp_path,
        threads=1,
        opener=FakeOpener(),
    )

    assert opens.under(folder) == []
    assert results[11][0].name == PLACEMENT


def test_a_signal_pass_is_taken_as_it_is_and_a_model_signal_is_not_one() -> None:
    opener = FakeOpener()
    composition = FakeSignalPass("composition", (A,), opener=opener)
    faces = FakeModelSignal("faces", (A,), opener=opener)

    assert signal_pass(composition) is composition
    assert isinstance(composition, SignalPass)
    assert not isinstance(faces, SignalPass)


def test_readings_of_lists_every_reading_each_pass_can_give_in_order() -> None:
    opener = FakeOpener()
    faces = FakeModelSignal("faces", (A,), opener=opener, default_weight=0.3)
    composition = FakeSignalPass(
        "composition", (B,), opener=opener, readings=(Weight("size", 1.0), Weight("place", 2.0))
    )

    found = readings_of([faces, composition])

    assert [(reading.name, reading.default_weight) for reading in found] == [
        ("faces", 0.3),
        ("size", 1.0),
        ("place", 2.0),
    ]
    assert readings_of([]) == ()


def test_the_tuning_knows_every_reading_the_default_passes_can_give() -> None:
    """The weights panel and the tuning file list ``TUNED_SIGNALS``: each reading must be there."""
    assert [signal.name for signal in TUNED_SIGNALS] == [
        *(signal.name for signal in DEFAULT_SIGNALS),
        *(reading.name for reading in readings_of(DEFAULT_MODEL_SIGNALS)),
    ]


def test_a_fake_signal_pass_has_the_shape_of_a_signal_pass() -> None:
    """Checked by mypy as much as at run time: the fakes must fit the protocols."""
    opener = FakeOpener()
    model: SignalPass = FakeSignalPass(
        "composition", (A,), opener=opener, readings=(Weight("size", 0.5),), reads=("mask",)
    )
    weighted: Weighted = Weight("size", 0.5)

    assert (model.name, model.files, model.readings, model.reads, model.gives) == (
        "composition",
        (A,),
        (weighted,),
        ("mask",),
        (),
    )
