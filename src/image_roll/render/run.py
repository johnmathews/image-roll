"""Render the RAW files of a roll, or of a folder outside the pipeline, one at a time.

A render is found by the original's SHA-256 and the recipe (ADR-0031), so a run skips every
file that has one: a stopped run is resumed by starting it again. A render gets its name only
once it has been read back, so a file with that name is always whole.

darktable never sees an original. The bytes are copied to a scratch folder and checksummed on
the way, and only a copy with the expected checksum is rendered. So darktable can write
nothing beside an original, and no render is filed under the checksum of other bytes. After
the checksum the camera's exposure compensation is taken out of that copy (ADR-0036).
``docs/render.md``.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import re
import shutil
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

from image_roll.catalogue.formats import classify
from image_roll.catalogue.models import FileKind, FileRecord, Stage
from image_roll.catalogue.store import Catalogue, UnknownFileError
from image_roll.config import Settings
from image_roll.heavy_work import render_turn
from image_roll.originals import locate_original
from image_roll.preview_cache import cache_file
from image_roll.progress.record import Phase
from image_roll.progress.writer import Progress
from image_roll.render.check import header_fault, raw_pixels, tiff_fault
from image_roll.render.copy_tags import check_exiftool, set_to_zero
from image_roll.render.engine import Engine, find_engine
from image_roll.render.errors import (
    FileNotRenderedError,
    NoRoomError,
    RenderError,
    Why,
    why_the_disk,
)
from image_roll.render.recipe import RECIPE, Recipe

#: The cache area of the renders. The number goes up when their files are named or laid out
#: another way. A changed recipe does not need it: the recipe is in each file's name.
AREA = "renders-v1"
#: Where in the area the renders of files outside the pipeline are. No roll has this name:
#: a roll's starts with its date.
OUTSIDE = "outside"
#: Where the renders for the finished photos of closed rolls are, each until its photo is made.
FINISHED = "finished"
#: Where the renders of the kept photos that nobody opened are, each until its reduced picture is
#: made. Only the queue's command writes here, so what it removes is never a person's.
AHEAD = "ahead"

#: What must be free for a render: the TIFF of a 170-megapixel photo.
ROOM_FOR_A_RENDER = 1024**3
#: What must stay free where the RAW is copied: the catalogue may be on that disk.
ROOM_BESIDE_THE_COPY = 1024**3

#: The stages of a file whose shot was not kept. It is on its way out and gets no render.
_NOT_KEPT = frozenset({Stage.REJECTED, Stage.SET_ASIDE, Stage.DELETED})
#: The name of a work folder, one per file, and the only thing the scratch clean-up removes.
_WORK_PREFIX = "render-"
_WORK_FOLDER = re.compile(r"render-[a-z0-9_]{8}")
_CHUNK = 1024 * 1024
_NAMES_SHOWN = 5


@dataclass(frozen=True, slots=True)
class Rendered:
    """A file that has a render, made by this run or by an earlier one."""

    name: str
    path: Path
    #: How long it took, or ``None`` when an earlier run made it.
    seconds: float | None


@dataclass(frozen=True, slots=True)
class NotRendered:
    """A file that got no render, and why."""

    name: str
    reason: str
    why: Why = Why.UNKNOWN


type FileResult = Rendered | NotRendered


@dataclass(frozen=True, slots=True)
class RenderSummary:
    """What one run did."""

    folder: Path
    files: tuple[FileResult, ...] = ()
    #: RAW files left out because their shot was not kept.
    not_kept: int = 0

    @property
    def made(self) -> int:
        return sum(isinstance(each, Rendered) and each.seconds is not None for each in self.files)

    @property
    def reused(self) -> int:
        return sum(isinstance(each, Rendered) and each.seconds is None for each in self.files)

    @property
    def failed(self) -> tuple[NotRendered, ...]:
        return tuple(each for each in self.files if isinstance(each, NotRendered))


@dataclass(frozen=True, slots=True)
class _Item:
    """One RAW file to render."""

    name: str
    sha256: str
    #: Where the original is now. Raises :class:`FileNotRenderedError` when it has gone.
    find: Callable[[], Path]


@dataclass(slots=True)
class _Work:
    """What a run renders with, and what it has done so far."""

    settings: Settings
    engine: Engine
    recipe: Recipe
    cache_folder: str
    lock: int
    report: Progress
    on_file: Callable[[FileResult], None]
    results: list[FileResult] = field(default_factory=list)

    def add(self, result: FileResult) -> None:
        self.results.append(result)
        self.on_file(result)


def render_file(
    settings: Settings, cache_folder: str, sha256: str, recipe: Recipe = RECIPE
) -> Path:
    """Where the render of the original with this checksum is, or will be.

    ``cache_folder`` is the roll's name, :data:`OUTSIDE`, :data:`FINISHED` or
    :data:`AHEAD`.
    """
    return cache_file(settings, AREA, cache_folder, sha256, f"{recipe.identity}.tif")


def render_roll(
    settings: Settings,
    catalogue: Catalogue,
    roll_name: str,
    names: Sequence[str] = (),
    *,
    recipe: Recipe = RECIPE,
    progress: Progress | None = None,
    on_file: Callable[[FileResult], None] = lambda result: None,
) -> RenderSummary:
    """Render every RAW file of a roll, or those of the shots and files ``names`` names.

    A name is a shot's key, a file's path in the roll, or either one's last part, with or
    without the extension. A file whose shot was not kept gets no render. ``on_file`` hears
    of each file as soon as it is done. A file that fails is in the summary and the run goes
    on. Raises :class:`RenderError` for what stops the run, and
    :class:`~image_roll.heavy_work.BusyError` while an analysis or another render runs.
    """

    def items(work: _Work) -> tuple[list[_Item], int]:
        roll = catalogue.get_roll(roll_name)
        raws = [
            record
            for record in catalogue.list_files(roll_id=roll.id)
            if record.kind is FileKind.RAW
        ]
        if names:
            keys = {shot.id: shot.key for shot in catalogue.list_shots(roll.id)}
            raws = _picked(
                raws,
                names,
                lambda record: _names_of(str(record.rel_path)) | _names_of(keys[record.shot_id]),
                f"roll {roll.name}",
            )
        kept = [record for record in raws if record.stage not in _NOT_KEPT]
        if names and len(kept) < len(raws):
            lost = [str(record.rel_path) for record in raws if record.stage in _NOT_KEPT]
            raise RenderError(
                f"Couldn't render {_some(lost)} of roll {roll.name}: the shot was not kept, so "
                "its files are deleted soon or gone. Nothing was rendered.",
                hint="Leave it out. A file rescued to another folder is rendered with --from.",
            )
        return [
            _Item(
                str(record.rel_path),
                record.sha256,
                lambda record=record: _find(settings, catalogue, roll.name, record),  # type: ignore[misc]
            )
            for record in kept
        ], len(raws) - len(kept)

    return _render(settings, roll_name, items, recipe, progress, on_file)


def render_one(
    settings: Settings,
    catalogue: Catalogue,
    roll_name: str,
    record: FileRecord,
    *,
    turn: int,
    recipe: Recipe = RECIPE,
    progress: Progress | None = None,
    cache_folder: str | None = None,
) -> Path:
    """The render of one RAW file of a roll, made unless it is there. For the app's queue.

    It goes into the roll's folder of the cache, or into ``cache_folder``.

    ``turn`` is the lock of the caller, which holds the turn for heavy work. What the ``tick`` of
    ``progress`` raises ends darktable and comes out here, with nothing left. A render that is
    there needs no darktable. Raises :class:`FileNotRenderedError` when this file gives no
    render, and :class:`RenderError` for what would stop any other too.
    """
    item = _Item(
        str(record.rel_path),
        record.sha256,
        lambda: _find(settings, catalogue, roll_name, record),
    )
    return _render_alone(settings, cache_folder or roll_name, item, recipe, turn, progress)


def finished_render(settings: Settings, roll_name: str, sha256: str) -> Path | None:
    """The render that is in the roll's folder of the cache, when there is one."""
    path = render_file(settings, roll_name, sha256)
    return path if _is_finished(path) else None


def render_archived(
    settings: Settings, original: Path, sha256: str, *, turn: int, recipe: Recipe = RECIPE
) -> Path:
    """The render of a RAW file in the library, as :func:`render_one` makes it. The caller
    removes it: no clean-up empties the cache's folder :data:`FINISHED`."""

    def find() -> Path:
        if not original.is_file():
            raise FileNotRenderedError(f"there is no file at {original}", why=Why.DISK)
        return original

    return _render_alone(settings, FINISHED, _Item(original.name, sha256, find), recipe, turn)


def _render_alone(
    settings: Settings,
    cache_folder: str,
    item: _Item,
    recipe: Recipe,
    turn: int,
    progress: Progress | None = None,
) -> Path:
    finished = render_file(settings, cache_folder, item.sha256, recipe)
    if _is_finished(finished):
        return finished
    summary = _render(
        settings,
        cache_folder,
        lambda work: ([item], 0),
        recipe,
        progress,
        lambda result: None,
        turn,
    )
    for failed in summary.failed:
        raise FileNotRenderedError(failed.reason, why=failed.why)
    return finished


def render_folder(
    settings: Settings,
    folder: Path,
    names: Sequence[str] = (),
    *,
    recipe: Recipe = RECIPE,
    progress: Progress | None = None,
    on_file: Callable[[FileResult], None] = lambda result: None,
    turn: int | None = None,
) -> RenderSummary:
    """Render the RAW files directly in a folder outside the pipeline, or those named.

    The folder is only read. The renders go into the cache's folder :data:`OUTSIDE`, which no
    clean-up empties. ``turn`` is the lock of a caller that holds the turn for heavy work
    already (:func:`~image_roll.heavy_work.render_turn`). Otherwise as :func:`render_roll`.
    """
    folder = folder.expanduser().absolute()

    def items(work: _Work) -> tuple[list[_Item], int]:
        if is_within(folder, settings.render_scratch):
            raise RenderError(
                f"Couldn't render {folder}: it is in the work folder of the render stage, "
                f"{settings.render_scratch}, where nothing is safe to keep. Nothing was rendered.",
                hint="Move the photos to another folder first.",
            )
        for inside in (settings.inbox, settings.rejected):
            if is_within(folder, inside):
                raise RenderError(
                    f"Couldn't render {folder}: it is in {inside}, where the files belong to a "
                    "roll. Nothing was rendered.",
                    hint="Name the roll instead: image-roll render <roll>",
                )
        try:
            raws = sorted(
                path
                for path in folder.iterdir()
                # macOS writes a "._" file beside each file on some disks. It is no photo.
                if not path.name.startswith(".")
                and classify(path)[0] is FileKind.RAW
                and path.is_file()
            )
        except OSError as error:
            raise RenderError(
                f"Couldn't render the files in {folder}: {error.strerror or error}.",
                hint="Give the full path of a folder this user can read.",
            ) from error
        if names:
            raws = _picked(raws, names, lambda path: _names_of(path.name), str(folder))
        found: list[_Item] = []
        for path in raws:
            try:
                sha256 = _copied(path, None, work.report.tick)
            except OSError as error:
                work.add(NotRendered(path.name, _unread(error), why_the_disk(error)))
                continue
            found.append(_Item(path.name, sha256, lambda path=path: path))  # type: ignore[misc]
        return found, 0

    return _render(settings, OUTSIDE, items, recipe, progress, on_file, turn)


# --- the run -------------------------------------------------------------------------------


def _render(
    settings: Settings,
    cache_folder: str,
    items: Callable[[_Work], tuple[list[_Item], int]],
    recipe: Recipe,
    progress: Progress | None,
    on_file: Callable[[FileResult], None],
    turn: int | None = None,
) -> RenderSummary:
    report = Progress() if progress is None else progress
    report.start(Phase.RENDERING)
    try:
        mine = render_turn(settings, alive=report.tick)
        with mine if turn is None else contextlib.nullcontext(turn) as lock:
            engine = find_engine(settings)
            if recipe.zeroed_tags:
                check_exiftool(settings.exiftool)
            if not settings.previews.is_dir():
                # Made here, it could end up under a mount that is down.
                raise RenderError(
                    f"Couldn't render: the cache folder {settings.previews} is missing. Nothing "
                    "was rendered.",
                    hint="Check that the photos dataset is mounted. If the dataset is new, run "
                    "`image-roll init` once.",
                    why=Why.DISK,
                )
            work = _Work(settings, engine, recipe, cache_folder, lock, report, on_file)
            found, not_kept = items(work)
            _render_all(work, found)
    except BaseException as error:
        report.fail(error)
        raise
    summary = RenderSummary(
        settings.previews / AREA / cache_folder, tuple(work.results), not_kept=not_kept
    )
    report.finish(files=summary.made + summary.reused)
    return summary


def _render_all(work: _Work, items: Sequence[_Item]) -> None:
    waiting: list[_Item] = []
    for item in items:
        if not _reused(work, item):
            waiting.append(item)
    if not waiting:
        return
    work.report.phase(Phase.RENDERING, files_total=len(waiting))
    with _scratch(work.settings):
        for item in waiting:
            # Two files with the same bytes share one render.
            if not _reused(work, item):
                began = perf_counter()
                try:
                    path = _render_one(work, item)
                except FileNotRenderedError as error:
                    work.add(NotRendered(item.name, error.message, error.why))
                else:
                    work.add(Rendered(item.name, path, perf_counter() - began))
            work.report.advance(files=1)


def _reused(work: _Work, item: _Item) -> bool:
    """Whether the file has its render already. One that is cut short does not count."""
    path = render_file(work.settings, work.cache_folder, item.sha256, work.recipe)
    if not _is_finished(path):
        return False
    work.add(Rendered(item.name, path, None))
    return True


def _is_finished(path: Path) -> bool:
    return path.is_file() and header_fault(path) is None


def _render_one(work: _Work, item: _Item) -> Path:
    """Render one file and give the render its name, once it has been read back."""
    path = render_file(work.settings, work.cache_folder, item.sha256, work.recipe)
    #: Named for the checksum too, so the cache's clean-up finds one a killed run left.
    unfinished = path.with_name(f".{path.stem}.part{path.suffix}")
    scratch = work.settings.render_scratch
    folder: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # darktable would write beside a file that is there, under another name.
        unfinished.unlink(missing_ok=True)
        original = item.find()
        _check_room(work, original, path.parent, scratch)
        folder = Path(tempfile.mkdtemp(prefix=_WORK_PREFIX, dir=scratch))
        copy = folder / f"photo{original.suffix}"
        if _copied(original, copy, work.report.tick) != item.sha256:
            raise FileNotRenderedError(
                "its content is no longer what its checksum says. The original at "
                f"{original} was not touched",
                why=Why.CHANGED,
            )
        if work.recipe.zeroed_tags:
            _set_to_zero(work, copy, original)
        engine_folder = folder / "darktable"
        engine_folder.mkdir()
        work.engine.develop(
            copy,
            work.recipe,
            unfinished,
            engine_folder,
            alive=work.report.tick,
            keep_open=(work.lock,),
        )
        fault = tiff_fault(unfinished, expected_pixels=raw_pixels(copy))
        if fault is not None:
            raise FileNotRenderedError(
                f"darktable wrote a file that is no good: {fault}", why=Why.NO_PICTURE
            )
        _flush(unfinished)
        unfinished.replace(path)
        _flush(path.parent)
        try:
            item.find()
        except FileNotRenderedError:
            # The roll was closed or retired meanwhile, and its cache cleaned up.
            path.unlink(missing_ok=True)
            raise
    except OSError as error:
        raise FileNotRenderedError(_unread(error), why=why_the_disk(error)) from error
    finally:
        with contextlib.suppress(OSError):
            unfinished.unlink(missing_ok=True)
        if folder is not None:
            shutil.rmtree(folder, ignore_errors=True)
    return path


def _set_to_zero(work: _Work, copy: Path, original: Path) -> None:
    try:
        set_to_zero(work.settings.exiftool, copy, work.recipe.zeroed_tags, keep_open=(work.lock,))
    except FileNotRenderedError as error:
        raise FileNotRenderedError(
            f"{error.message}. The original at {original} was not touched", why=error.why
        ) from error


def _find(settings: Settings, catalogue: Catalogue, roll_name: str, record: FileRecord) -> Path:
    """Where a roll's file is now. The row is read again: the close and the sweep move files."""
    try:
        record = catalogue.get_file(record.id)
    except UnknownFileError as error:
        raise FileNotRenderedError("its roll has left the catalogue meanwhile") from error
    if record.stage in _NOT_KEPT:
        raise FileNotRenderedError("its shot was not kept")
    path = locate_original(settings, roll_name, record).path
    if path is None:
        raise FileNotRenderedError("the original is not where the catalogue says", why=Why.DISK)
    return path


# --- files ---------------------------------------------------------------------------------


def _copied(source: Path, target: Path | None, alive: Callable[[], None]) -> str:
    """The SHA-256 of a file's bytes, which are written to ``target`` on the way."""
    digest = hashlib.sha256()
    with source.open("rb") as reader, contextlib.ExitStack() as held:
        writer = None if target is None else held.enter_context(target.open("xb"))
        while chunk := reader.read(_CHUNK):
            digest.update(chunk)
            if writer is not None:
                writer.write(chunk)
            alive()
    return digest.hexdigest()


@contextlib.contextmanager
def _scratch(settings: Settings) -> Iterator[None]:
    """The scratch folder, without what a killed run left in it. One run uses it at a time."""
    path = settings.render_scratch
    try:
        path.mkdir(exist_ok=True)
        if path.is_symlink():
            raise NotADirectoryError(errno.ENOTDIR, "it is a link")
        for entry in list(path.iterdir()):
            # Nothing else is removed: whoever put it there may have no other copy.
            if _WORK_FOLDER.fullmatch(entry.name) and entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)  # Removes a link inside, never what it points at.
    except OSError as error:
        raise RenderError(
            f"Couldn't render: the work folder {path} could not be made or emptied "
            f"({error.strerror or error}).",
            hint=f"Check that this user can write to {path.parent}.",
            why=why_the_disk(error),
        ) from error
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            path.rmdir()  # Only when it is empty.


def is_within(folder: Path, root: Path) -> bool:
    """Whether ``folder`` is ``root`` or inside it, by any link or other name it has."""
    folder, root = folder.resolve(), root.resolve()
    if folder.is_relative_to(root):
        return True
    for each in (folder, *folder.parents):
        # The same folder under another name: other case, or mounted twice.
        with contextlib.suppress(OSError):
            if each.samefile(root):
                return True
    return False


def _check_room(work: _Work, original: Path, cache: Path, scratch: Path) -> None:
    # exiftool writes a second copy beside the first before it puts it in its place.
    copies = 2 if work.recipe.zeroed_tags else 1
    for folder, needed in (
        (cache, ROOM_FOR_A_RENDER),
        (scratch, ROOM_BESIDE_THE_COPY + copies * original.stat().st_size),
    ):
        free = shutil.disk_usage(folder).free
        if free < needed:
            done = sum(isinstance(each, Rendered) for each in work.results)
            raise NoRoomError(
                f"Couldn't render the next file: the disk of {folder} has {_megabytes(free)} "
                f"free, and a render needs {_megabytes(needed)}. {done} of this run's files "
                "have their render, and those stay.",
                hint="Free some room, then run the same command again: it goes on where it "
                f"stopped. Everything in {work.settings.previews / AREA} can be deleted: a "
                "render can be made again.",
            )


def _flush(path: Path) -> None:
    """Put a file, or the names in a folder, on the disk."""
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


# --- names and words -----------------------------------------------------------------------


def _names_of(path: str) -> set[str]:
    """What a person may call a file: its path or its last part, whole or without extension."""
    last = path.rpartition("/")[2]
    return {path, last, path.rpartition(".")[0] or path, last.rpartition(".")[0] or last}


def _picked[T](
    raws: Sequence[T], names: Sequence[str], names_of: Callable[[T], set[str]], where: str
) -> list[T]:
    """The files the names mean, in their own order. Raises when a name means none."""
    wanted = set(names)
    picked = [(raw, names_of(raw) & wanted) for raw in raws]
    unknown = wanted.difference(*(matched for _, matched in picked))
    if unknown:
        raise RenderError(
            f"Couldn't render {_some(sorted(unknown))}: {where} has no RAW file of that name. "
            "Nothing was rendered.",
            hint="Use the name of the file or of its shot, as the review app shows it.",
        )
    return [raw for raw, matched in picked if matched]


def _some(names: Sequence[str]) -> str:
    more = len(names) - _NAMES_SHOWN
    return ", ".join(names[:_NAMES_SHOWN]) + (f" and {more} more" if more > 0 else "")


def _megabytes(count: int) -> str:
    return f"{count / 1_000_000:,.0f} MB"


def _unread(error: OSError) -> str:
    where = f" ({error.filename})" if error.filename else ""
    return f"{error.strerror or type(error).__name__}{where}"
