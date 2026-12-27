"""Turn a card or folder into a roll.

``ingest`` walks a source folder, sets aside files the catalogue already holds
or has already kept or rejected,
copies the rest into a work folder of its own under ``00_inbox/.incoming/``,
verifies every copy, reads metadata, groups the files into shots, writes the
roll to the catalogue, and only then renames the folder into ``00_inbox/`` and
makes it read-only.

A new file is read once, by its copy. Only a file whose path and size match a
catalogued file is read before the copy, so a card inserted again is read once
and nothing is written (ADR-0015).

Two rules shape every step (README, "Rules for every agent"):

* **Originals are sacred.** The source is opened for reading and nothing else.
* **No silent loss.** Every file on the source is copied and catalogued, or is
  already catalogued with its copy on the dataset, or was rejected on purpose
  and set aside, or is named in the result with the reason it stayed behind.

``docs/ingest.md`` describes the steps, the crash points and what a rerun does.
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import tempfile
import unicodedata
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextlib import suppress
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum
from pathlib import Path, PurePosixPath

from image_roll.catalogue.formats import classify
from image_roll.catalogue.metadata import ExiftoolReader, MetadataReader
from image_roll.catalogue.models import (
    CLOSABLE_ROLL_STATES,
    REJECT_RETENTION,
    FileFate,
    FileKind,
    FileMetadata,
    RetiredFile,
    Roll,
    RollState,
    ScannedFile,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.shots import group_into_shots, place_of, sidecar_place
from image_roll.catalogue.store import Catalogue, CataloguedCopy, DuplicateRollError
from image_roll.config import ENV_CATALOGUE_DB, Settings
from image_roll.ingest.copy import (
    UNFINISHED_SUFFIX,
    Copied,
    Unverified,
    finish_copy,
    hash_file,
    is_unfinished,
    source_read_error,
    start_copy,
)
from image_roll.ingest.errors import (
    DestinationError,
    DestinationFullError,
    IngestError,
    InterruptedRollError,
    MissingCopyError,
    SourceError,
    SourceNameError,
)
from image_roll.progress.record import Phase
from image_roll.progress.writer import Progress

#: Who the event log names for everything ingest writes.
ACTOR = "ingest"
#: The event logged for each file that was skipped because its content is already known.
DUPLICATE_SKIPPED = "duplicate_skipped"
#: The source part of a roll name when no file names the device that made it.
UNKNOWN_SOURCE = "unknown"
#: Every run's own work folder under ``.incoming`` starts with this.
WORK_PREFIX = "ingest-"
#: The longest source part of a roll name.
MAX_SOURCE_LENGTH = 40
#: How often a run looks for a free roll name before it gives up.
NAME_ATTEMPTS = 50
FILE_MODE = 0o444
FOLDER_MODE = 0o555
#: How many files' metadata one exiftool call reads, so progress moves while it reads.
METADATA_BATCH = 100
#: Seconds between the signs of life a run gives while it waits for a copy to be read back.
READ_BACK_TICK = 1.0

#: The stages of a file that was rejected on purpose and has left its roll's folder. Its
#: content is known and nothing on the dataset has to prove it.
_DISCARDED_STAGES = frozenset({Stage.SET_ASIDE, Stage.DELETED})
#: The fates of a retired roll's file that make its content known. A file with any other
#: fate is treated as not known and is imported: importing a file twice loses nothing, and
#: skipping one whose roll was backed out before approval would. A release that adds a fate
#: (the plan's ``removed``) needs no change here to stay safe.
_KNOWN_FATES = frozenset({FileFate.ARCHIVED, FileFate.DELETED})

#: Operating-system housekeeping, left out of every roll. Matched on the whole name,
#: in any letter case, for files and folders alike. Everything else is ingested.
HOUSEKEEPING_NAMES: frozenset[str] = frozenset(
    name.casefold()
    for name in (
        # macOS
        ".DS_Store",
        ".metadata_never_index",
        ".Trashes",
        ".Spotlight-V100",
        ".fseventsd",
        ".TemporaryItems",
        ".DocumentRevisions-V100",
        # Windows
        "Thumbs.db",
        "ehthumbs.db",
        "desktop.ini",
        "System Volume Information",
        "$RECYCLE.BIN",
    )
)
#: The trash folder Linux desktops keep on removable media, one per user id.
_LINUX_TRASH = re.compile(r"\.trash-\d+")
#: AppleDouble files, which macOS writes beside every file on a card: ``._NAME``.
_APPLEDOUBLE_PREFIX = "._"
#: The folder every camera writes its pictures to (DCF). Matched in any letter case.
DCIM_FOLDER = "dcim"

_SOURCE_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
_SOURCE_CHARACTERS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789-")

_NAME_REASON = (
    "its name is not valid UTF-8 text, so the catalogue cannot record it. Rename it or copy "
    "it by hand."
)
_LINK_REASON = "a symbolic link. Ingest copies regular files only."
_SPECIAL_REASON = "a special file (a pipe, socket or device). Ingest copies regular files only."
_UNFINISHED_REASON = (
    f"an unfinished copy that an interrupted ingest left (its name ends in {UNFINISHED_SUFFIX}). "
    "It is not a whole file, so it is never ingested."
)


class Repair(StrEnum):
    """What a run did for a roll that an earlier run left unfinished."""

    MOVED = "moved"
    MADE_READ_ONLY = "made_read_only"


class Known(StrEnum):
    """Why the catalogue counts a source file's content as known. The event's ``reason``."""

    #: In a live roll whose copy is on the dataset, not yet archived.
    CATALOGUED = "already_catalogued"
    #: Kept: archived, in a live roll or a retired one, with its copy on the dataset.
    KEPT = "already_kept"
    #: Rejected on purpose: set aside or deleted, in a live roll or a retired one.
    REJECTED = "already_rejected"


@dataclass(frozen=True, slots=True)
class Duplicate:
    """A source file that was skipped because its content is already known."""

    rel_path: PurePosixPath
    sha256: str
    #: The earlier file on the same source with the same content. ``None`` when the
    #: content was already in the catalogue.
    same_as: PurePosixPath | None = None
    #: What the catalogue says became of the content. ``None`` when ``same_as`` is set.
    known: Known | None = None


@dataclass(frozen=True, slots=True)
class NotCopied:
    """An entry on the source that ingest does not copy, and why."""

    rel_path: PurePosixPath
    reason: str


@dataclass(frozen=True, slots=True)
class FinishedRoll:
    """A roll an earlier run left unfinished and this run completed."""

    name: str
    path: Path
    repair: Repair
    shots: int
    videos: int


@dataclass(frozen=True, slots=True)
class Leftover:
    """A folder under ``.incoming`` that belongs to no catalogued roll and was kept."""

    path: Path
    reason: str
    advice: str


@dataclass(frozen=True, slots=True)
class IngestResult:
    """What one run did. The command prints it. Other callers read it."""

    source: Path
    #: Regular files found on the source, housekeeping left aside.
    files_found: int
    #: The new roll. ``None`` when nothing on the source was new.
    roll: Roll | None = None
    #: The new roll's folder in the inbox.
    roll_path: Path | None = None
    files_copied: int = 0
    bytes_copied: int = 0
    shots_by_shape: Mapping[ShotShape, int] = field(default_factory=dict)
    duplicates: tuple[Duplicate, ...] = ()
    #: Housekeeping entries left out. A folder counts once.
    housekeeping: tuple[PurePosixPath, ...] = ()
    #: Top-level entries left out because the source has a ``DCIM`` folder. A folder counts once.
    outside_dcim: tuple[PurePosixPath, ...] = ()
    not_copied: tuple[NotCopied, ...] = ()
    finished: tuple[FinishedRoll, ...] = ()
    leftovers_removed: tuple[Path, ...] = ()
    leftovers_kept: tuple[Leftover, ...] = ()
    #: Catalogued rolls whose folder is on the dataset in neither place.
    rolls_missing: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    @property
    def already_kept(self) -> int:
        """How many source files were skipped because the catalogue has kept them."""
        return sum(duplicate.known is Known.KEPT for duplicate in self.duplicates)

    @property
    def already_rejected(self) -> int:
        """How many source files were skipped because they were rejected and set aside."""
        return sum(duplicate.known is Known.REJECTED for duplicate in self.duplicates)

    @property
    def shots(self) -> int:
        """How many shots the new roll has."""
        return sum(self.shots_by_shape.values())

    @property
    def videos(self) -> int:
        """How many of the new roll's shots are videos."""
        return self.shots_by_shape.get(ShotShape.VIDEO, 0)


def ingest(
    source: Path,
    settings: Settings,
    *,
    source_name: str | None = None,
    reader: MetadataReader | None = None,
    today: date | None = None,
    progress: Progress | None = None,
) -> IngestResult:
    """Ingest the folder ``source`` into a new roll and say what happened.

    ``source_name`` replaces the device name in the roll's name. ``reader``
    reads the copies' metadata and defaults to exiftool. ``today`` dates a roll
    whose files carry no capture time and defaults to the current date.
    ``progress`` is told each phase and each file and chunk done, and how the
    run ended (``docs/ingest.md`` §9). Left out, nothing is reported. A
    progress write that fails is one warning in the result.

    Nothing under ``source`` is written, renamed, deleted or given another mode.
    Raises an :class:`~image_roll.errors.ImageRollError` when the run cannot
    finish. A run that stops before the catalogue write leaves no new roll in
    the catalogue. A run that stops after it leaves a catalogued roll whose
    files are complete on the dataset, and the next run finishes the steps that
    were left (``docs/ingest.md`` §6). A roll that cannot be made read-only is
    a warning in the result and never an error.
    """
    report = Progress() if progress is None else progress
    report.start(Phase.SCANNING)
    try:
        result = _ingest(source, settings, source_name, reader, today, report)
    except BaseException as error:
        report.fail(error)
        raise
    report.finish(files=result.files_copied, nbytes=result.bytes_copied)
    if report.warning is not None:
        result = replace(result, warnings=(*result.warnings, report.warning))
    return result


def _ingest(
    source: Path,
    settings: Settings,
    source_name: str | None,
    reader: MetadataReader | None,
    today: date | None,
    report: Progress,
) -> IngestResult:
    label = _checked_source_name(source_name)
    _check_source(source, settings)
    _check_dataset(settings)
    metadata_reader = _default_reader(settings) if reader is None else reader

    roll: Roll | None = None
    roll_path: Path | None = None
    shapes: Counter[ShotShape] = Counter()
    with Catalogue.open(settings.catalogue_db) as catalogue:
        finished, warnings, missing = _finish_interrupted(settings, catalogue)
        found = _scan(source)
        sizes = _sizes(source, found.files)
        recorded = catalogue.recorded_sizes(found.files)
        candidates = [
            rel_path for rel_path in found.files if sizes[rel_path] in recorded.get(rel_path, ())
        ]
        others = sorted(set(found.files) - set(candidates))
        checked: list[_SourceFile] = []
        if candidates:
            report.phase(
                Phase.CHECKING,
                files_total=len(candidates),
                bytes_total=_bytes(sizes, candidates),
                # Every file the catalogue does not know is still to copy.
                later_files=len(others),
                later_bytes=_bytes(sizes, others),
            )
            checked = _hash_source(source, candidates, report)
        new_by_check, duplicates = _split_duplicates(
            source,
            checked,
            settings,
            catalogue,
            presumed_new=[path for path in others if classify(path)[0] is not FileKind.SIDECAR],
        )
        expected = {file.rel_path: file.sha256 for file in new_by_check}
        to_copy = sorted([*others, *expected])
        work: Path | None = None
        fresh: list[_SourceFile] = []
        if to_copy:
            work, fresh, duplicates = _copy_new(
                source, settings, catalogue, to_copy, checked, expected, sizes, report
            )
        if work is not None:
            report.phase(Phase.READING_METADATA, files_total=len(fresh))
            scanned = _scanned_files(work, fresh, metadata_reader, report)
            shots = group_into_shots(scanned)
            report.phase(Phase.SAVING)
            _check_copies(work, fresh)
            roll, pending = _catalogue_roll(
                settings,
                catalogue,
                work,
                shots,
                day=_roll_date(scanned, today),
                source=label or _commonest_model(scanned),
            )
            report.name_roll(roll.name)
            roll_path = settings.inbox / roll.name
            _move_into_inbox(pending, roll_path)
            if not make_read_only(roll_path):
                warnings.append(_still_writable(roll.name, roll_path))
            shapes.update(shot.shape for shot in shots)
        else:
            report.phase(Phase.SAVING)
        _log_duplicates(catalogue, duplicates, source, roll)
        removed, kept = _sweep_leftovers(settings, catalogue, source, report)

    return IngestResult(
        source=source,
        files_found=len(found.files),
        roll=roll,
        roll_path=roll_path,
        files_copied=len(fresh),
        bytes_copied=sum(file.size for file in fresh),
        shots_by_shape={shape: shapes[shape] for shape in ShotShape if shapes[shape]},
        duplicates=tuple(duplicates),
        housekeeping=tuple(found.housekeeping),
        outside_dcim=tuple(found.outside_dcim),
        not_copied=tuple(found.not_copied),
        finished=tuple(finished),
        leftovers_removed=tuple(removed),
        leftovers_kept=tuple(kept),
        rolls_missing=tuple(missing),
        warnings=tuple(warnings),
    )


def is_housekeeping(name: str, *, is_file: bool) -> bool:
    """Whether a file or folder name is operating-system housekeeping.

    The list is short on purpose. A file that is not on it is ingested, whatever
    its type.
    """
    folded = name.casefold()
    if folded in HOUSEKEEPING_NAMES or _LINUX_TRASH.fullmatch(folded):
        return True
    return is_file and name.startswith(_APPLEDOUBLE_PREFIX) and len(name) > len(_APPLEDOUBLE_PREFIX)


def source_slug(model: str | None) -> str:
    """A device model as the source part of a roll name.

    Lower-case, accents dropped, every run of other characters turned into one
    hyphen. No list of devices is involved: whatever the files say is slugged.
    """
    text = unicodedata.normalize("NFKD", model or "").encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:MAX_SOURCE_LENGTH].strip("-") or UNKNOWN_SOURCE


def format_size(count: int) -> str:
    """A byte count for a person: ``812 bytes``, ``81.3 kB``, ``1.2 GB``."""
    if count < 1000:
        return f"{count} bytes"
    value = float(count)
    for unit in ("kB", "MB", "GB"):
        value /= 1000
        if value < 1000:
            return f"{value:.1f} {unit}"
    return f"{value / 1000:.1f} TB"


# --- checks before anything is read --------------------------------------------------------


def _checked_source_name(name: str | None) -> str | None:
    if name is None or (len(name) <= MAX_SOURCE_LENGTH and _SOURCE_NAME.fullmatch(name)):
        return name
    refused = sorted(set(name) - _SOURCE_CHARACTERS)
    if not name:
        why = "it is empty"
    elif len(name) > MAX_SOURCE_LENGTH:
        why = f"it is {len(name)} characters long and the limit is {MAX_SOURCE_LENGTH}"
    elif refused:
        why = "a roll name cannot carry " + ", ".join(repr(character) for character in refused)
    else:
        why = "it starts with a hyphen"
    raise SourceNameError(
        f"Couldn't use the source name {name!r}: it becomes part of the roll's folder name, "
        f"and {why}.",
        hint="Use lower-case letters, digits and hyphens, starting with a letter or a digit, "
        f"{MAX_SOURCE_LENGTH} characters at most. For example: --source holiday-trip",
    )


def _check_source(source: Path, settings: Settings) -> None:
    if not source.exists():
        raise SourceError(
            f"Couldn't ingest {source}: no such folder.",
            hint="Check that the card is inserted and mounted, or correct the path, then run "
            "the ingest again.",
        )
    if not source.is_dir():
        raise SourceError(
            f"Couldn't ingest {source}: it is not a folder.",
            hint="Give the folder that holds the files, for example the card's mount point.",
        )
    try:
        with os.scandir(source):
            pass
    except OSError as error:
        raise SourceError(
            f"Couldn't ingest {source}: it cannot be read ({error.strerror or error}).",
            hint="Check that this user may read the folder, then run the ingest again.",
        ) from error
    if settings.photos_root.resolve().is_relative_to(source.resolve()):
        raise SourceError(
            f"Couldn't ingest {source}: the photos dataset at {settings.photos_root} is "
            "inside it, so the ingest would copy the dataset into itself.",
            hint="Give the card or the folder that holds the new files. A folder above the "
            "dataset cannot be a source.",
        )


def _check_dataset(settings: Settings) -> None:
    """Refuse to run against a dataset that is not there.

    Creating the folders here would be wrong: when the dataset is a mount that
    is down, the photos would land on the disk underneath it.
    """
    if not settings.incoming.is_dir():
        raise DestinationError(
            f"Couldn't ingest into the dataset at {settings.photos_root}: its work folder "
            f"{settings.incoming} does not exist.",
            hint="Check that the dataset is mounted. If the dataset is new, run "
            "`image-roll init` once.",
        )
    if not settings.catalogue_db.is_file():
        raise DestinationError(
            f"Couldn't ingest into the dataset at {settings.photos_root}: there is no "
            f"catalogue at {settings.catalogue_db}.",
            hint=f"Check that the dataset is mounted and that {ENV_CATALOGUE_DB}, when set, "
            "names the right file. If the dataset is new, run `image-roll init` once.",
        )


def _default_reader(settings: Settings) -> MetadataReader:
    """The exiftool reader, checked now so a missing exiftool stops the run before the copy."""
    reader = ExiftoolReader(settings.exiftool)
    reader.version()
    return reader


# --- finishing what an earlier run left ----------------------------------------------------


def _finish_interrupted(
    settings: Settings, catalogue: Catalogue
) -> tuple[list[FinishedRoll], list[str], list[str]]:
    """Complete rolls that are in the catalogue and did not reach their final state on disk.

    Returns the rolls finished, the warnings, and the names of the rolls whose
    folder is on the dataset in neither place. Such a roll does not stop the
    run: a card that shares no file with it is safe to ingest, and a card that
    does is stopped by ``_split_duplicates``.
    """
    finished: list[FinishedRoll] = []
    warnings: list[str] = []
    missing: list[str] = []
    for roll in reversed(catalogue.list_rolls()):
        pending = settings.incoming / roll.name
        final = settings.inbox / roll.name
        if pending.is_dir():
            # Catalogued, and the run stopped before the rename into the inbox.
            _check_pending(roll, pending, final, catalogue)
            _move_into_inbox(pending, final)
            repair = Repair.MOVED
        elif not final.is_dir():
            if roll.state is RollState.CLOSED:
                # Closed: its kept files are in the library and its rejects set aside.
                continue
            if _close_stopped(settings, catalogue, roll):
                warnings.append(_close_unfinished(roll.name))
                continue
            waiting = still_set_aside(settings, catalogue, roll)
            if waiting is not None:
                warnings.append(_bring_back_unfinished(roll.name, waiting.name))
                continue
            # Catalogued, and its folder is in neither place. Until a roll is closed its
            # files stay in the inbox, so the dataset has lost them.
            missing.append(roll.name)
            warnings.append(_roll_missing(roll.name, final, pending))
            continue
        elif roll.state is RollState.INGESTED and _is_writable(final):
            # In the inbox, and the run stopped before the roll was read-only.
            repair = Repair.MADE_READ_ONLY
        else:
            continue
        if not make_read_only(final):
            warnings.append(_still_writable(roll.name, final))
            if repair is Repair.MADE_READ_ONLY:
                continue
        shapes = Counter(shot.shape for shot in catalogue.list_shots(roll.id))
        finished.append(
            FinishedRoll(
                name=roll.name,
                path=final,
                repair=repair,
                shots=sum(shapes.values()),
                videos=shapes[ShotShape.VIDEO],
            )
        )
    return finished, warnings, missing


def _close_stopped(settings: Settings, catalogue: Catalogue, roll: Roll) -> bool:
    """Whether a roll without an inbox folder is one whose close stopped half way.

    The close removes or renames the folder before it tells the catalogue. Such a
    roll is ready to be closed (its upload is recorded or nothing of it was kept,
    and every file is ``archived`` or ``rejected``), and its rejected files, if it
    has any, are in ``_rejected/<roll>``. Nothing of it is missing.
    """
    if roll.state not in CLOSABLE_ROLL_STATES:
        return False
    stages = {record.stage for record in catalogue.list_files(roll_id=roll.id)}
    if not stages <= {Stage.ARCHIVED, Stage.REJECTED}:
        return False
    return Stage.REJECTED not in stages or (settings.rejected / roll.name).is_dir()


def _close_unfinished(name: str) -> str:
    return (
        f"The close of roll {name} did not finish: its folder has left the inbox and the "
        "catalogue does not record the roll as closed yet. No file is lost. To finish it, "
        f"run: image-roll close {name}"
    )


def still_set_aside(settings: Settings, catalogue: Catalogue, roll: Roll) -> Path | None:
    """The folder under ``_rejected/`` that holds this roll's photos, when its
    ``image-roll bring-back`` stopped half way: it writes the new roll before it moves the
    old one's folder. The folder's name is the old roll's.

    A folder that somebody put at the new roll's place in the inbox changes nothing. Once a
    file of the roll is past ``rejected``, the roll had its folder, and one under the old
    name is something else.
    """
    old = catalogue.brought_back_from(roll.id)
    if old is None or not (settings.rejected / old).is_dir():
        return None
    stages = {record.stage for record in catalogue.list_files(roll_id=roll.id)}
    return settings.rejected / old if stages <= {Stage.INBOX, Stage.REJECTED} else None


def _bring_back_unfinished(name: str, old: str) -> str:
    return (
        f"Roll {name} was being brought back from roll {old} and its folder has not moved to "
        f"the inbox yet. No file is lost. To finish it, run: image-roll bring-back {old}"
    )


def _roll_missing(name: str, final: Path, pending: Path) -> str:
    return (
        f"Roll {name} is in the catalogue and its folder is missing from the dataset: neither "
        f"{final} nor {pending} exists. Until it is back, an ingest stops at any card or "
        f"folder that holds one of its files. Restore {final} from a snapshot or a backup."
    )


def _check_pending(roll: Roll, pending: Path, final: Path, catalogue: Catalogue) -> None:
    """Refuse to move a catalogued roll's folder unless it is exactly what the catalogue lists."""
    if os.path.lexists(final):
        raise InterruptedRollError(
            f"Couldn't finish roll {roll.name}: an earlier run catalogued it and left its files "
            f"in {pending}, and {final} already exists. Nothing was moved.",
            hint=f"No finished ingest of this roll put {final} there. Compare the two folders "
            "by hand, move that one aside, then run the ingest again.",
        )
    expected = {record.rel_path: record.size for record in catalogue.list_files(roll_id=roll.id)}
    wrong = differences(pending, expected)
    if wrong:
        raise InterruptedRollError(
            f"Couldn't finish roll {roll.name}: an earlier run catalogued it and left its files "
            f"in {pending}, and that folder no longer matches the catalogue "
            f"({_some(wrong)}). Nothing was moved.",
            hint="Something changed the folder after the run stopped. Put back what is missing "
            "from the card, or take out what does not belong, then run the ingest again.",
        )


# --- reading the source --------------------------------------------------------------------


@dataclass(slots=True)
class _Found:
    """What a walk of the source found. Paths are relative to the source root."""

    files: list[PurePosixPath] = field(default_factory=list)
    housekeeping: list[PurePosixPath] = field(default_factory=list)
    outside_dcim: list[PurePosixPath] = field(default_factory=list)
    not_copied: list[NotCopied] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _SourceFile:
    rel_path: PurePosixPath
    sha256: str
    size: int


def _has_dcim(root: Path) -> bool:
    """Whether the top of the source holds a ``DCIM`` folder, in any letter case."""
    try:
        with os.scandir(root) as listing:
            return any(_is_dcim(entry) for entry in listing)
    except OSError as error:
        raise source_read_error(root, error) from error


def _is_dcim(entry: os.DirEntry[str]) -> bool:
    return entry.name.casefold() == DCIM_FOLDER and entry.is_dir(follow_symlinks=False)


def _scan(root: Path) -> _Found:
    """Walk the source without following symbolic links and sort every entry into a pile.

    A source with a ``DCIM`` folder at its top is walked through that folder only. The
    other regular files and folders at its top go to ``outside_dcim``.
    """
    found = _Found()
    dcim_only = _has_dcim(root)
    folders = [PurePosixPath()]
    while folders:
        folder = folders.pop()
        try:
            with os.scandir(root / folder) as listing:
                for entry in listing:
                    rel_path = folder / entry.name
                    if not _is_text(entry.name):
                        shown = PurePosixPath(_printable(str(rel_path)))
                        found.not_copied.append(NotCopied(shown, _NAME_REASON))
                    elif entry.is_symlink():
                        found.not_copied.append(NotCopied(rel_path, _LINK_REASON))
                    elif entry.is_dir(follow_symlinks=False):
                        if is_housekeeping(entry.name, is_file=False):
                            found.housekeeping.append(rel_path)
                        elif dcim_only and not folder.parts and not _is_dcim(entry):
                            found.outside_dcim.append(rel_path)
                        else:
                            folders.append(rel_path)
                    elif not entry.is_file(follow_symlinks=False):
                        found.not_copied.append(NotCopied(rel_path, _SPECIAL_REASON))
                    elif is_housekeeping(entry.name, is_file=True):
                        found.housekeeping.append(rel_path)
                    elif dcim_only and not folder.parts:
                        found.outside_dcim.append(rel_path)
                    elif is_unfinished(entry.name):
                        found.not_copied.append(NotCopied(rel_path, _UNFINISHED_REASON))
                    else:
                        found.files.append(rel_path)
        except OSError as error:
            # An unreadable folder may hold photos. Stop, so that it is never skipped.
            raise source_read_error(root / folder, error) from error
    found.files.sort()
    found.housekeeping.sort()
    found.outside_dcim.sort()
    found.not_copied.sort(key=lambda entry: entry.rel_path)
    return found


def _is_text(name: str) -> bool:
    """Whether a name the filesystem gave is text the catalogue can store.

    A name that is not valid UTF-8 arrives with stand-in characters that SQLite
    refuses, and that cannot be printed.
    """
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _printable(text: str) -> str:
    """Text with every stand-in for an undecodable byte written out, for example ``\\udce9``."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


def _sizes(root: Path, rel_paths: Sequence[PurePosixPath]) -> dict[PurePosixPath, int | None]:
    """Each file's size: one ``lstat`` each and no read.

    A file that cannot be looked up gets ``None``, matches no catalogued file and
    counts 0 for progress. Reading it stops the run with the error a person reads.
    """
    sizes: dict[PurePosixPath, int | None] = {}
    for rel_path in rel_paths:
        try:
            sizes[rel_path] = (root / rel_path).lstat().st_size
        except OSError:
            sizes[rel_path] = None
    return sizes


def _bytes(sizes: Mapping[PurePosixPath, int | None], rel_paths: Iterable[PurePosixPath]) -> int:
    return sum(sizes[rel_path] or 0 for rel_path in rel_paths)


def _hash_source(
    root: Path, rel_paths: Sequence[PurePosixPath], report: Progress
) -> list[_SourceFile]:
    hashed: list[_SourceFile] = []
    for rel_path in rel_paths:
        try:
            digest, size = hash_file(root / rel_path, on_chunk=report.advance)
        except OSError as error:
            raise source_read_error(root / rel_path, error) from error
        hashed.append(_SourceFile(rel_path, digest, size))
        report.advance(files=1)
    return hashed


@dataclass(frozen=True, slots=True)
class _Lost:
    """A file the catalogue counts on whose copy is not where the catalogue says."""

    roll: str
    rel_path: PurePosixPath
    #: Where the copy should be.
    place: Path
    #: Whether that place is under ``library/``: the file is a keeper.
    kept: bool
    #: The source file with the same content.
    on_source: PurePosixPath | None = None


def _split_duplicates(
    source: Path,
    hashed: Sequence[_SourceFile],
    settings: Settings,
    catalogue: Catalogue,
    *,
    presumed_new: Iterable[PurePosixPath] = (),
    after_copy: bool = False,
) -> tuple[list[_SourceFile], list[Duplicate]]:
    """The files to ingest, and the ones whose content is already known. Both in path order.

    The catalogue is asked about the live rolls and the retired ones
    (:func:`_verdict`). A file that is catalogued or kept is a duplicate only
    while its copy is on the dataset. Raises :class:`MissingCopyError` when one
    is not: the source may then hold the only copy, and a run that skipped the
    file, or made a roll of the rest, would make the source look safe to wipe. A
    file that was rejected and set aside or deleted is skipped whatever the
    dataset holds: it was discarded on purpose.

    A sidecar is exempt from de-duplication by content, so that two shots with
    byte-identical sidecars each keep their own. It is skipped only when the
    catalogue holds a sidecar with its bytes at its path and no file it could
    belong to is new.

    ``presumed_new`` are files not read yet that count as new for that rule:
    the files the check before the copy passed over (``docs/ingest.md`` §3.3).
    ``after_copy`` says the error is raised after the copy, whose files the run
    removes.
    """
    checksums = [file.sha256 for file in hashed]
    live = catalogue.catalogued_copies(checksums)
    retired = catalogue.retired_copies(checksums)
    first_with: dict[str, PurePosixPath] = {}
    fresh: list[_SourceFile] = []
    duplicates: list[Duplicate] = []
    missing: list[_Lost] = []
    sidecars: list[_SourceFile] = []

    def decide(
        file: _SourceFile, copies: Sequence[CataloguedCopy], gone: Sequence[RetiredFile]
    ) -> bool:
        """Record what the catalogue says about ``file``. False when it is not known."""
        verdict = _verdict(settings, copies, gone)
        if verdict is None:
            return False
        if isinstance(verdict, _Lost):
            missing.append(replace(verdict, on_source=file.rel_path))
        else:
            duplicates.append(Duplicate(file.rel_path, file.sha256, known=verdict))
        return True

    for file in hashed:
        if classify(file.rel_path)[0] is FileKind.SIDECAR:
            sidecars.append(file)
            continue
        known = decide(
            file,
            [copy for copy in live.get(file.sha256, ()) if copy.kind is not FileKind.SIDECAR],
            [copy for copy in retired.get(file.sha256, ()) if copy.kind is not FileKind.SIDECAR],
        )
        if known:
            continue
        if file.sha256 in first_with:
            # ``create_roll`` refuses the same content twice in one roll.
            duplicates.append(Duplicate(file.rel_path, file.sha256, first_with[file.sha256]))
        else:
            first_with[file.sha256] = file.rel_path
            fresh.append(file)
    new_places = {place_of(file.rel_path) for file in fresh}
    new_places.update(place_of(rel_path) for rel_path in presumed_new)
    # Every file on the source but the sidecars, known or new: whose sidecar it is.
    places = new_places | {
        place_of(file.rel_path)
        for file in hashed
        if classify(file.rel_path)[0] is not FileKind.SIDECAR
    }
    for file in sidecars:
        if sidecar_place(file.rel_path, places) in new_places or not decide(
            file,
            [
                copy
                for copy in live.get(file.sha256, ())
                if copy.kind is FileKind.SIDECAR and copy.rel_path == file.rel_path
            ],
            [
                copy
                for copy in retired.get(file.sha256, ())
                if copy.kind is FileKind.SIDECAR and copy.rel_path == file.rel_path
            ],
        ):
            fresh.append(file)
    if missing:
        roll = next((lost.roll for lost in missing if not lost.kept), None)
        waiting = (
            None if roll is None else still_set_aside(settings, catalogue, catalogue.get_roll(roll))
        )
        raise _missing_copies(source, settings, missing, waiting, after_copy=after_copy)
    fresh.sort(key=lambda file: file.rel_path)
    duplicates.sort(key=lambda duplicate: duplicate.rel_path)
    return fresh, duplicates


def _verdict(
    settings: Settings, live: Sequence[CataloguedCopy], retired: Sequence[RetiredFile]
) -> Known | _Lost | None:
    """What the catalogue says about one content: known and why, lost, or not known.

    A live roll's row decides before a retired one. Among several rows (only a
    sidecar's content can be in more than one) a copy that is on the dataset
    counts first, then a copy that is missing, then a rejection.

    The file's stage and fate are read, never a shot's decision. So a file
    promoted with "keep everything" is kept, and a file whose roll was backed out
    before approval is not known.
    """
    if live:
        present = [
            copy
            for copy in live
            if copy.stage not in _DISCARDED_STAGES and _on_dataset(settings, copy)
        ]
        if any(copy.stage is Stage.ARCHIVED for copy in present):
            return Known.KEPT
        if present:
            return Known.CATALOGUED
        for copy in live:
            if copy.stage not in _DISCARDED_STAGES:
                return _lost(settings, copy.roll, copy.rel_path, copy.library_path)
        return Known.REJECTED
    kept = [gone for gone in retired if gone.fate is FileFate.ARCHIVED]
    for gone in kept:
        if gone.library_path is not None and _is_file_of_size(
            settings.library / gone.library_path, gone.size
        ):
            return Known.KEPT
    if kept:
        return _lost(settings, kept[0].roll, kept[0].rel_path, kept[0].library_path)
    if any(gone.fate in _KNOWN_FATES for gone in retired):
        return Known.REJECTED
    return None


def _lost(
    settings: Settings, roll: str, rel_path: PurePosixPath, library_path: PurePosixPath | None
) -> _Lost:
    if library_path is not None:
        return _Lost(roll, rel_path, settings.library / library_path, kept=True)
    return _Lost(roll, rel_path, settings.inbox / roll / rel_path, kept=False)


def _places(settings: Settings, copy: CataloguedCopy) -> list[Path]:
    """Where a catalogued file can be on the dataset, by its stage. The likeliest first.

    A roll's files are under ``00_inbox/<roll>/`` until the roll is closed, and
    under ``.incoming/<roll>/`` while a run is between its catalogue write and
    its rename. The inbox is looked at a second time for a roll that another run
    moved between the first two looks. An ``archived`` file is also under
    ``library/``, and after the close only there. A ``rejected`` file is under
    ``_rejected/<roll>/`` when a close renamed the folder and stopped before the
    catalogue said so, and a ``set_aside`` file is only there. A ``deleted``
    file is nowhere.
    """
    in_roll = [folder / copy.roll / copy.rel_path for folder in (settings.inbox, settings.incoming)]
    in_roll.append(in_roll[0])
    aside = settings.rejected / copy.roll / copy.rel_path
    if copy.stage is Stage.DELETED:
        return []
    if copy.stage is Stage.SET_ASIDE:
        return [aside]
    if copy.stage is Stage.REJECTED:
        return [*in_roll, aside]
    if copy.stage is Stage.ARCHIVED and copy.library_path is not None:
        return [settings.library / copy.library_path, *in_roll]
    return in_roll


def _on_dataset(
    settings: Settings, copy: CataloguedCopy, *, apart_from: Path | None = None
) -> bool:
    """Whether a catalogued file is where its stage says, with the size it recorded.

    One ``lstat`` per place (:func:`_places`) and no read.

    ``apart_from`` is a folder whose own files do not count. The sweep passes the
    folder it is about to remove, so that folder is never its own surviving copy.
    """
    return any(
        _is_file_of_size(place, copy.size)
        for place in _places(settings, copy)
        if apart_from is None or apart_from not in place.parents
    )


def _is_file_of_size(path: Path, size: int) -> bool:
    try:
        found = path.lstat()
    except OSError:
        return False
    return stat.S_ISREG(found.st_mode) and found.st_size == size


def _missing_copies(
    source: Path,
    settings: Settings,
    missing: Sequence[_Lost],
    waiting: Path | None,
    *,
    after_copy: bool = False,
) -> MissingCopyError:
    """``waiting`` is where the first roll's files are when its bring-back stopped half way."""
    rolls = sorted({lost.roll for lost in missing})
    one = len(missing) == 1
    named = [
        f"{lost.roll}/{lost.rel_path}" + (f", kept at {lost.place}" if lost.kept else "")
        for lost in missing
    ]
    steps: list[str] = []
    in_roll = [lost for lost in missing if not lost.kept]
    if in_roll:
        roll = in_roll[0].roll
        steps.append(
            f"The files of roll {roll} are safe in {waiting}: it was being brought back. To "
            f"finish that, run: image-roll bring-back {waiting.name}."
            if waiting is not None
            else f"Restore {settings.inbox / roll} from a snapshot or a backup. If a folder under "
            f"{settings.incoming} holds the roll's files instead, rename it to "
            f"{settings.incoming / roll}."
        )
    kept = [lost for lost in missing if lost.kept]
    if kept:
        first = kept[0]
        copy_back = (
            ""
            if first.on_source is None
            else f", or copy {source / first.on_source} to {first.place} by hand: it has the "
            "checksum the catalogue recorded"
        )
        steps.append(
            f"A kept file belongs under {settings.library}: restore "
            f"{'it' if len(kept) == 1 else 'each'} from a snapshot or a backup{copy_back}."
        )
    return MissingCopyError(
        f"Couldn't ingest {source}: {len(missing)} of its files {'is' if one else 'are'} in the "
        f"catalogue as part of {_some([f'roll {name}' for name in rolls])}, and the catalogued "
        f"{'copy is' if one else 'copies are'} missing from the dataset or no longer the "
        f"size recorded ({_some(named)}). "
        + (
            "The run removed the copies it had made, and no file was skipped."
            if after_copy
            else "Nothing was copied and no file was skipped."
        ),
        hint=f"{source} may hold the only copy of these files: keep it and do not format it. "
        f"{' '.join(steps)} Then run the ingest again.",
    )


# --- copying -------------------------------------------------------------------------------


def _check_free_space(source: Path, settings: Settings, needed: int) -> None:
    free = shutil.disk_usage(settings.incoming).free
    if needed > free:
        raise DestinationFullError(
            f"Couldn't ingest {source}: the new files need {format_size(needed)} and "
            f"{format_size(free)} is free on the dataset at {settings.photos_root}. Nothing "
            "was copied.",
            hint=f"Free at least {format_size(needed - free)} on the dataset, then run the "
            "ingest again.",
        )


def _new_work_folder(settings: Settings) -> Path:
    """A folder under ``.incoming`` that belongs to this run alone."""
    try:
        return Path(tempfile.mkdtemp(prefix=WORK_PREFIX, dir=settings.incoming))
    except OSError as error:
        raise DestinationError(
            f"Couldn't create a work folder in {settings.incoming}: {error.strerror or error}.",
            hint="Check that this user may write to the dataset's 00_inbox/.incoming folder, "
            "then run the ingest again.",
        ) from error


def _copy_new(
    source: Path,
    settings: Settings,
    catalogue: Catalogue,
    to_copy: Sequence[PurePosixPath],
    checked: Sequence[_SourceFile],
    expected: Mapping[PurePosixPath, str],
    sizes: Mapping[PurePosixPath, int | None],
    report: Progress,
) -> tuple[Path | None, list[_SourceFile], list[Duplicate]]:
    """Copy the files, split the source again with every checksum, and keep the new copies.

    Returns the work folder, which then holds the new files' copies alone, or
    ``None`` when no copied file was new and the folder is gone. Then the new
    files and the duplicates, as :func:`_split_duplicates` gives them.
    """
    needed = _bytes(sizes, to_copy)
    report.phase(
        Phase.COPYING, files_total=len(to_copy), bytes_total=needed, later_files=len(to_copy)
    )
    _check_free_space(source, settings, needed)
    work = _new_work_folder(settings)
    copies = {copy.rel_path: copy for copy in _copy_all(source, work, to_copy, expected, report)}
    fresh, duplicates = _after_copy(source, work, checked, copies, settings, catalogue)
    late = [file for file in fresh if file.rel_path not in copies]
    if late:
        # The catalogue changed between the check and now, for example a roll was removed.
        report.phase(
            Phase.COPYING,
            files_total=len(late),
            bytes_total=sum(file.size for file in late),
            later_files=len(fresh),
        )
        late_expected = {file.rel_path: file.sha256 for file in late}
        _copy_all(source, work, list(late_expected), late_expected, report)
    if not fresh:
        shutil.rmtree(work, ignore_errors=True)
        return None, fresh, duplicates
    new = {file.rel_path for file in fresh}
    _discard_copies(work, [rel_path for rel_path in copies if rel_path not in new])
    return work, fresh, duplicates


def _copy_all(
    root: Path,
    work: Path,
    rel_paths: Sequence[PurePosixPath],
    expected: Mapping[PurePosixPath, str],
    report: Progress,
) -> list[_SourceFile]:
    """Copy and verify each file, in order, and say what each copy holds.

    Each file is read once, by its copy. A file read before the copy has its
    checksum in ``expected``, and the copy must have it too. One copy is read
    back in a second thread while the next file is copied, so the card and the
    dataset work at the same time (``docs/ingest.md`` §5). Only this thread
    reports progress. On a failure the verified copies stay in ``work``, and no
    unfinished copy is left.
    """
    copies: list[_SourceFile] = []
    started: Unverified | None = None
    try:
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="read-back") as reading:
            reading_back: tuple[PurePosixPath, Future[Copied]] | None = None
            for rel_path in rel_paths:
                started = start_copy(
                    root / rel_path,
                    work / rel_path,
                    sha256=expected.get(rel_path),
                    on_chunk=report.advance,
                )
                if reading_back is not None:
                    copies.append(_read_back(*reading_back, report))
                reading_back = (rel_path, reading.submit(finish_copy, started))
                started = None
            if reading_back is not None:
                copies.append(_read_back(*reading_back, report))
    except BaseException as error:
        if started is not None:
            started.discard()
        copied = sum(not is_unfinished(entry.name) for entry in _entries_under(work))
        if not copied:
            shutil.rmtree(work, ignore_errors=True)
        if isinstance(error, IngestError):
            raise _with_what_is_left(error, work, copied) from error
        raise
    return copies


def _read_back(
    rel_path: PurePosixPath, reading_back: Future[Copied], report: Progress
) -> _SourceFile:
    """Wait for a copy's read-back, showing the run is alive, and count the file done."""
    while not wait([reading_back], timeout=READ_BACK_TICK).done:
        report.tick()
    copied = reading_back.result()
    report.advance(files=1)
    return _SourceFile(rel_path, copied.sha256, copied.size)


def _after_copy(
    source: Path,
    work: Path,
    checked: Sequence[_SourceFile],
    copies: Mapping[PurePosixPath, _SourceFile],
    settings: Settings,
    catalogue: Catalogue,
) -> tuple[list[_SourceFile], list[Duplicate]]:
    """Split the source again, now that the copies have given every file's checksum.

    A copied file whose content is known is a duplicate after all. One whose
    catalogued copy is missing stops the run, which first removes ``work``: the
    source may hold the only copy (:func:`_split_duplicates`).
    """
    hashed = [*copies.values(), *(file for file in checked if file.rel_path not in copies)]
    hashed.sort(key=lambda file: file.rel_path)
    try:
        return _split_duplicates(source, hashed, settings, catalogue, after_copy=True)
    except MissingCopyError:
        shutil.rmtree(work, ignore_errors=True)
        raise


def _discard_copies(work: Path, rel_paths: Sequence[PurePosixPath]) -> None:
    """Remove the copies of files whose content turned out to be known, and the folders they
    leave empty. Only the run's own work folder is touched: the source never is."""
    for rel_path in rel_paths:
        copy = work / rel_path
        try:
            copy.unlink()
        except OSError as error:
            raise DestinationError(
                f"Couldn't remove {copy}, the copy of a file the catalogue already holds: "
                f"{error.strerror or error}. No roll was made and the catalogue is unchanged.",
                hint=f"Check the permissions of {work.parent}, then run the ingest again. The "
                f"next run that succeeds removes {work}.",
            ) from error
        folder = copy.parent
        while folder != work:
            try:
                folder.rmdir()
            except OSError:
                break  # it holds another copy
            folder = folder.parent


def _with_what_is_left(error: IngestError, work: Path, copied: int) -> IngestError:
    """The same error, saying that no roll was made and where the partial copy is."""
    hint = error.hint or "Run the ingest again."
    if copied:
        hint += (
            f" The {copied} file(s) copied before this one are in {work} and are not in the "
            "catalogue. The next run that succeeds removes that folder."
        )
    return type(error)(
        f"{error.message} No roll was made and the catalogue is unchanged.", hint=hint
    )


def _scanned_files(
    work: Path, fresh: Sequence[_SourceFile], reader: MetadataReader, report: Progress
) -> list[ScannedFile]:
    """The copies as the catalogue will record them, with metadata read from the copies.

    The reader is asked ``METADATA_BATCH`` files at a time, so progress moves while it reads.
    """
    paths = {file.rel_path: work / file.rel_path for file in fresh}
    copies = list(paths.values())
    metadata: dict[Path, FileMetadata] = {}
    for start in range(0, len(copies), METADATA_BATCH):
        batch = copies[start : start + METADATA_BATCH]
        metadata.update(reader.read(batch))
        report.advance(files=len(batch))
    scanned: list[ScannedFile] = []
    for file in fresh:
        kind, format_name = classify(file.rel_path)
        scanned.append(
            ScannedFile(
                rel_path=file.rel_path,
                size=file.size,
                sha256=file.sha256,
                kind=kind,
                format=format_name,
                metadata=metadata.get(paths[file.rel_path], FileMetadata()),
            )
        )
    return scanned


def _check_copies(work: Path, fresh: Sequence[_SourceFile]) -> None:
    """Before the catalogue write: the folder holds exactly the files about to be catalogued."""
    wrong = differences(work, {file.rel_path: file.size for file in fresh})
    if wrong:
        raise DestinationError(
            f"Couldn't catalogue the copies in {work}: the folder no longer holds exactly the "
            f"files this run copied ({_some(wrong)}). Nothing was catalogued.",
            hint="Another program changed the ingest's work folder. Check that nothing else "
            "writes to 00_inbox/.incoming, then run the ingest again.",
        )


# --- naming and cataloguing ----------------------------------------------------------------


def _roll_date(scanned: Sequence[ScannedFile], today: date | None) -> date:
    """The earliest capture date in the roll, or the day of the run when no file has one."""
    times = [file.metadata.capture_time for file in scanned if file.metadata.capture_time]
    if times:
        return min(times).date()
    return today or date.today()


def _commonest_model(scanned: Sequence[ScannedFile]) -> str:
    """A slug of the device model most files name. A tie resolves alphabetically."""
    models = Counter(file.metadata.model for file in scanned if file.metadata.model)
    if not models:
        return UNKNOWN_SOURCE
    return source_slug(min(models, key=lambda model: (-models[model], model)))


def next_roll_name(prefix: str, settings: Settings, catalogue: Catalogue) -> str:
    """``<prefix><nn>`` with the first counter above every one already used.

    Ingest's prefix is ``<date>_<source>_``.

    A retired roll's name counts as used: its previews, its ``_rejected`` folder and
    the retired record are all keyed by it.
    """
    used = {roll.name for roll in catalogue.list_rolls()}
    used.update(retired.name for retired in catalogue.list_retired_rolls())
    for folder in (settings.inbox, settings.incoming):
        used.update(entry.name for entry in folder.iterdir())
    counters = [
        int(name[len(prefix) :])
        for name in used
        if name.startswith(prefix) and name[len(prefix) :].isdecimal()
    ]
    return f"{prefix}{max(counters, default=0) + 1:02d}"


def _catalogue_roll(
    settings: Settings,
    catalogue: Catalogue,
    work: Path,
    shots: Sequence[ShotDraft],
    *,
    day: date,
    source: str,
) -> tuple[Roll, Path]:
    """Give the work folder its roll name and write the roll to the catalogue.

    The folder is renamed to ``.incoming/<roll>`` first, so that a run stopped
    after the catalogue write leaves a folder the next run finds by the roll's
    name. Another run may take the same name at the same moment, in ``.incoming``
    or in the catalogue. This run then takes the next counter.
    """
    reason = "no attempt was made"
    for _ in range(NAME_ATTEMPTS):
        name = next_roll_name(f"{day.isoformat()}_{source}_", settings, catalogue)
        claimed = settings.incoming / name
        try:
            work.rename(claimed)
        except OSError as error:
            reason = f"renaming {work} to {claimed} failed: {error.strerror or error}"
            continue
        work = claimed
        _flush_folders(work)
        try:
            return catalogue.create_roll(name, source, shots, actor=ACTOR), work
        except DuplicateRollError:
            reason = f"another run catalogued a roll named {name} at the same moment"
    raise DestinationError(
        f"Couldn't find a free roll name for {day.isoformat()}_{source} in {NAME_ATTEMPTS} "
        f"tries ({reason}). The verified copies are in {work} and are not in the catalogue.",
        hint="Run the ingest again. If it happens again, check that this user may write to "
        "00_inbox/.incoming and that no other program creates folders there.",
    )


def _move_into_inbox(pending: Path, final: Path) -> None:
    """Put a catalogued roll's folder in the inbox with one rename."""
    try:
        pending.rename(final)
    except OSError as error:
        if not os.path.lexists(pending) and final.is_dir():
            return  # another run finished this roll between the check and the rename
        raise InterruptedRollError(
            f"Couldn't finish roll {final.name}: moving {pending} to {final} failed "
            f"({error.strerror or error}). The roll is in the catalogue and its files are "
            f"complete in {pending}.",
            hint=f"Check that nothing else sits at {final} and that this user may write to "
            f"{final.parent}, then run the ingest again. It finishes the roll.",
        ) from error
    flush_folder(final.parent)
    flush_folder(pending.parent)


def make_read_only(folder: Path) -> bool:
    """Files ``0444``, folders ``0555``, the roll folder itself last.

    Returns whether the folder now refuses writes. A roll folder that is
    read-only therefore means every file in it is too. A filesystem that
    refuses the change gives ``False``, as one that ignores it does: the roll is
    complete either way, so this is never an error.
    """
    try:
        for parent, _, names in os.walk(folder, topdown=False):
            for name in names:
                Path(parent, name).chmod(FILE_MODE)
            Path(parent).chmod(FOLDER_MODE)
        return not _is_writable(folder)
    except OSError:
        return False


def _is_writable(folder: Path) -> bool:
    return bool(stat.S_IMODE(folder.stat().st_mode) & 0o222)


def _still_writable(name: str, folder: Path) -> str:
    return (
        f"Roll {name} is complete, but its folder {folder} could not be made read-only: the "
        "filesystem refused or ignored the permission change. Nothing on disk stops a write "
        "to it."
    )


def _log_duplicates(
    catalogue: Catalogue, duplicates: Sequence[Duplicate], source: Path, roll: Roll | None
) -> None:
    """One ``duplicate_skipped`` event per skipped file, written once the outcome is known."""
    for duplicate in duplicates:
        detail = {
            "path": duplicate.rel_path.as_posix(),
            "sha256": duplicate.sha256,
            "reason": _reason(duplicate),
            "source": str(source),
        }
        if duplicate.same_as is not None:
            detail["same_as"] = duplicate.same_as.as_posix()
        catalogue.record_event(
            DUPLICATE_SKIPPED,
            actor=ACTOR,
            roll_id=None if roll is None else roll.id,
            detail=detail,
        )


def _reason(duplicate: Duplicate) -> str:
    if duplicate.same_as is not None:
        return "repeated_on_source"
    return (duplicate.known or Known.CATALOGUED).value


# --- leftovers of earlier runs -------------------------------------------------------------


def _sweep_leftovers(
    settings: Settings, catalogue: Catalogue, source: Path, report: Progress | None = None
) -> tuple[list[Path], list[Leftover]]:
    """Remove folders under ``.incoming`` whose every file has a catalogued copy on the dataset.

    A folder that holds a file the live rolls do not know, or one whose
    catalogued copy is not elsewhere on the dataset (a rejected file that was
    deleted, too), is kept and reported: it may
    hold the only copy of a photo, or belong to a run that is still going. The
    folder's own files never count as that other copy, which matters when another
    run catalogues a roll after this run listed the rolls. An unfinished
    copy counts as no file: it never keeps a folder, and it goes when the folder
    goes. A folder with no file in it is left alone, because a run that has just
    started looks like that. ``report`` hears a tick for each chunk of a leftover read: a big
    leftover takes a while, and the run must not look stalled meanwhile.
    """
    alive = Progress() if report is None else report
    catalogued = {roll.name for roll in catalogue.list_rolls()}
    origin = source.resolve()
    removed: list[Path] = []
    kept: list[Leftover] = []
    for folder in sorted(settings.incoming.iterdir()):
        if folder.is_symlink() or not folder.is_dir() or folder.name in catalogued:
            continue
        resolved = folder.resolve()
        if origin == resolved or resolved in origin.parents or origin in resolved.parents:
            # Never delete what this run read from.
            kept.append(
                Leftover(
                    folder,
                    "this run read files from it",
                    "A later run removes it once every file in it is in the catalogue.",
                )
            )
            continue
        entries = sorted(_entries_under(folder))
        if not entries:
            continue
        whole = [rel_path for rel_path in entries if not is_unfinished(rel_path.name)]
        if not whole:
            # A run that is copying its first file looks like this too.
            kept.append(
                Leftover(
                    folder,
                    f"it holds only an unfinished copy ({entries[0]})",
                    "An unfinished copy is not a whole file. If no other ingest is running, "
                    "remove the folder.",
                )
            )
            continue
        needed = _needed_leftover(folder, whole, settings, catalogue, alive)
        if needed is not None:
            kept.append(needed)
            continue
        try:
            shutil.rmtree(folder)
        except OSError as error:
            kept.append(
                Leftover(
                    folder,
                    f"it could not be removed ({error.strerror or error})",
                    "Every file in it is in the catalogue, so it is safe to remove by hand.",
                )
            )
        else:
            removed.append(folder)
    return removed, kept


def _needed_leftover(
    folder: Path,
    entries: Sequence[PurePosixPath],
    settings: Settings,
    catalogue: Catalogue,
    alive: Progress,
) -> Leftover | None:
    """Why a leftover folder must stay, for the first entry that gives a reason.

    ``None`` when every entry is provably a second copy: a regular file whose
    bytes the catalogue holds, with the catalogued copy on the dataset.
    """
    for rel_path in entries:
        path = folder / rel_path
        copies: Sequence[CataloguedCopy] = ()
        with suppress(OSError):
            if stat.S_ISREG(path.lstat().st_mode):
                digest, _ = hash_file(path, on_chunk=lambda size: alive.tick())
                copies = catalogue.catalogued_copies([digest]).get(digest, ())
                if not copies:
                    was = [
                        copy
                        for copy in catalogue.retired_copies([digest]).get(digest, ())
                        if copy.fate in _KNOWN_FATES
                    ]
                    if was:
                        return _was_finished(folder, rel_path, was[0].roll, was[0].fate)
        if not copies:
            return Leftover(
                folder,
                f"{rel_path} is not in the catalogue",
                "If no other ingest is running, add its files with "
                f"`image-roll ingest {folder}`, or remove the folder to discard them.",
            )
        if not any(_on_dataset(settings, copy, apart_from=folder) for copy in copies):
            roll = copies[0].roll
            if all(copy.stage in _DISCARDED_STAGES for copy in copies):
                return _was_finished(folder, rel_path, roll, FileFate.DELETED)
            if copies[0].stage is Stage.ARCHIVED:
                return Leftover(
                    folder,
                    f"{rel_path} is a kept file of roll {roll}, and its copy in the library "
                    f"({settings.library / (copies[0].library_path or '')}) is missing from "
                    "the dataset",
                    "This folder may hold the only copy outside Immich, so do not remove it. "
                    "Restore the library file from a snapshot or a backup, or copy this "
                    "folder's file to that place by hand.",
                )
            if folder == settings.incoming / roll:
                # Another run catalogued this roll after this run listed the rolls.
                return Leftover(
                    folder,
                    f"it is roll {roll}'s own folder, waiting to move into the inbox",
                    "If no other ingest is running, run the ingest again to finish the roll.",
                )
            return Leftover(
                folder,
                f"{rel_path} is in the catalogue as part of roll {roll}, and that roll's copy "
                "is missing from the dataset",
                f"This folder may hold the only copy, so do not remove it. If it holds roll "
                f"{roll}'s files and no other ingest is running, rename it to "
                f"{settings.incoming / roll} and run the ingest again: the run checks the "
                "folder against the catalogue before it moves it into the inbox.",
            )
    return None


def _was_finished(folder: Path, rel_path: PurePosixPath, roll: str, fate: FileFate) -> Leftover:
    """A leftover file whose content the catalogue has dealt with and holds no other copy of.

    The sweep removes a copy only when it has found another one on disk, so the
    folder stays, and a person decides.
    """
    if fate is FileFate.ARCHIVED:
        reason = f"{rel_path} was kept as part of roll {roll}, which has left the catalogue"
        advice = (
            "Its kept copy is in the library and in Immich. If you do not need this copy, "
            "remove the folder by hand."
        )
    else:
        reason = (
            f"{rel_path} was not kept when roll {roll} was approved, and its set-aside copy was "
            f"deleted after {REJECT_RETENTION.days} days or is no longer on the dataset"
        )
        advice = (
            "This folder may hold the last copy of a file that was not kept. To discard it, remove "
            "the folder by hand."
        )
    return Leftover(folder, reason, advice)


# --- folders on disk -----------------------------------------------------------------------


def _entries_under(folder: Path) -> set[PurePosixPath]:
    """Every entry under a folder that is not itself a folder, relative to it."""
    found: set[PurePosixPath] = set()
    for parent, folders, names in os.walk(folder):
        links = [name for name in folders if Path(parent, name).is_symlink()]
        for name in (*names, *links):
            found.add(PurePosixPath(Path(parent, name).relative_to(folder).as_posix()))
    return found


def differences(folder: Path, expected: Mapping[PurePosixPath, int]) -> list[str]:
    """How a folder's contents differ from a list of files and their sizes."""
    found = {rel_path: (folder / rel_path).lstat().st_size for rel_path in _entries_under(folder)}
    wrong = [f"{rel_path} is missing" for rel_path in sorted(expected.keys() - found.keys())]
    wrong += [
        f"{rel_path} is not one of the roll's files"
        for rel_path in sorted(found.keys() - expected.keys())
    ]
    wrong += [
        f"{rel_path} has {found[rel_path]} bytes where {expected[rel_path]} were copied"
        for rel_path in sorted(expected.keys() & found.keys())
        if found[rel_path] != expected[rel_path]
    ]
    return wrong


def _some(items: Sequence[str]) -> str:
    """The first few items, and how many more there are."""
    shown = ", ".join(items[:3])
    return shown if len(items) <= 3 else f"{shown} and {len(items) - 3} more"


def _flush_folders(folder: Path) -> None:
    """Flush a folder tree's entries to disk, and its parent's entry for it."""
    for parent, _, _ in os.walk(folder):
        flush_folder(Path(parent))
    flush_folder(folder.parent)


def flush_folder(folder: Path) -> None:
    """Ask the disk to keep a folder's entries. A filesystem that cannot is no error."""
    with suppress(OSError):
        descriptor = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
