"""One folder of exports: what is in it, and what the files alone say against judging it."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from image_roll.lut.errors import LutError, MatchError, Refusal
from image_roll.lut.matching import (
    CHART_NAME,
    UNTOUCHED,
    find_exports,
    find_strays,
    preset_folders,
    untouched_folder,
)

EVERY_STEP = "docs/presets.md §2 has every step."


class MissingExport(Refusal):
    """A photo was not exported with this preset."""


class MissingChart(Refusal):
    """The chart was not exported with this preset."""


@dataclass(slots=True)
class Exports:
    """One folder of exports. ``name`` is ``None`` for the one with no preset."""

    folder: Path
    name: str | None
    exports: dict[str, Path] = field(default_factory=dict)
    #: Why none of its photos can be judged.
    fault: Refusal | None = None
    #: Pictures that no RAW file has the name of, one for each name.
    strangers: tuple[Path, ...] = ()
    #: By photo, the file that has its name and is no TIFF.
    other_kinds: dict[str, Path] = field(default_factory=dict)

    @property
    def id(self) -> str:
        return hashlib.sha256(os.fsencode(self.folder.name)).hexdigest()[:16]

    @property
    def label(self) -> str:
        return "No preset" if self.name is None else self.name

    @property
    def against_all(self) -> Refusal | None:
        """What the folder alone says against judging any photo of it."""
        if self.fault is not None:
            return self.fault
        if not (self.exports or self.other_kinds or self.strangers):
            return Refusal(
                f"There is no export in the folder {self.folder.name}.",
                hint=f"Export every photo to it {self._how}. {EVERY_STEP}",
            )
        return self._without_chart if self.exports else None

    def against(self, photo: str) -> Refusal | None:
        """What the folder alone says against judging a photo."""
        if self.fault is not None:
            return self.fault
        if (other := self.other_kinds.get(photo)) is not None:
            return Refusal(
                f"The export {other.name} is no TIFF.",
                hint=f"Export the photo as a 16-bit TIFF. {EVERY_STEP}",
            )
        if photo not in self.exports:
            return MissingExport(
                f"{photo} was not exported {self._how}.",
                hint=f"Export it to the folder {self.folder.name}. {EVERY_STEP}",
            )
        return self._without_chart

    @property
    def _without_chart(self) -> MissingChart | None:
        if self.name is None or (self.folder / CHART_NAME).is_file():
            return None
        return MissingChart(
            f"The chart was not exported {self._how}.",
            hint=f"Export it to the folder {self.folder.name}. {EVERY_STEP}",
        )

    @property
    def _how(self) -> str:
        return "with no preset" if self.name is None else "with this preset"


def read_all_exports(exports: Path, photos: Sequence[str]) -> list[Exports]:
    """The folder with no preset, and then one for each preset."""
    try:
        untouched = read_exports(untouched_folder(exports), None, photos)
    except MatchError as error:  # Two folders are named for it.
        untouched = Exports(exports / UNTOUCHED, None, fault=Refusal.of(error))
    return [
        untouched,
        *(read_exports(each, each.name, photos) for each in preset_folders(exports)),
    ]


def read_exports(folder: Path, name: str | None, photos: Sequence[str]) -> Exports:
    found = Exports(folder, name)
    if not folder.is_dir():
        return found
    try:
        found.exports = find_exports(folder, photos)
    except LutError as error:
        found.fault = Refusal.of(error)
        return found
    by_name = {photo.casefold(): photo for photo in photos}
    strays = find_strays(folder, photos)
    found.other_kinds = {
        by_name[path.stem.casefold()]: path for path in strays if path.stem.casefold() in by_name
    }
    # One photo may be there in two formats, and counts once.
    strangers = {path.stem.casefold(): path for path in strays}
    found.strangers = tuple(path for name, path in strangers.items() if name not in by_name)
    return found
