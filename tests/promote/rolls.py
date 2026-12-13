"""Hand-made rolls for the promote and upload tests.

``build_roll`` writes small files under ``00_inbox/<roll>/``, makes the roll
read-only the way a finished ingest does, and catalogues it. The roll holds one
shot of every shape. ``snapshot`` records a folder tree (paths, bytes, modes and
modification times) so a test can assert the inbox is identical afterwards.
"""

from __future__ import annotations

import hashlib
import os
import stat
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from image_roll.catalogue.models import (
    FileKind,
    FileRecord,
    Roll,
    ScannedFile,
    Shot,
    ShotDraft,
    ShotShape,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings

ROLL = "2026-12-01_test_01"

RAW_RENDERED = "DCIM/100TEST/IMG_0001"
RAW_ONLY = "DCIM/100TEST/IMG_0002"
RENDERED_ONLY = "DCIM/100TEST/IMG_0003"
LIVE_PHOTO = "DCIM/100TEST/IMG_0004"
VIDEO = "DCIM/100TEST/MOV_0005"
OTHER = "MISC/notes"

#: One shot of every shape: key, shape, and its files as (path, kind, format).
SHOTS: tuple[tuple[str, ShotShape, tuple[tuple[str, FileKind, str], ...]], ...] = (
    (
        RAW_RENDERED,
        ShotShape.RAW_RENDERED,
        (
            ("DCIM/100TEST/IMG_0001.JPG", FileKind.RENDERED, "jpeg"),
            ("DCIM/100TEST/IMG_0001.RAF", FileKind.RAW, "raf"),
            ("DCIM/100TEST/IMG_0001.RAF.xmp", FileKind.SIDECAR, "xmp"),
        ),
    ),
    (RAW_ONLY, ShotShape.RAW, (("DCIM/100TEST/IMG_0002.DNG", FileKind.RAW, "dng"),)),
    (
        RENDERED_ONLY,
        ShotShape.RENDERED,
        (("DCIM/100TEST/IMG_0003.HEIC", FileKind.RENDERED, "heic"),),
    ),
    (
        LIVE_PHOTO,
        ShotShape.LIVE_PHOTO,
        (
            ("DCIM/100TEST/IMG_0004.HEIC", FileKind.RENDERED, "heic"),
            ("DCIM/100TEST/IMG_0004.MOV", FileKind.VIDEO, "mov"),
        ),
    ),
    (VIDEO, ShotShape.VIDEO, (("DCIM/100TEST/MOV_0005.MP4", FileKind.VIDEO, "mp4"),)),
    (OTHER, ShotShape.OTHER, (("MISC/notes.bin", FileKind.OTHER, "bin"),)),
)

#: Every built file's modification time, in seconds since the epoch: a fixed moment
#: well in the past, so a copy that keeps it is told apart from one made just now.
MTIME = 1_700_000_000


class Crash(BaseException):
    """Stands in for the process dying: no ``except Exception`` handler catches it."""


type Snapshot = dict[str, tuple[int, int, bytes | None]]


@dataclass(frozen=True, slots=True)
class BuiltRoll:
    """A catalogued roll on disk, with what the test needs to check it."""

    roll: Roll
    #: The roll's shots by key.
    shots: dict[str, Shot]
    #: Every file's content by its path inside the roll folder.
    contents: dict[str, bytes]

    @property
    def name(self) -> str:
        return self.roll.name

    def paths_of(self, *keys: str) -> set[str]:
        """The paths of the files of these shots."""
        wanted = set(keys)
        return {path for key, _, files in SHOTS if key in wanted for path, _, _ in files}


def build_roll(
    settings: Settings,
    catalogue: Catalogue,
    name: str = ROLL,
    *,
    changed_on_disk: Collection[str] = (),
    missing_on_disk: Collection[str] = (),
    shots: Collection[str] | None = None,
) -> BuiltRoll:
    """Write, protect and catalogue a roll with one shot of every shape.

    ``changed_on_disk`` names files whose bytes on disk differ from what the
    catalogue recorded, and ``missing_on_disk`` files that are catalogued but
    absent. ``shots`` limits the roll to the shots with those keys.
    """
    folder = settings.inbox / name
    contents: dict[str, bytes] = {}
    drafts: list[ShotDraft] = []
    for key, shape, files in SHOTS:
        if shots is not None and key not in shots:
            continue
        scanned: list[ScannedFile] = []
        for path, kind, file_format in files:
            content = f"{name}:{path}:".encode() + bytes(range(256))
            contents[path] = content
            target = folder.joinpath(*PurePosixPath(path).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            if path not in missing_on_disk:
                target.write_bytes(content + b"changed" if path in changed_on_disk else content)
                os.utime(target, (MTIME, MTIME))
            scanned.append(
                ScannedFile(
                    rel_path=PurePosixPath(path),
                    size=len(content),
                    sha256=hashlib.sha256(content).hexdigest(),
                    kind=kind,
                    format=file_format,
                )
            )
        drafts.append(ShotDraft(key=key, shape=shape, files=tuple(scanned)))
    folder.mkdir(parents=True, exist_ok=True)
    make_read_only(folder)
    roll = catalogue.create_roll(name, "test", drafts, actor="test")
    return BuiltRoll(
        roll=roll,
        shots={shot.key: shot for shot in catalogue.list_shots(roll.id)},
        contents=contents,
    )


def make_read_only(folder: Path) -> None:
    """Remove every write bit under ``folder``, the folder included (``chmod -R a-w``)."""
    for current, _, names in os.walk(folder, topdown=False):
        for file_name in names:
            path = Path(current) / file_name
            path.chmod(path.stat().st_mode & ~0o222)
        Path(current).chmod(Path(current).stat().st_mode & ~0o222)


def snapshot(root: Path) -> Snapshot:
    """Every path under ``root`` with its mode, modification time and bytes."""
    result: Snapshot = {}
    for path in sorted([root, *root.rglob("*")]):
        status = path.lstat()
        content = path.read_bytes() if stat.S_ISREG(status.st_mode) else None
        result[str(path.relative_to(root))] = (status.st_mode, status.st_mtime_ns, content)
    return result


def outbox_snapshot(settings: Settings) -> Snapshot:
    """:func:`snapshot` of the outbox, the outbox folder's own entry left out.

    Promote makes and removes a dot file in the outbox after ``READY``, and a rerun on a
    roll that holds ``READY`` does it again, so the upload path unit sees the marker
    (#43). That changes the outbox folder's own times. Every path inside the outbox is
    still compared.
    """
    result = snapshot(settings.outbox)
    del result["."]
    return result


def tree(root: Path) -> dict[str, bytes]:
    """The files under ``root`` by relative path, with their bytes. Empty when it is absent."""
    if not root.is_dir():
        return {}
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def stages(catalogue: Catalogue, built: BuiltRoll) -> dict[str, Stage]:
    """Each file's stage by its path inside the roll."""
    return {str(record.rel_path): record.stage for record in files(catalogue, built)}


def files(catalogue: Catalogue, built: BuiltRoll) -> list[FileRecord]:
    return catalogue.list_files(roll_id=built.roll.id)
