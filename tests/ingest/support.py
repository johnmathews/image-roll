"""Helpers shared by the ingest tests."""

from __future__ import annotations

import errno
import os
import socket
import stat
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from image_roll.catalogue.models import FileRecord, Roll, Shot
from image_roll.catalogue.store import Catalogue, Event
from image_roll.config import Settings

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
