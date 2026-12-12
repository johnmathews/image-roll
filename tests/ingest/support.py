"""Helpers shared by the ingest tests."""

from __future__ import annotations

import errno
import os
import shutil
import socket
import stat
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from image_roll.catalogue.models import (
    REJECT_RETENTION,
    Decision,
    FileRecord,
    Roll,
    RollState,
    Shot,
    Stage,
)
from image_roll.catalogue.store import Catalogue, Event
from image_roll.config import Settings
from image_roll.promote.promote import READY_MARKER, promote_roll
from image_roll.upload.archive import archive_roll
from image_roll.upload.close import close_roll

#: The roll the synthetic card becomes: its earliest capture date and its commonest model.
ROLL = "2026-12-11_ec-1_01"
FILE_MODE = 0o444
FOLDER_MODE = 0o555


class Crash(BaseException):
    """Stands in for a killed process: no ``except Exception`` handler sees it."""


def crash(*args: object, **kwargs: object) -> None:
    """Stands in for any step of a run, to kill the run at that step."""
    raise Crash


def lock(root: Path) -> None:
    """Make a tree read-only, as a card mounted with ``-o ro`` is: any write then fails."""
    for folder, _, names in os.walk(root, topdown=False):
        for name in names:
            path = Path(folder, name)
            if not path.is_symlink():
                path.chmod(FILE_MODE)
        Path(folder).chmod(FOLDER_MODE)


def unlock(root: Path) -> None:
    """Make a tree writable again, so a test can change the card between two ingests."""
    for folder, _, names in os.walk(root):
        Path(folder).chmod(0o755)
        for name in names:
            path = Path(folder, name)
            if not path.is_symlink():
                path.chmod(0o644)


def modes(root: Path) -> dict[str, int]:
    """Permission bits of ``root`` (as ``.``) and of every file and folder under it."""
    found = {".": stat.S_IMODE(root.lstat().st_mode)}
    for path in sorted(root.rglob("*")):
        found[path.relative_to(root).as_posix()] = stat.S_IMODE(path.lstat().st_mode)
    return found


def folder_times(root: Path) -> dict[str, int]:
    """Modification time of ``root`` and of every folder under it: a new entry changes it."""
    folders = [root, *(path for path in sorted(root.rglob("*")) if path.is_dir())]
    return {path.relative_to(root).as_posix(): path.stat().st_mtime_ns for path in folders}


def entries(folder: Path) -> list[str]:
    """Names in a folder, sorted."""
    return sorted(path.name for path in folder.iterdir())


def files_under(folder: Path) -> set[PurePosixPath]:
    """Relative paths of every regular file under a folder."""
    return {
        PurePosixPath(path.relative_to(folder).as_posix())
        for path in folder.rglob("*")
        if path.is_file() and not path.is_symlink()
    }


def rolls(settings: Settings) -> list[Roll]:
    """Every catalogued roll, oldest first."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return list(reversed(catalogue.list_rolls()))


def shots_of(settings: Settings, roll: Roll) -> list[Shot]:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return catalogue.list_shots(roll.id)


def files_of(settings: Settings, roll: Roll | None = None) -> list[FileRecord]:
    """The files of one roll, or of the whole catalogue."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return catalogue.list_files(roll_id=None if roll is None else roll.id)


def events(settings: Settings, action: str | None = None) -> list[Event]:
    """Every event, or those with one action, oldest first."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return [event for event in catalogue.events() if action in (None, event.action)]


def finish_roll(
    settings: Settings,
    name: str,
    *,
    reject: Collection[str] = (),
    keep_all: bool = False,
    close: bool = True,
) -> None:
    """Take an ingested roll to the end of the pipeline with the real promote, archive and
    close. Only immich-go is left out: its clean run is recorded by hand.

    ``reject`` names the shots to reject, by key. A roll whose every shot is rejected ends
    as ``nothing_kept``. ``keep_all`` promotes the rejected shots too, as the fallback for a
    cull that went wrong does. ``close=False`` stops after the archive.
    """
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.get_roll(name)
        shots = catalogue.list_shots(roll.id)
        for shot in shots:
            if shot.key in reject:
                catalogue.set_decision(shot.id, Decision.REJECT, actor="test")
        kept = [shot for shot in shots if keep_all or shot.key not in reject]
        if kept:
            promote_roll(catalogue, settings, name, keep_all=keep_all)
            folder = settings.outbox / name
            (folder / READY_MARKER).unlink()
            folder.rename(settings.done / name)
            for shot in kept:
                catalogue.move_shot_files(shot.id, Stage.UPLOADED, actor="upload")
            catalogue.set_roll_state(roll.id, RollState.UPLOADED, actor="upload")
            archive_roll(catalogue, settings, name)
        else:
            promote_roll(catalogue, settings, name, reject_all=True)
        if close:
            close_roll(catalogue, settings, name)


def delete_set_aside(settings: Settings, name: str) -> int:
    """What the deletion after the retention does: every set-aside file of the roll goes
    from disk, with its folder, and the catalogue records it. Returns how many went."""
    later = datetime.now(UTC) + REJECT_RETENTION + timedelta(days=1)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.get_roll(name)
        due = [each for each in catalogue.deletable_files(later) if each.roll_id == roll.id]
        for each in due:
            catalogue.mark_deleted(each.file_id, now=later, actor="sweep")
    folder = settings.rejected / name
    if folder.is_dir():
        unlock(folder)
        shutil.rmtree(folder)
    return len(due)


def retire(settings: Settings, name: str) -> None:
    """Move a closed roll whose rejects are deleted out of the live tables."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        catalogue.retire_roll(catalogue.get_roll(name).id, actor="sweep")


class FailingReader:
    """A source file that gives its bytes and then fails, as a card pulled mid-read does."""

    def __init__(self, handle: BinaryIO, *, good_reads: int = 1) -> None:
        self._handle = handle
        self._good_reads = good_reads

    def __enter__(self) -> FailingReader:
        return self

    def __exit__(self, *exc: object) -> None:
        self._handle.close()

    def fileno(self) -> int:
        return self._handle.fileno()

    def read(self, size: int) -> bytes:
        if self._good_reads == 0:
            raise OSError(errno.EIO, "Input/output error")
        self._good_reads -= 1
        return self._handle.read(size)


@dataclass
class Received:
    method: str
    path: str
    body: bytes
    content_type: str | None


@dataclass
class FakeNtfy:
    """A local stand-in for an ntfy server. It records every request it gets."""

    url: str
    requests: list[Received] = field(default_factory=list)
    #: The HTTP status every reply carries.
    status: int = 200
    #: Seconds to wait before replying.
    delay: float = 0.0


def closed_port_url() -> str:
    """A URL on 127.0.0.1 where nothing listens."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}/secret-topic"
