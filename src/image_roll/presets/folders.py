"""The folders of the preset check: the person's, which are only read, and its own."""

from __future__ import annotations

from pathlib import Path

from image_roll.catalogue.formats import classify
from image_roll.catalogue.models import FileKind
from image_roll.config import Settings
from image_roll.lut.exports import EVERY_STEP
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.files import luts_folder, reduced_folder, results_folder
from image_roll.render.run import AREA, OUTSIDE, is_within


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
        luts_folder(settings),
        *_folders_in(luts_folder(settings)),
        reduced_folder(settings),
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
    for own in (results_folder(settings), luts_folder(settings), reduced_folder(settings)):
        try:
            own.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise PresetCheckError(
                f"Couldn't check the presets: {own} cannot be made ({error.strerror}).",
                hint=f"Check that this user can write to {settings.cull}.",
            ) from error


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
