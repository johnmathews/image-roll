"""The folders of the preset check: the person's, which are only read, and its own."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from image_roll.catalogue.formats import classify
from image_roll.catalogue.models import FileKind
from image_roll.config import Settings
from image_roll.lut.errors import LutError, MatchError
from image_roll.lut.matching import (
    CHART_NAME,
    find_exports,
    find_strays,
    preset_folders,
    untouched_folder,
)
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.files import matching_folder, results_folder
from image_roll.render.run import AREA, OUTSIDE, is_within

EVERY_STEP = "docs/presets.md §2 has every step."


def check_apart(settings: Settings) -> None:
    """Refuse to run when a folder this writes to and one that is only read are not apart.

    Links are followed. A run replaces and removes files in its own folders, so one that leads
    into the exports would cost a person their work.
    """
    exports = settings.preset_exports
    theirs = [
        settings.presets,
        *_folders_in(settings.presets),
        settings.preset_raws,
        exports,
        *_folders_in(exports),
        settings.inbox,
        settings.library,
    ]
    own = [
        settings.preset_check,
        results_folder(settings),
        matching_folder(settings),
        *_folders_in(matching_folder(settings)),
        settings.previews / AREA / OUTSIDE,
        settings.render_scratch,
    ]
    for mine in own:
        for other in theirs:
            if is_within(mine, other) or is_within(other, mine):
                raise PresetCheckError(
                    f"Couldn't check the presets: {mine}, which the check writes to, and {other}, "
                    "which it only reads, are not apart. One leads into the other. Nothing was "
                    "changed.",
                    hint="Look for a link among these folders, and remove it.",
                )


def _folders_in(folder: Path) -> list[Path]:
    try:
        return [path for path in folder.iterdir() if path.is_dir()]
    except OSError:
        return []


def check_there(settings: Settings) -> None:
    if not settings.cull.is_dir():
        # Made here, it could end up under a mount that is down.
        raise PresetCheckError(
            f"Couldn't check the presets: the folder {settings.cull} is missing.",
            hint="Check that the photos dataset is mounted. If the dataset is new, run "
            "`image-roll init` once.",
        )
    for folder, what in (
        (settings.preset_exports, "the exports"),
        (settings.preset_raws, "copies of the RAW files that were exported"),
    ):
        if not folder.is_dir():
            raise PresetCheckError(
                f"Couldn't check the presets: there is no folder {folder} with {what}.",
                hint=f"Copy it to the server. {EVERY_STEP}",
            )
    for own in (results_folder(settings), matching_folder(settings)):
        try:
            own.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise PresetCheckError(
                f"Couldn't check the presets: {own} cannot be made ({error.strerror}).",
                hint=f"Check that this user can write to {settings.cull}.",
            ) from error


# --- what there is to judge -------------------------------------------------------------------


@dataclass(slots=True)
class Exports:
    """One folder of exports. ``name`` is ``None`` for the one with no preset."""

    folder: Path
    name: str | None
    exports: dict[str, Path] = field(default_factory=dict)
    #: Why none of its photos can be judged.
    fault: LutError | None = None
    #: TIFFs that no RAW copy has the name of.
    strangers: tuple[str, ...] = ()
    #: By photo, the file that has its name and is no TIFF.
    other_kinds: dict[str, Path] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return hashlib.sha256(os.fsencode(self.folder.name)).hexdigest()[:16]

    @property
    def has_chart(self) -> bool:
        return (self.folder / CHART_NAME).is_file()


def read_all_exports(exports: Path, photos: Sequence[str]) -> tuple[Exports, list[Exports]]:
    """The folder with no preset, and one for each preset."""
    try:
        untouched = read_exports(untouched_folder(exports), None, photos)
    except MatchError as error:  # Two folders are named for it.
        untouched = Exports(exports, None, fault=error)
    return untouched, [read_exports(each, each.name, photos) for each in preset_folders(exports)]


def read_exports(folder: Path, name: str | None, photos: Sequence[str]) -> Exports:
    found = Exports(folder, name)
    try:
        found.exports = find_exports(folder, photos)
    except LutError as error:
        found.fault = error
        return found
    by_name = {photo.casefold(): photo for photo in photos}
    strays = find_strays(folder, photos)
    found.other_kinds = {
        by_name[path.stem.casefold()]: path for path in strays if path.stem.casefold() in by_name
    }
    found.strangers = tuple(path.stem for path in strays if path.stem.casefold() not in by_name)
    return found


def mark(path: Path) -> str:
    """What tells one version of a file from the next without reading it."""
    try:
        found = path.stat()
    except OSError:
        return f"{path.name}: missing"
    return f"{path.name}: {found.st_size} bytes at {found.st_mtime_ns}"


def raw_copies(folder: Path) -> dict[str, Path]:
    """The RAW copies by name. ``find_photos`` refuses two that share one, later."""
    try:
        return {
            path.stem: path
            for path in sorted(folder.iterdir())
            if not path.name.startswith(".")
            and classify(path)[0] is FileKind.RAW
            and path.is_file()
        }
    except OSError as error:
        raise PresetCheckError(
            f"Couldn't check the presets: {folder} cannot be read ({error.strerror}).",
            hint="Check that this user can read it.",
        ) from error
