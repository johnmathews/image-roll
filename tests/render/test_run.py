"""Rendering a roll or a folder: what is skipped, what is refused, and what a failure leaves."""

from __future__ import annotations

import errno
import fcntl
import hashlib
import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from time import monotonic
from typing import Any, NamedTuple

import numpy as np
import pytest

from image_roll.catalogue.models import Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import (
    ENV_CATALOGUE_DB,
    ENV_DARKTABLE_CLI,
    ENV_EXIFTOOL,
    ENV_PHOTOS_ROOT,
    Settings,
)
from image_roll.heavy_work import BusyError, analysis_turn, render_turn
from image_roll.preview_cache import drop_roll
from image_roll.progress.record import Phase, RunKind
from image_roll.progress.stop import STOPPED_MESSAGE
from image_roll.progress.writer import ProgressWriter
from image_roll.promote.promote import promote_roll
from image_roll.render import run as run_module
from image_roll.render.check import tiff_fault
from image_roll.render.errors import EngineError, NoRoomError, RenderError, Why
from image_roll.render.recipe import RECIPE
from image_roll.render.run import (
    AREA,
    OUTSIDE,
    NotRendered,
    Rendered,
    RenderSummary,
    render_file,
    render_folder,
    render_roll,
)
from tests.analysis.dng import dng_bytes
from tests.ingest.support import finish_roll
from tests.progress.support import only_record
from tests.promote.rolls import RAW_ONLY, ROLL, BuiltRoll, build_roll, snapshot
from tests.render.conftest import originals
from tests.render.stub import StubEngine, StubExiftool, picture
from tests.support.decisions import keep_all_but

#: A name the render stage gives a work folder.
WORK_FOLDER = "render-abcd1234"
RAF = "DCIM/100TEST/IMG_0001.RAF"
DNG = "DCIM/100TEST/IMG_0002.DNG"


def sha256_of(built: BuiltRoll, path: str) -> str:
    return hashlib.sha256(built.contents[path]).hexdigest()


def names_in_cache(settings: Settings) -> set[str]:
    return {path.name for path in (settings.previews / AREA).rglob("*") if path.is_file()}


def reasons(summary: RenderSummary) -> dict[str, str]:
    return {each.name: each.reason for each in summary.failed}


def rendered_names(settings: Settings, built: BuiltRoll, *paths: str) -> set[str]:
    return {render_file(settings, built.name, sha256_of(built, path)).name for path in paths}


# --- a whole roll --------------------------------------------------------------------------


def test_every_raw_file_gets_a_render_named_for_its_checksum_and_the_recipe(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    heard: list[Any] = []
    summary = render_roll(settings, catalogue, ROLL, on_file=heard.append)

    assert (summary.made, summary.reused, summary.failed) == (2, 0, ())
    assert heard == list(summary.files)
    assert [each.name for each in summary.files] == [RAF, DNG]
    for each, path in zip(summary.files, (RAF, DNG), strict=True):
        assert isinstance(each, Rendered)
        sha256 = sha256_of(built, path)
        folder = settings.previews / AREA / ROLL
        assert each.path == folder / f"{sha256}.{RECIPE.identity}.tif"
        assert each.path.read_bytes() == (stub.folder / "picture.tif").read_bytes()
    assert names_in_cache(settings) == rendered_names(settings, built, RAF, DNG)
    assert not settings.render_scratch.exists()


def test_darktable_gets_a_copy_and_its_sidecar_never_lands_beside_an_original(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    before = originals(settings)

    render_roll(settings, catalogue, ROLL)

    assert originals(settings) == before
    for call, path in zip(stub.calls, (RAF, DNG), strict=True):
        assert Path(call["argv"][0]).is_relative_to(settings.render_scratch)
        assert call["raw_sha256"] == sha256_of(built, path)
        assert call["output_was_there"] is False
        # The first file's copy is gone when the second is rendered.
        assert call["beside_raw"] == ["darktable", f"photo{Path(path).suffix}"]


def test_a_second_run_renders_nothing_again(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    render_roll(settings, catalogue, ROLL)
    before = snapshot(settings.previews)

    again = render_roll(settings, catalogue, ROLL)

    assert (again.made, again.reused) == (0, 2)
    assert len(stub.calls) == 2
    assert snapshot(settings.previews) == before


def test_a_changed_recipe_makes_another_render_beside_the_first(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    render_roll(settings, catalogue, ROLL)
    other = replace(RECIPE, xmp=RECIPE.xmp + b"\n")

    summary = render_roll(settings, catalogue, ROLL, recipe=other)

    assert summary.made == 2
    assert len(names_in_cache(settings)) == 4


def test_a_damaged_render_is_made_again(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    render_roll(settings, catalogue, ROLL)
    path = render_file(settings, ROLL, sha256_of(built, RAF))
    whole = path.read_bytes()
    path.write_bytes(whole[:5000])

    summary = render_roll(settings, catalogue, ROLL)

    assert (summary.made, summary.reused) == (1, 1)
    assert path.read_bytes() == whole


@pytest.mark.parametrize(
    "name", [RAW_ONLY, DNG, "IMG_0002", "IMG_0002.DNG"], ids=["shot", "path", "stem", "file"]
)
def test_one_shot_or_file_can_be_named(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, name: str
) -> None:
    summary = render_roll(settings, catalogue, ROLL, [name])
    assert [each.name for each in summary.files] == [DNG]


@pytest.mark.parametrize("name", ["IMG_9999", "IMG_0003", "IMG_0001.JPG"])
def test_a_name_without_a_raw_file_is_refused_before_anything_is_rendered(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, name: str
) -> None:
    with pytest.raises(RenderError, match=f"{name}: roll {ROLL} has no RAW file"):
        render_roll(settings, catalogue, ROLL, [RAW_ONLY, name])
    assert stub.calls == []


def test_a_closed_rolls_keepers_are_rendered_from_the_library_and_the_rest_left_out(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    finish_roll(settings, ROLL, not_kept=(RAW_ONLY,))
    stages = {str(each.rel_path): each.stage for each in catalogue.list_files()}
    assert (stages[RAF], stages[DNG]) == (Stage.ARCHIVED, Stage.SET_ASIDE)

    summary = render_roll(settings, catalogue, ROLL)

    assert [each.name for each in summary.files] == [RAF]
    assert summary.not_kept == 1
    assert stub.calls[0]["raw_sha256"] == sha256_of(built, RAF)
    with pytest.raises(RenderError, match="was not kept"):
        render_roll(settings, catalogue, ROLL, [RAW_ONLY])


# --- one file goes wrong -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("how", "reason"),
    [
        ("nothing", "wrote no picture"),
        ("cut short", "no good"),
        ("killed", "ran out of memory"),
    ],
)
def test_a_file_darktable_fails_on_is_reported_and_the_others_are_rendered(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    stub: StubEngine,
    how: str,
    reason: str,
) -> None:
    stub.goes(how, sha256_of(built, RAF))

    summary = render_roll(settings, catalogue, ROLL)

    assert summary.made == 1
    assert list(reasons(summary)) == [RAF] and reason in reasons(summary)[RAF]
    # Nothing under the failed file's checksum, whole or not.
    assert names_in_cache(settings) == rendered_names(settings, built, DNG)


def test_a_broken_picture_never_has_a_renders_name(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    stub: StubEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The check comes before the rename: while it runs, only the temporary name is there."""
    real = tiff_fault
    seen: list[set[str]] = []

    def watched(path: Path, **options: Any) -> str | None:
        seen.append(names_in_cache(settings))
        return real(path, **options)

    monkeypatch.setattr(run_module, "tiff_fault", watched)
    render_roll(settings, catalogue, ROLL, [RAW_ONLY])

    sha256 = sha256_of(built, DNG)
    assert seen == [{f".{sha256}.{RECIPE.identity}.part.tif"}]


def test_a_render_is_on_the_disk_before_it_gets_its_name(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a power cut a file with a render's name must be whole."""
    flushed: list[tuple[str, set[str]]] = []
    monkeypatch.setattr(
        run_module, "_flush", lambda path: flushed.append((path.name, names_in_cache(settings)))
    )
    render_roll(settings, catalogue, ROLL, [RAW_ONLY])

    unfinished = f".{sha256_of(built, DNG)}.{RECIPE.identity}.part.tif"
    assert flushed == [
        (unfinished, {unfinished}),
        (ROLL, rendered_names(settings, built, DNG)),
    ]


def test_what_a_killed_run_left_is_removed_before_darktable_starts(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    """darktable writes beside a file that is there, under another name."""
    path = render_file(settings, ROLL, sha256_of(built, DNG))
    path.parent.mkdir(parents=True)
    path.with_name(f".{path.stem}.part.tif").write_bytes(b"half")

    assert render_roll(settings, catalogue, ROLL, [RAW_ONLY]).made == 1
    assert [call["output_was_there"] for call in stub.calls] == [False]


def test_a_shot_the_approval_leaves_out_during_the_run_gets_no_render(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    def approve(result: Any) -> None:
        if isinstance(result, Rendered):
            keep_all_but(catalogue, built.roll.id, [RAW_ONLY])
            promote_roll(catalogue, settings, ROLL)

    summary = render_roll(settings, catalogue, ROLL, on_file=approve)

    assert reasons(summary) == {DNG: "its shot was not kept"}
    assert names_in_cache(settings) == rendered_names(settings, built, RAF)


def test_a_file_whose_checksum_no_longer_matches_is_not_rendered(
    settings: Settings, catalogue: Catalogue, stub: StubEngine
) -> None:
    built = build_roll(settings, catalogue, changed_on_disk=[RAF])

    summary = render_roll(settings, catalogue, ROLL)

    assert "no longer what its checksum says" in reasons(summary)[RAF]
    assert [call["raw_sha256"] for call in stub.calls] == [sha256_of(built, DNG)]
    assert names_in_cache(settings) == rendered_names(settings, built, DNG)


def test_a_file_that_is_missing_is_reported(settings: Settings, catalogue: Catalogue) -> None:
    build_roll(settings, catalogue, missing_on_disk=[RAF])
    summary = render_roll(settings, catalogue, ROLL)
    assert "not where the catalogue says" in reasons(summary)[RAF]
    assert summary.made == 1


def test_a_disk_error_costs_one_file(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = run_module._copied

    def failing(source: Path, target: Path | None, alive: Callable[[], None]) -> str:
        if source.name == "IMG_0001.RAF":
            raise OSError(errno.EIO, os.strerror(errno.EIO), str(source))
        return real(source, target, alive)

    monkeypatch.setattr(run_module, "_copied", failing)
    summary = render_roll(settings, catalogue, ROLL)
    assert os.strerror(errno.EIO) in reasons(summary)[RAF]
    assert summary.made == 1


def test_a_roll_retired_during_a_render_leaves_no_render_behind(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    finish_roll(settings, ROLL, keep_all=True)
    roll = catalogue.get_roll(ROLL)
    real = tiff_fault

    def retire_first(path: Path, **options: Any) -> str | None:
        fault = real(path, **options)
        if catalogue.retirable_rolls():
            catalogue.retire_roll(roll.id, actor="test")
            drop_roll(settings, ROLL)
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(settings.previews.parent / "kept.tif", path)
        return fault

    shutil.copy(Path(settings.darktable_cli).with_name("picture.tif"), settings.cull / "kept.tif")
    monkeypatch.setattr(run_module, "tiff_fault", retire_first)

    summary = render_roll(settings, catalogue, ROLL)

    assert summary.made == 0
    assert all("left the catalogue" in reason for reason in reasons(summary).values())
    assert names_in_cache(settings) == set()


# --- what stops a run ----------------------------------------------------------------------


class Usage(NamedTuple):
    total: int
    used: int
    free: int


def disk_with(monkeypatch: pytest.MonkeyPatch, free: Callable[[Path], int]) -> None:
    monkeypatch.setattr(shutil, "disk_usage", lambda folder: Usage(10**13, 0, free(Path(folder))))


def test_no_room_for_the_next_file_stops_the_run_and_keeps_what_is_done(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    stub: StubEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    room = run_module.ROOM_FOR_A_RENDER
    cache = settings.previews / AREA / ROLL
    disk_with(
        monkeypatch,
        lambda folder: room - len(stub.calls) if folder == cache else 10**12,
    )

    with pytest.raises(NoRoomError) as caught:
        render_roll(settings, catalogue, ROLL)

    assert str(cache) in caught.value.message and "1 of this run's files" in caught.value.message
    assert names_in_cache(settings) == rendered_names(settings, built, RAF)
    monkeypatch.undo()
    assert render_roll(settings, catalogue, ROLL).made == 1


def test_no_room_for_the_copy_beside_the_catalogue_stops_the_run(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    stub: StubEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disk_with(
        monkeypatch,
        lambda folder: 10**6 if folder == settings.render_scratch else 10**12,
    )
    with pytest.raises(NoRoomError, match=str(settings.render_scratch)):
        render_roll(settings, catalogue, ROLL)
    assert stub.calls == []


def test_a_wrong_engine_stops_the_run_and_the_app_shows_why(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    stub.says_version("darktable 5.4.1")
    progress = ProgressWriter(settings.progress_dir, RunKind.RENDER, roll=ROLL)

    with pytest.raises(EngineError):
        render_roll(settings, catalogue, ROLL, progress=progress)

    record = only_record(settings.progress_dir)
    assert (record["kind"], record["phase"], record["roll"]) == ("render", "failed", ROLL)
    assert "5.4.1" in record["error"]["message"]


def test_a_dataset_that_is_not_mounted_stops_the_run(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    settings.previews.rmdir()
    with pytest.raises(RenderError, match="is missing"):
        render_roll(settings, catalogue, ROLL)
    assert not settings.previews.exists()


def test_a_link_where_the_scratch_folder_belongs_is_not_followed(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    """Not even when the folder behind it holds what looks like a killed run's leftovers."""
    (settings.cull / "elsewhere" / WORK_FOLDER).mkdir(parents=True)
    settings.render_scratch.symlink_to(settings.cull / "elsewhere")
    with pytest.raises(RenderError, match="work folder"):
        render_roll(settings, catalogue, ROLL)
    assert stub.calls == []
    assert (settings.cull / "elsewhere" / WORK_FOLDER).is_dir()


def test_the_scratch_clean_up_removes_only_what_a_render_made(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, tmp_path: Path
) -> None:
    """Whatever a person put there stays, and so does everything behind a link."""
    scratch = settings.render_scratch
    leftover = scratch / WORK_FOLDER / "darktable"
    leftover.mkdir(parents=True)
    (scratch / WORK_FOLDER / "photo.RAF").write_bytes(b"a killed run's copy")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "mine.raf").write_bytes(b"the only copy")
    (leftover / "link").symlink_to(elsewhere)
    (scratch / "render-linked00").symlink_to(elsewhere)
    (scratch / "file").mkdir()
    (scratch / "file" / "mine.raf").write_bytes(b"the only copy")
    (scratch / "mine.raf").write_bytes(b"the only copy")

    assert render_roll(settings, catalogue, ROLL).made == 2

    assert {path.name for path in scratch.iterdir()} == {"mine.raf", "file", "render-linked00"}
    assert (scratch / "file" / "mine.raf").read_bytes() == b"the only copy"
    assert (elsewhere / "mine.raf").read_bytes() == b"the only copy"


@pytest.mark.parametrize("turn", [analysis_turn, render_turn])
def test_nothing_is_rendered_while_an_analysis_or_a_render_runs(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, turn: Any
) -> None:
    with turn(settings), pytest.raises(BusyError, match="Couldn't start the render"):
        render_roll(settings, catalogue, ROLL)
    assert stub.calls == []
    assert render_roll(settings, catalogue, ROLL).made == 2


# --- progress and a kill -------------------------------------------------------------------


def test_the_progress_counts_the_files_still_to_render(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, monkeypatch: pytest.MonkeyPatch
) -> None:
    render_roll(settings, catalogue, ROLL, [RAW_ONLY])
    progress = ProgressWriter(settings.progress_dir, RunKind.RENDER, roll=ROLL)
    totals: list[int | None] = []
    real = progress.phase

    def phase(phase: Phase, *, files_total: int | None = None, **options: int) -> None:
        totals.append(files_total)
        real(phase, files_total=files_total, **options)

    monkeypatch.setattr(progress, "phase", phase)
    render_roll(settings, catalogue, ROLL, progress=progress)

    assert totals == [1]
    record = only_record(settings.progress_dir)
    assert (record["phase"], record["files_done"]) == ("finished", 2)


def started(
    settings: Settings,
    stub: StubEngine,
    *,
    arguments: tuple[str, ...] = (ROLL,),
    **environment: str,
) -> subprocess.Popen[str]:
    """``image-roll render`` of the roll, in a process of its own."""
    env = {name: value for name, value in os.environ.items() if name != ENV_CATALOGUE_DB}
    env |= {
        ENV_PHOTOS_ROOT: str(settings.photos_root),
        ENV_DARKTABLE_CLI: str(stub.program),
        ENV_EXIFTOOL: settings.exiftool,
    }
    return subprocess.Popen(
        [sys.executable, "-m", "image_roll.cli", "render", *arguments],
        env=env | environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def test_a_command_that_ends_too_early_is_not_waited_for(stub: StubEngine) -> None:
    ends = [sys.executable, "-c", "import sys; sys.exit('there is no such roll')"]
    child = subprocess.Popen(ends, stderr=subprocess.PIPE, text=True)
    start = monotonic()
    with pytest.raises(AssertionError, match=r"ended with 1 .*there is no such roll"):
        stub.wait_until_held(child)
    assert monotonic() - start < 30


@pytest.mark.parametrize("sent", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_stopped_run_ends_darktable_first_and_records_the_stop(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    stub: StubEngine,
    sent: signal.Signals,
) -> None:
    """Only the command gets the signal here, as when a person kills it by its id."""
    before = originals(settings)
    stub.goes("held", sha256_of(built, DNG))
    child = started(settings, stub)
    try:
        stub.wait_until_held(child)
        child.send_signal(sent)
        child.communicate(timeout=60)
        assert child.returncode == -sent
        with render_turn(settings):  # Refused while darktable still ran.
            pass
    finally:
        child.kill()
        child.communicate()
    record = only_record(settings.progress_dir)
    assert record["phase"] == "failed"
    if sent != signal.SIGINT:
        assert record["error"]["message"] == STOPPED_MESSAGE
    assert originals(settings) == before


@pytest.mark.skipif(shutil.which("setpriv") is None, reason="setpriv is Linux only")
def test_darktable_ends_with_a_command_that_is_killed_outright(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine
) -> None:
    stub.goes("held", sha256_of(built, DNG))
    child = started(settings, stub)
    try:
        stub.wait_until_held(child)
    finally:
        child.kill()
        child.communicate()
    with settings.heavy_work_lock.open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # Returns only if the kernel ended darktable.


def test_a_killed_run_goes_on_where_it_was(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, stub: StubEngine, tmp_path: Path
) -> None:
    """Without ``setpriv`` on its path, a killed command leaves darktable running."""
    before = originals(settings)
    stub.goes("held", sha256_of(built, DNG))
    (tmp_path / "empty").mkdir()
    child = started(settings, stub, PATH=str(tmp_path / "empty"))
    try:
        stub.wait_until_held(child)
    finally:
        child.kill()
        said, _ = child.communicate()
    assert child.returncode == -signal.SIGKILL
    assert said.startswith(f"{RAF}: rendered")
    unfinished = f".{sha256_of(built, DNG)}.{RECIPE.identity}.part.tif"
    assert names_in_cache(settings) == {*rendered_names(settings, built, RAF), unfinished}
    assert settings.render_scratch.exists()
    assert originals(settings) == before

    # darktable outlived the command, and still has the memory: nothing starts beside it.
    stub.goes("well", sha256_of(built, DNG))
    with pytest.raises(BusyError, match="another render") as caught:
        render_roll(settings, catalogue, ROLL)
    assert "pgrep -l darktable-cli" in (caught.value.hint or "")

    stub.end()
    with settings.heavy_work_lock.open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # Returns once the kernel has ended darktable.
    summary = render_roll(settings, catalogue, ROLL)

    assert (summary.made, summary.reused) == (1, 1)
    assert names_in_cache(settings) == rendered_names(settings, built, RAF, DNG)
    assert not settings.render_scratch.exists()


# --- the camera's exposure compensation ----------------------------------------------------

PHOTO, MAIN = "ExifIFD:ExposureCompensation", "IFD0:ExposureCompensation"


@pytest.fixture
def shots(tmp_path: Path) -> Path:
    """Three RAW files. The one in the middle was taken with exposure compensation."""
    path = tmp_path / "shots"
    path.mkdir()
    (path / "a.raf").write_bytes(b"one photo")
    (path / "b.nef").write_bytes(f"another <{PHOTO}=0.33> photo".encode())
    (path / "c.dng").write_bytes(b"a third photo")
    return path


def test_darktable_gets_a_copy_without_the_compensation_and_the_original_keeps_it(
    settings: Settings, shots: Path, stub: StubEngine, exiftool: StubExiftool
) -> None:
    before = snapshot(shots)

    summary = render_folder(settings, shots)

    assert (summary.made, summary.failed) == (3, ())
    assert stub.raws == [b"one photo", f"another <{PHOTO}=0> photo".encode(), b"a third photo"]
    assert snapshot(shots) == before
    # The render is filed under the original's checksum, not under the changed copy's.
    sha256 = hashlib.sha256((shots / "b.nef").read_bytes()).hexdigest()
    assert render_file(settings, OUTSIDE, sha256).is_file()
    # Only the scratch copy was named to exiftool, and nothing is left beside it.
    scratch = settings.render_scratch
    assert all(Path(call["argv"][-1]).is_relative_to(scratch) for call in exiftool.calls)
    assert [call["beside_raw"] for call in stub.calls][1] == ["darktable", "photo.nef"]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (f"<{MAIN}=-1.3>", f"<{MAIN}=0>"),
        (f"<{PHOTO}=1><{MAIN}=1>", f"<{PHOTO}=0><{MAIN}=0>"),
        (f"<{PHOTO}=0><{MAIN}=1>", f"<{PHOTO}=0><{MAIN}=0>"),
        # Not a number, as after a division by zero: nobody can say that it is 0.
        (f"<{PHOTO}=undef>", f"<{PHOTO}=0>"),
    ],
)
def test_each_place_darktable_reads_the_compensation_from_is_set_to_0(
    settings: Settings, tmp_path: Path, stub: StubEngine, before: str, after: str
) -> None:
    folder = tmp_path / "one"
    folder.mkdir()
    (folder / "a.dng").write_text(before)
    assert render_folder(settings, folder).made == 1
    assert stub.raws == [after.encode()]


@pytest.mark.parametrize(
    "content", ["no tag", f"<{PHOTO}=0>", "<Canon:ExposureCompensation=1>", "<ExifIFD:ISO=200>"]
)
def test_a_copy_with_nothing_to_undo_is_not_written(
    settings: Settings, tmp_path: Path, stub: StubEngine, exiftool: StubExiftool, content: str
) -> None:
    folder = tmp_path / "one"
    folder.mkdir()
    (folder / "a.dng").write_text(content)
    assert render_folder(settings, folder).made == 1
    assert exiftool.writes == []
    assert stub.raws == [content.encode()]


@pytest.mark.parametrize(
    ("how", "why"),
    [
        ("refuses", "Error: Can't write this"),
        ("changes nothing", "it still says 0.33"),
    ],
)
def test_a_compensation_that_cannot_be_taken_out_costs_that_file(
    settings: Settings,
    shots: Path,
    stub: StubEngine,
    exiftool: StubExiftool,
    how: str,
    why: str,
) -> None:
    exiftool.goes(how)

    summary = render_folder(settings, shots)

    reason = reasons(summary)
    assert list(reason) == ["b.nef"]
    assert "exposure compensation" in reason["b.nef"] and why in reason["b.nef"]
    assert f"The original at {shots / 'b.nef'} was not touched" in reason["b.nef"]
    assert "pgrade exiftool" in reason["b.nef"]
    assert summary.made == 2
    assert stub.raws == [b"one photo", b"a third photo"]
    assert not settings.render_scratch.exists()


def test_a_copy_exiftool_cannot_read_is_not_rendered(
    settings: Settings, shots: Path, stub: StubEngine, exiftool: StubExiftool
) -> None:
    """Its compensation is unknown, and darktable might undo it."""
    exiftool.goes("cannot read")
    summary = render_folder(settings, shots)
    assert "Unknown file type" in reasons(summary)["a.raf"]
    assert (summary.made, stub.calls) == (0, [])


def test_a_copy_with_other_bytes_is_refused_before_exiftool_sees_it(
    settings: Settings, catalogue: Catalogue, exiftool: StubExiftool
) -> None:
    build_roll(settings, catalogue, changed_on_disk=[RAF], shots=["DCIM/100TEST/IMG_0001"])
    assert RAF in reasons(render_roll(settings, catalogue, ROLL))
    assert exiftool.calls == []


def test_a_recipe_that_zeroes_nothing_needs_no_exiftool(
    settings: Settings, shots: Path, stub: StubEngine, tmp_path: Path
) -> None:
    without = replace(settings, exiftool=str(tmp_path / "nowhere"))
    summary = render_folder(without, shots, recipe=replace(RECIPE, zeroed_tags=()))
    assert summary.made == 3
    assert stub.raws[1] == (shots / "b.nef").read_bytes()


def test_a_missing_exiftool_stops_the_run_before_anything_is_rendered(
    settings: Settings, shots: Path, stub: StubEngine, tmp_path: Path
) -> None:
    without = replace(settings, exiftool=str(tmp_path / "nowhere"))
    with pytest.raises(RenderError, match="exiftool") as caught:
        render_folder(without, shots)
    assert "Nothing was rendered" in caught.value.message
    assert "Install exiftool" in (caught.value.hint or "")
    assert stub.calls == []


def test_exiftool_gets_nothing_of_the_callers_environment(
    settings: Settings,
    shots: Path,
    exiftool: StubExiftool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A settings file in the user's home can hold code, and exiftool would run it."""
    monkeypatch.setenv("SECRET", "x")
    render_folder(settings, shots)
    for call in exiftool.calls:
        assert "SECRET" not in call["env"]
        assert Path(call["env"]["HOME"]).is_relative_to(settings.render_scratch)


def test_exiftool_holds_the_lock_so_nothing_starts_beside_one_that_is_left(
    settings: Settings, shots: Path, exiftool: StubExiftool
) -> None:
    render_folder(settings, shots)
    lock = settings.heavy_work_lock.stat().st_ino
    assert exiftool.calls
    assert all(lock in call["open"] for call in exiftool.calls)


def test_the_room_check_counts_exiftools_second_copy(
    settings: Settings, shots: Path, stub: StubEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    needed = run_module.ROOM_BESIDE_THE_COPY + 2 * (shots / "a.raf").stat().st_size
    scratch = settings.render_scratch
    disk_with(monkeypatch, lambda folder: needed - 1 if folder == scratch else 10**12)
    with pytest.raises(NoRoomError, match=str(scratch)):
        render_folder(settings, shots, ["a"])
    disk_with(monkeypatch, lambda folder: needed if folder == scratch else 10**12)
    assert render_folder(settings, shots, ["a"]).made == 1


def test_what_a_kill_during_the_write_leaves_is_removed_by_the_next_run(
    settings: Settings, shots: Path, stub: StubEngine, exiftool: StubExiftool
) -> None:
    before = snapshot(shots)
    exiftool.goes("killed")

    child = started(settings, stub, arguments=("--from", str(shots), "b"))
    child.communicate(timeout=60)

    assert child.returncode == -signal.SIGKILL
    [folder] = settings.render_scratch.iterdir()
    assert "photo.nef_exiftool_tmp" in {path.name for path in folder.iterdir()}
    with settings.heavy_work_lock.open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # exiftool holds it too: returns once it has ended.
    exiftool.goes("well")
    assert render_folder(settings, shots, ["b"]).made == 1
    assert not settings.render_scratch.exists()
    assert snapshot(shots) == before


# --- files outside the pipeline ------------------------------------------------------------


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """Photos exported from elsewhere: two RAW files with the same bytes, and other things."""
    path = tmp_path / "exported"
    (path / "deeper").mkdir(parents=True)
    (path / "a.raf").write_bytes(b"one photo")
    (path / "b.RAF").write_bytes(b"one photo")
    (path / "c.nef").write_bytes(b"another photo")
    (path / "c.jpg").write_bytes(b"its picture")
    (path / "deeper" / "d.nef").write_bytes(b"not looked at")
    return path


def test_a_folder_outside_the_rolls_is_rendered_and_only_read(
    settings: Settings, folder: Path, stub: StubEngine
) -> None:
    before = snapshot(folder)

    summary = render_folder(settings, folder)

    assert snapshot(folder) == before
    assert [each.name for each in summary.files] == ["a.raf", "b.RAF", "c.nef"]
    assert summary.folder == settings.previews / AREA / OUTSIDE
    # Two files with the same bytes share one render.
    first, second, _ = summary.files
    assert isinstance(first, Rendered) and isinstance(second, Rendered)
    assert first.path == second.path
    assert (summary.made, summary.reused, len(stub.calls)) == (2, 1, 2)
    assert render_folder(settings, folder).reused == 3


def test_the_files_macos_writes_beside_the_photos_are_no_photos(
    settings: Settings, folder: Path
) -> None:
    (folder / "._c.nef").write_bytes(b"no photo")

    summary = render_folder(settings, folder)

    assert [each.name for each in summary.files] == ["a.raf", "b.RAF", "c.nef"]


def test_files_of_a_folder_can_be_named(settings: Settings, folder: Path) -> None:
    summary = render_folder(settings, folder, ["c"])
    assert [each.name for each in summary.files] == ["c.nef"]
    with pytest.raises(RenderError, match=r"z: .* has no RAW file"):
        render_folder(settings, folder, ["c", "z"])


def test_a_file_that_changes_after_it_was_checksummed_is_not_rendered(
    settings: Settings, folder: Path, stub: StubEngine
) -> None:
    def change(result: Any) -> None:
        (folder / "c.nef").write_bytes(b"changed meanwhile")

    summary = render_folder(settings, folder, on_file=change)

    assert "no longer what its checksum says" in reasons(summary)["c.nef"]
    assert len(stub.calls) == 1


def test_a_file_of_a_folder_that_cannot_be_read_costs_that_file(
    settings: Settings, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = run_module._copied

    def failing(source: Path, target: Path | None, alive: Callable[[], None]) -> str:
        if source.name == "a.raf":
            raise OSError(errno.EIO, os.strerror(errno.EIO))
        return real(source, target, alive)

    monkeypatch.setattr(run_module, "_copied", failing)
    summary = render_folder(settings, folder)
    assert summary.files[0] == NotRendered("a.raf", os.strerror(errno.EIO), Why.DISK)
    assert summary.made == 2


def test_a_rolls_own_folder_is_refused(
    settings: Settings, built: BuiltRoll, stub: StubEngine
) -> None:
    for inside in (settings.inbox / ROLL / "DCIM", settings.rejected):
        with pytest.raises(RenderError, match="belong to a roll"):
            render_folder(settings, inside)
    assert stub.calls == []


@pytest.mark.parametrize("where", ["itself", "inside", "linked", "linked inside"])
def test_the_scratch_folder_is_refused_and_keeps_its_files(
    settings: Settings, stub: StubEngine, tmp_path: Path, where: str
) -> None:
    inside = settings.render_scratch / "mine"
    inside.mkdir(parents=True)
    for folder in (settings.render_scratch, inside):
        (folder / "a.raf").write_bytes(b"the only copy")
    folder = inside if "inside" in where else settings.render_scratch
    if "linked" in where:
        (tmp_path / "link").symlink_to(folder)
        folder = tmp_path / "link"
    before = snapshot(settings.render_scratch)

    with pytest.raises(RenderError, match="work folder"):
        render_folder(settings, folder)

    assert snapshot(settings.render_scratch) == before
    assert stub.calls == []


def test_a_photo_beside_the_scratch_folder_is_rendered_and_stays(settings: Settings) -> None:
    (settings.render_scratch.parent / "a.raf").write_bytes(b"the only copy")
    assert render_folder(settings, settings.render_scratch.parent).made == 1
    assert (settings.render_scratch.parent / "a.raf").read_bytes() == b"the only copy"


def test_the_library_and_the_cache_are_only_read(settings: Settings) -> None:
    folders = (settings.library / "2026", settings.previews / AREA / OUTSIDE)
    for number, folder in enumerate(folders):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "a.raf").write_bytes(b"the only copy %d" % number)
        assert render_folder(settings, folder).made == 1
        assert (folder / "a.raf").read_bytes() == b"the only copy %d" % number


def test_a_link_to_a_rolls_folder_is_refused(
    settings: Settings, built: BuiltRoll, stub: StubEngine, tmp_path: Path
) -> None:
    (tmp_path / "link").symlink_to(settings.inbox / ROLL / "DCIM" / "100TEST")
    with pytest.raises(RenderError, match="belong to a roll"):
        render_folder(settings, tmp_path / "link")
    assert stub.calls == []


@pytest.mark.parametrize("pixels", [(64, 96), (1000, 1500)])
def test_a_small_raw_file_is_rendered_once(
    settings: Settings, tmp_path: Path, stub: StubEngine, pixels: tuple[int, int]
) -> None:
    """The size a render must have is judged when it is made, and not again on a rerun."""
    folder = tmp_path / "exported"
    folder.mkdir()
    (folder / "a.dng").write_bytes(dng_bytes(np.full(pixels, 4000, dtype=np.uint16)))
    stub.makes(picture(pixels[0] * 3 // 4, pixels[1] * 3 // 4))

    assert render_folder(settings, folder).made == 1
    assert render_folder(settings, folder).reused == 1
    assert len(stub.calls) == 1


def test_a_picture_much_smaller_than_the_raw_file_is_no_render(
    settings: Settings, tmp_path: Path, stub: StubEngine
) -> None:
    """1.5 megapixels of 4: enough for a RAW of unknown size, and not for this one."""
    folder = tmp_path / "exported"
    folder.mkdir()
    (folder / "a.dng").write_bytes(dng_bytes(np.full((2000, 2000), 4000, dtype=np.uint16)))

    summary = render_folder(settings, folder)

    assert "the RAW has 4,000,000 pixels" in reasons(summary)["a.dng"]


def test_a_folder_that_is_not_there_is_refused(settings: Settings, tmp_path: Path) -> None:
    with pytest.raises(RenderError, match="Couldn't render the files in"):
        render_folder(settings, tmp_path / "nowhere")


# --- the clean-up --------------------------------------------------------------------------


def test_the_caches_clean_up_takes_a_rolls_renders_and_no_others(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll, folder: Path
) -> None:
    render_roll(settings, catalogue, ROLL)
    render_folder(settings, folder)
    # As a killed run leaves it.
    unfinished = render_file(settings, ROLL, sha256_of(built, RAF))
    unfinished.with_name(f".{unfinished.stem}.part.tif").write_bytes(b"half")

    dropped = drop_roll(settings, ROLL)

    assert (dropped.removed, dropped.left) == (3, ())
    assert not (settings.previews / AREA / ROLL).exists()
    assert len(names_in_cache(settings)) == 2


def test_the_close_takes_the_render_of_a_shot_that_was_not_kept(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    render_roll(settings, catalogue, ROLL)

    finish_roll(settings, ROLL, not_kept=(RAW_ONLY,))

    assert names_in_cache(settings) == rendered_names(settings, built, RAF)
