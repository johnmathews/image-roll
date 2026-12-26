"""The photos, their renders and their exports, and the LUT that was fitted to them.

A LUT turns our rendering of a camera's RAW files into what the editor exports with one preset,
or with none. It holds for one camera, by make and model, and for one recipe. Both are recorded
in a file beside the ``.cube`` file, with the photos it was fitted to and the groups they were
judged in. The rule for each photo's own change before the LUT is there too, so the ``.cube``
file alone is not the whole preset.

The render of a RAW file is found by the file's SHA-256 and the recipe, as the render stage
names it. The editor's export has the RAW file's name. ``docs/matching.md`` §2.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from image_roll.catalogue.formats import classify
from image_roll.catalogue.models import FileKind
from image_roll.lut.cube import Lut, cube_text, read_cube
from image_roll.lut.errors import CubeError, MatchError, PairError
from image_roll.lut.files import written_beside
from image_roll.lut.fit import Coverage
from image_roll.lut.own_change import Rule
from image_roll.lut.tiff import read_facts

#: The folder of what was exported with no preset. Every other folder is named for its preset.
UNTOUCHED = "no-preset"
#: The chart's file name. The editor keeps it, so it is the same in every folder of exports.
CHART_NAME = "image-roll-chart.tif"

#: 1 was one LUT for the camera, with every preset's LUT after it. 2 had no change of a photo
#: before the LUT.
_FORMAT = 3
_RENDER_NAME = re.compile(r"([0-9a-f]{64})\.([a-z]+-([^-]+)-[0-9a-f]{16})\.tif")
_EXPORT_SUFFIXES = frozenset({".tif", ".tiff"})
_NAMES_SHOWN = 5
_FIT_AGAIN = "Fit the LUT again: image-roll lut fit"


@dataclass(frozen=True, slots=True)
class Camera:
    """A camera model, by the names in its photos' EXIF."""

    make: str
    model: str

    def __str__(self) -> str:
        return f"{self.make} {self.model}"


@dataclass(frozen=True, slots=True)
class Render:
    """A RAW file's render, as its name and its EXIF describe it."""

    path: Path
    sha256: str
    recipe: str
    engine_version: str
    camera: Camera
    taken: datetime | None


def read_render(path: Path) -> Render:
    """What a render is of. ``MatchError`` when its name or its EXIF does not say."""
    name = _RENDER_NAME.fullmatch(path.name)
    if name is None:
        raise MatchError(
            f"{path} is not named as a render is, so its recipe is not known.",
            hint="Use the files image-roll render writes, under the names it gives them.",
        )
    facts = read_facts(path)
    if not facts.make or not facts.model:
        raise MatchError(
            f"{path} does not say which camera took the photo, and a LUT belongs to one.",
            hint="Use the file as image-roll render wrote it, from a RAW file with its EXIF.",
        )
    camera = Camera(facts.make, facts.model)
    return Render(path, name[1], name[2], name[3], camera, facts.taken)


@dataclass(frozen=True, slots=True)
class Photo:
    """One RAW file with its render. ``name`` is the file's, without the extension."""

    name: str
    render: Render


def find_photos(
    raws: Path, renders: Path, recipe: str, *, leave_out: Collection[str] = ()
) -> list[Photo]:
    """The RAW files directly in ``raws``, each with its render by ``recipe``.

    ``leave_out`` holds the file names of those that are known to have none.
    ``MatchError`` names every file without one, and says when it has one by another recipe.
    """
    paths = sorted(
        path
        for path in _entries(raws)
        # macOS writes a "._" file beside each file on some disks. It is no photo.
        if not path.name.startswith(".")
        and classify(path)[0] is FileKind.RAW
        and path.is_file()
        and path.name not in leave_out
    )
    if not paths:
        raise MatchError(f"{raws} holds no RAW file.", hint="Name the folder with the RAW files.")
    seen: dict[str, Path] = {}
    for path in paths:
        other = seen.setdefault(path.stem.casefold(), path)
        if other != path:
            raise MatchError(
                f"{other.name} and {path.name} have one name, so an export of it could be of "
                "either.",
                hint="Keep one of them in the folder.",
            )
    there = {path.name for path in _entries(renders)}
    photos, missing, others = [], [], []
    of_content: dict[str, Path] = {}
    for path in paths:
        sha256 = _sha256(path)
        other = of_content.setdefault(sha256, path)
        if other != path:
            raise MatchError(
                f"{other.name} and {path.name} are the same photo under two names, so a LUT "
                "could be judged on a photo it was fitted to.",
                hint="Take one of them out of the folder, and its exports with it.",
            )
        if f"{sha256}.{recipe}.tif" in there:
            photos.append(Photo(path.stem, read_render(renders / f"{sha256}.{recipe}.tif")))
        elif any(name.startswith(f"{sha256}.") for name in there):
            others.append(path.name)
        else:
            missing.append(path.name)
    if others:
        raise MatchError(
            f"The renders of {_some(others)} in {renders} were made by another recipe than "
            f"{recipe}. A LUT holds for one recipe.",
            hint="Render the RAW files again, with: image-roll render --from <folder>. If the "
            "recipe has changed since, fit the LUT again too.",
        )
    if missing:
        raise MatchError(
            f"{renders} holds no render of {_some(missing)}.",
            hint="Render the RAW files with: image-roll render --from <folder>. Or take these "
            "out of the folder of RAW files.",
        )
    return photos


def find_exports(folder: Path, names: Collection[str]) -> dict[str, Path]:
    """The exports in a folder, by the name of the photo each is of.

    A numbered file beside an export is refused, as the editor names a second export.
    """
    by_name = {name.casefold(): name for name in names}
    found: dict[str, Path] = {}
    for path in sorted(_entries(folder)):
        if path.suffix.lower() not in _EXPORT_SUFFIXES or path.name.startswith("."):
            continue
        name = by_name.get(path.stem.casefold())
        if name is None:
            base = by_name.get(re.sub(r"-\d+$", "", path.stem).casefold())
            if base is not None:
                raise MatchError(
                    f"{path} is a second export of {base}, and is probably newer than the first.",
                    hint="Empty the folder and export into it again, or keep only the right "
                    f"file, named {base}{path.suffix}.",
                )
        elif name in found:
            raise MatchError(
                f"{found[name]} and {path} are both exports of {name}.", hint="Keep one of them."
            )
        else:
            found[name] = path
    return found


def find_strays(folder: Path, names: Collection[str]) -> list[Path]:
    """The files in a folder of exports that look like a photo's and match no photo.

    That is every picture that has no photo's name, and a file of another kind that has the
    name of a photo without a TIFF. An export that was renamed, or exported in another format,
    is among them. A chart is no photo, whatever number or format it has.
    """
    files = [
        path
        for path in sorted(_entries(folder))
        if not path.name.startswith(".") and not _is_chart(path) and not path.is_dir()
    ]
    tiffs = {path.stem.casefold() for path in files if path.suffix.lower() in _EXPORT_SUFFIXES}
    known = {name.casefold() for name in names}
    return [
        path
        for path in files
        if (
            path.stem.casefold() in known - tiffs
            if path.stem.casefold() in known
            else _is_picture(path)
        )
    ]


def other_charts(folder: Path) -> list[Path]:
    """The charts beside the chart in a folder of exports. The editor numbers a second one.

    A folder that cannot be read has none. Whoever needs what is in it says so.
    """
    try:
        entries = _entries(folder)
    except MatchError:
        return []
    return sorted(
        path
        for path in entries
        if _is_chart(path)
        and path.name.casefold() != CHART_NAME
        and path.suffix.lower() in _EXPORT_SUFFIXES
    )


def _is_chart(path: Path) -> bool:
    name, chart = path.stem.casefold(), Path(CHART_NAME).stem
    return name == chart or name.startswith(f"{chart}-")


def _is_picture(path: Path) -> bool:
    kind, name = classify(path)
    return kind in (FileKind.RENDERED, FileKind.RAW) or name == "psd"


def is_untouched(folder: Path) -> bool:
    """Whether a folder is the one for exports with no preset, in any letter case."""
    return folder.name.casefold() == UNTOUCHED


def untouched_folder(exports: Path) -> Path:
    """The folder of what was exported with no preset, however its name is capitalised."""
    found = sorted(path for path in _entries(exports) if path.is_dir() and is_untouched(path))
    if len(found) > 1:
        raise MatchError(
            f"{found[0]} and {found[1]} are both for exports with no preset.",
            hint=f"Keep the right one, named {UNTOUCHED}.",
        )
    return found[0] if found else exports / UNTOUCHED


def preset_folders(exports: Path) -> list[Path]:
    """The folders of exports that were made with a preset."""
    return sorted(
        path
        for path in _entries(exports)
        if path.is_dir() and not is_untouched(path) and not path.name.startswith(".")
    )


def one_kind(photos: Sequence[Photo]) -> tuple[Camera, str]:
    """The camera and the recipe of all the photos. ``MatchError`` when there are two cameras."""
    first = photos[0].render
    for photo in photos:
        if photo.render.camera != first.camera:
            raise MatchError(
                f"{photos[0].name} is from a {first.camera} and {photo.name} from a "
                f"{photo.render.camera}. A LUT holds for one camera.",
                hint="Fit the LUTs of one camera at a time, from a folder with only its photos.",
            )
    return first.camera, first.recipe


def _said(moment: datetime) -> str:
    """A moment as the Presets page shows it: "20 Dec 2026 at 10:31:05". The text is kept and read
    later, so it always has the year."""
    return f"{moment.day} {moment:%b %Y} at {moment.timetz()}"


def check_same_photo(photo: Photo, export: Path) -> None:
    """Refuse an export whose EXIF names another camera or capture time than the render's."""
    facts, render = read_facts(export), photo.render
    if facts.make and facts.model and Camera(facts.make, facts.model) != render.camera:
        raise PairError(
            f"{photo.name}: the export is from a {facts.make} {facts.model}, and the RAW file from "
            f"a {render.camera}.",
            hint="Check that the export has the name of its own RAW file.",
        )
    if facts.taken and render.taken and facts.taken != render.taken:
        raise PairError(
            f"{photo.name}: the export was taken on {_said(facts.taken)}, and the RAW file on "
            f"{_said(render.taken)}, so they are two photos.",
            hint="Check that the export has the name of its own RAW file.",
        )


# --- a LUT and its record --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Seen:
    """A photo as a LUT's record names it."""

    name: str
    sha256: str
    taken: datetime | None

    @classmethod
    def of(cls, photo: Photo) -> Seen:
        return cls(photo.name, photo.render.sha256, photo.render.taken)


@dataclass(frozen=True, slots=True, eq=False)
class FittedLut:
    """The LUT of one preset, or of none, and what it holds for."""

    #: ``None`` for what was exported with no preset.
    preset: str | None
    lut: Lut
    camera: Camera
    recipe: str
    engine_version: str
    #: The photos it was fitted to, in the groups they were judged in.
    groups: tuple[tuple[Seen, ...], ...]
    #: Photos with an export that could not be used, by name.
    left_out: tuple[str, ...]
    #: The colours the photos showed, after their own changes.
    coverage: Coverage
    remarks: tuple[str, ...]
    #: Gives each photo its change before the LUT. ``None`` when the photos were too few for one,
    #: and then a photo goes to the LUT as it is.
    rule: Rule | None

    def check(self, render: Render) -> None:
        """Raise ``MatchError`` unless the LUT holds for this render."""
        if render.camera != self.camera:
            raise MatchError(
                f"{render.path.name} is from a {render.camera}, and this LUT is for a "
                f"{self.camera}.",
                hint="Every camera needs LUTs of its own. Fit them to its photos.",
            )
        if render.recipe != self.recipe:
            raise MatchError(
                f"{render.path.name} was rendered by the recipe {render.recipe}, and this "
                f"LUT is for {self.recipe}.",
                hint="Render the photo again, or fit the LUT again to renders of the new recipe.",
            )


def lut_name(preset: str | None, render: Render) -> str:
    """The file name of a LUT for this render: its preset, camera and recipe. So the LUT of one
    never replaces another's."""
    camera = f"{_plain(render.camera.make)}-{_plain(render.camera.model)}"
    return f"{preset or UNTOUCHED}.{camera}.{render.recipe}.cube"


def record_path(cube: Path) -> Path:
    """The file beside a LUT that says what it holds for."""
    return cube.with_name(f"{cube.name}.json")


def write_fitted(path: Path, fitted: FittedLut) -> None:
    """Write the ``.cube`` file and its record, which names the LUT's bytes.

    Both are on the disk before either takes its place. The record goes first: a run that is cut
    short between the two leaves a damaged LUT whose record says which one it is, and never a LUT
    that nobody can name.
    """
    record_file = record_path(path)
    # Another program reads only the table.
    note = (
        "This is not the whole preset. image-roll first changes the exposure and the contrast of "
        f"each photo, by the rule in {record_file.name}."
    )
    text = cube_text(fitted.lut, note="" if fitted.rule is None else note)
    with written_beside(path, text, failure=CubeError) as cube:
        record = json.dumps(_record_of(fitted, _sha256(cube)), indent=2, ensure_ascii=False)
        with written_beside(record_file, [record, "\n"]) as written:
            written.replace(record_file)
            cube.replace(path)


def _record_of(fitted: FittedLut, cube_sha256: str) -> dict[str, Any]:
    return {
        "format": _FORMAT,
        "preset": fitted.preset,
        "camera": {"make": fitted.camera.make, "model": fitted.camera.model},
        "recipe": fitted.recipe,
        "engine_version": fitted.engine_version,
        "cube_sha256": cube_sha256,
        "groups": [[_seen_out(each) for each in group] for group in fitted.groups],
        "left_out": list(fitted.left_out),
        "remarks": list(fitted.remarks),
        "own_change": None if fitted.rule is None else fitted.rule.to_json(),
        "colours_covered": round(fitted.coverage.share, 4),
        "covered": base64.b64encode(np.packbits(fitted.coverage.cells).tobytes()).decode(),
    }


def read_fitted(path: Path) -> FittedLut:
    """Read a LUT with its record. ``MatchError`` when the two do not belong together."""
    try:
        record: Any = json.loads(record_path(path).read_text(encoding="utf-8"))
    except OSError as error:
        raise MatchError(
            f"{record_path(path)} cannot be read: {error.strerror}. Without it nobody knows which "
            "camera and recipe the LUT is for.",
            hint=f"Keep the two files together. {_FIT_AGAIN}",
        ) from error
    except ValueError as error:
        raise MatchError(f"{record_path(path)} is damaged: {error}.", hint=_FIT_AGAIN) from error
    lut = read_cube(path)
    try:
        if record["format"] != _FORMAT:
            raise MatchError(
                f"{record_path(path)} was written by another version of image-roll, which used "
                "its LUTs in another way.",
                hint=_FIT_AGAIN,
            )
        if record["cube_sha256"] != _sha256(path):
            raise MatchError(
                f"{record_path(path)} was written for another file than {path.name}.",
                hint=_FIT_AGAIN,
            )
        if "own_change" not in record:
            raise MatchError(
                f"{record_path(path)} does not say how each photo is changed before the LUT.",
                hint=_FIT_AGAIN,
            )
        return FittedLut(
            record["preset"],
            lut,
            Camera(record["camera"]["make"], record["camera"]["model"]),
            record["recipe"],
            record["engine_version"],
            tuple(tuple(_seen_in(each) for each in group) for group in record["groups"]),
            tuple(record["left_out"]),
            Coverage.unpacked(base64.b64decode(record["covered"], validate=True)),
            tuple(record["remarks"]),
            None if record["own_change"] is None else Rule.from_json(record["own_change"]),
        )
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise MatchError(
            f"{record_path(path)} is damaged: {type(error).__name__} {error}.", hint=_FIT_AGAIN
        ) from error


# --- files and words -----------------------------------------------------------------------


def _entries(folder: Path) -> list[Path]:
    try:
        return list(folder.iterdir())
    except OSError as error:
        raise MatchError(
            f"{folder} cannot be read: {error.strerror}.", hint="Name a folder that is there."
        ) from error


def _sha256(path: Path) -> str:
    try:
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()
    except OSError as error:
        raise MatchError(
            f"{path} cannot be read: {error.strerror}.", hint="Check the file and try again."
        ) from error


def _seen_out(seen: Seen) -> dict[str, object]:
    return {
        "name": seen.name,
        "sha256": seen.sha256,
        "taken": seen.taken.isoformat() if seen.taken else None,
    }


def _seen_in(record: dict[str, Any]) -> Seen:
    taken = record["taken"]
    return Seen(record["name"], record["sha256"], datetime.fromisoformat(taken) if taken else None)


def _plain(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")


def _some(names: Sequence[str]) -> str:
    more = len(names) - _NAMES_SHOWN
    return ", ".join(names[:_NAMES_SHOWN]) + (f" and {more} more" if more > 0 else "")
