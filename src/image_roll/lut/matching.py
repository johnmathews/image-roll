"""The matching LUT: the one that turns our rendering of a camera's RAW files into the editor's.

It holds for one camera, by make and model, and for one recipe. Both are recorded in a file
beside the ``.cube`` file, with the photos it was fitted to and the photos it was not, so a
report can only judge it on photos it has never seen.

The render of a RAW file is found by the file's SHA-256 and the recipe, as the render stage
names it. The editor's export has the RAW file's name. ``docs/matching.md`` §2.
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from image_roll.catalogue.formats import classify
from image_roll.catalogue.models import FileKind
from image_roll.lut.cube import Lut, read_cube, write_cube
from image_roll.lut.errors import LutError, MatchError, PairError
from image_roll.lut.files import write_whole
from image_roll.lut.fit import Coverage, Evidence, disagreement, fit_lut, gather
from image_roll.lut.pair import Alignment, Picture, align, reduce_picture
from image_roll.lut.tiff import read_facts, read_rgb16
from image_roll.lut.words import direction

#: The folder of what was exported with no preset. Every other folder is named for its preset.
UNTOUCHED = "no-preset"
#: The chart's file name. The editor keeps it, so it is the same in every folder of exports.
CHART_NAME = "image-roll-chart.tif"

#: The share of the photos kept out of the fit, at least.
HELD_OUT_SHARE = 1 / 3
_FEWEST_PHOTOS = 3
#: The typical difference (CIEDE2000) from the other photos above which a photo is named. Eight
#: photos of different scenes were at 1.1 to 3.4, and two that were exposed otherwise at 9 and 18.
_ODD_PHOTO = 4.0

_FORMAT = 1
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
            f"{path} does not say which camera took the photo, and a matching LUT belongs to one.",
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
                f"{other.name} and {path.name} are the same photo under two names, so the LUT "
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
            f"{recipe}. A matching LUT holds for one recipe.",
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

    That is every TIFF but the chart that has no photo's name, and a file of another kind that
    has the name of a photo without a TIFF. An export that was renamed, or exported in another
    format, is among them.
    """
    files = [
        path
        for path in sorted(_entries(folder))
        if not path.name.startswith(".")
        and path.name.casefold() != CHART_NAME
        and not path.is_dir()
    ]
    tiffs = {path.stem.casefold() for path in files if path.suffix.lower() in _EXPORT_SUFFIXES}
    known = {name.casefold() for name in names}
    return [
        path
        for path in files
        if (
            path.stem.casefold() not in known
            if path.suffix.lower() in _EXPORT_SUFFIXES
            else path.stem.casefold() in known - tiffs
        )
    ]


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


def choose_held_out(photos: Sequence[Photo], with_preset: Collection[str]) -> list[Photo]:
    """The photos kept out of the fit, by a rule that looks at no picture and no result.

    First every photo that was exported with a preset too, for the presets are judged on those.
    Then, until a third is reached, the photos whose RAW file has the lowest SHA-256: an order
    that nobody chooses and that is the same on every run.
    """
    wanted = math.ceil(len(photos) * HELD_OUT_SHARE)
    held = [photo for photo in photos if photo.name in with_preset]
    others = [photo for photo in photos if photo.name not in with_preset]
    others.sort(key=lambda photo: photo.render.sha256)
    return held + others[: max(0, wanted - len(held))]


@dataclass(frozen=True, slots=True)
class Seen:
    """A photo as the LUT's record names it."""

    name: str
    sha256: str
    taken: datetime | None
    #: For a photo of the fit, how far it is off (CIEDE2000) from what the others say of the
    #: same colours.
    off: float | None = None
    #: Whether it had an export with a preset at the time of the fit, so a report can tell when
    #: that export is gone.
    with_preset: bool = False


@dataclass(frozen=True, slots=True, eq=False)
class MatchingLut:
    """A fitted LUT, and what it holds for."""

    lut: Lut
    camera: Camera
    recipe: str
    engine_version: str
    fitted: tuple[Seen, ...]
    held_out: tuple[Seen, ...]
    coverage: Coverage

    def check(self, render: Render) -> None:
        """Raise ``MatchError`` unless the LUT holds for this render."""
        if render.camera != self.camera:
            raise MatchError(
                f"{render.path.name} is from a {render.camera}, and this matching LUT is for a "
                f"{self.camera}.",
                hint="Every camera needs a matching LUT of its own. Fit one to its photos.",
            )
        if render.recipe != self.recipe:
            raise MatchError(
                f"{render.path.name} was rendered by the recipe {render.recipe}, and this "
                f"matching LUT is for {self.recipe}.",
                hint="Render the photo again, or fit the LUT again to renders of the new recipe.",
            )


def matching_name(render: Render) -> str:
    """The file name of the matching LUT for this render: its camera and its recipe. So the LUT
    of one never replaces another's."""
    return _file_name(render.camera, render.recipe)


def _file_name(camera: Camera, recipe: str) -> str:
    return f"{_plain(camera.make)}-{_plain(camera.model)}.{recipe}.cube"


def record_path(cube: Path) -> Path:
    """The file beside a matching LUT that says what it holds for."""
    return cube.with_name(f"{cube.name}.json")


def write_matching(folder: Path, match: MatchingLut) -> Path:
    """Write the ``.cube`` file and its record. The record goes last and names the LUT's bytes,
    so a run that was cut short leaves nothing that is taken for a whole one."""
    path = folder / _file_name(match.camera, match.recipe)
    record_path(path).unlink(missing_ok=True)
    write_cube(path, match.lut)
    record = {
        "format": _FORMAT,
        "camera": {"make": match.camera.make, "model": match.camera.model},
        "recipe": match.recipe,
        "engine_version": match.engine_version,
        "cube_sha256": _sha256(path),
        "fitted": [_seen_out(each) for each in match.fitted],
        "held_out": [_seen_out(each) for each in match.held_out],
        "colours_covered": round(match.coverage.share, 4),
        "covered": base64.b64encode(np.packbits(match.coverage.cells).tobytes()).decode(),
    }
    write_whole(record_path(path), [json.dumps(record, indent=2, ensure_ascii=False), "\n"])
    return path


def read_matching(path: Path) -> MatchingLut:
    """Read a matching LUT with its record. ``MatchError`` when the two do not belong together."""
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
        if record["format"] != _FORMAT or record["cube_sha256"] != _sha256(path):
            raise MatchError(
                f"{record_path(path)} was written for another file than {path.name}, or by "
                "another version of image-roll.",
                hint=_FIT_AGAIN,
            )
        return MatchingLut(
            lut,
            Camera(record["camera"]["make"], record["camera"]["model"]),
            record["recipe"],
            record["engine_version"],
            tuple(_seen_in(each) for each in record["fitted"]),
            tuple(_seen_in(each) for each in record["held_out"]),
            Coverage.unpacked(base64.b64decode(record["covered"], validate=True)),
        )
    except (KeyError, TypeError, ValueError) as error:
        raise MatchError(
            f"{record_path(path)} is damaged: {type(error).__name__} {error}.", hint=_FIT_AGAIN
        ) from error


# --- the fit -------------------------------------------------------------------------------


def read_pair(photo: Photo, export: Path) -> tuple[Picture, Picture, Alignment]:
    """A photo's render and export, reduced one after the other, and how they lie."""
    check_same_photo(photo, export)
    first = reduce_picture(read_rgb16(photo.render.path), clipping=True)
    second = reduce_picture(read_rgb16(export), clipping=True, step=first.step)
    return first, second, align(first, second, photo.name)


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
            f"{photo.name}: the export was taken at {facts.taken}, and the RAW file at "
            f"{render.taken}, so they are two photos.",
            hint="Check that the export has the name of its own RAW file.",
        )


@dataclass(frozen=True, slots=True)
class Fitted:
    """What a fit gave: the LUT, the pairs it could not use, and what is worth saying."""

    match: MatchingLut
    refused: tuple[LutError, ...]
    notes: tuple[str, ...]
    #: Files among the exports that could be a photo's and match none.
    problems: tuple[str, ...] = ()


def fit_matching(
    photos: Sequence[Photo],
    exports: Path,
    *,
    with_preset: Collection[str] | None = None,
    say: Callable[[str], None] = lambda text: None,
) -> Fitted:
    """Fit the LUT to all photos but those held out, whose pictures are not even opened.

    ``with_preset`` names the photos that were exported with a preset too. Left out, they are
    looked up in ``exports``.
    """
    camera, recipe = _one_kind(photos)
    names = [photo.name for photo in photos]
    folder = untouched_folder(exports)
    untouched = find_exports(folder, names)
    strays = [path.name for path in find_strays(folder, names)]
    missing = [name for name in names if name not in untouched]
    if missing:
        beside = f" It holds {_some(strays)}, of no known photo." if strays else ""
        raise MatchError(
            f"{folder} holds no export of {_some(missing)}.{beside}",
            hint="Export every photo with no preset, as docs/presets.md §2 says. Or take the RAW "
            "file out of its folder.",
        )
    if len(photos) < _FEWEST_PHOTOS:
        raise MatchError(
            f"{len(photos)} photos are too few: a LUT needs {_FEWEST_PHOTOS} at the least, and "
            "about 15 to be of use.",
            hint="Add photos that differ from one another as much as possible.",
        )
    problems = [f"{path}: it is in no preset's folder." for path in find_strays(exports, ())]
    if with_preset is None:
        with_preset = set()
        for folder in preset_folders(exports):
            with_preset |= find_exports(folder, names).keys()
            problems += [
                f"{path}: no RAW file has its name. A photo exported with a preset is held out "
                "only when its export has the photo's name."
                for path in find_strays(folder, names)
            ]
    held = choose_held_out(photos, with_preset)
    used = [photo for photo in photos if photo not in held]
    if not used:
        raise MatchError(
            "Every photo was exported with a preset too, so none is left to fit the LUT to.",
            hint="Export about 10 more photos with no preset only.",
        )
    say(f"Held out of the fit: {', '.join(sorted(photo.name for photo in held))}.")

    evidence: list[Evidence] = []
    taken: list[Photo] = []
    refused: list[LutError] = []
    for photo in used:
        try:
            first, second, alignment = read_pair(photo, untouched[photo.name])
            evidence.append(gather(first, second, alignment, photo.name))
        except LutError as error:
            refused.append(error)
            continue
        taken.append(photo)
        say(
            f"{photo.name}: moved by up to {alignment.largest:.1f} pixels. Left out "
            f"{evidence[-1].left_out_edges:.0%} near edges and "
            f"{evidence[-1].left_out_clipped:.0%} clipped."
        )
    if not evidence:
        raise MatchError(
            "None of the photos could be used: " + " ".join(str(error) for error in refused),
            hint="Export them again as docs/presets.md §2 says.",
        )
    lut = fit_lut(evidence, title=f"{camera} to the editor's rendering")

    notes = [f"{name} in {UNTOUCHED} matches no RAW file, and was not used." for name in strays]
    fitted = []
    for photo, off in zip(taken, disagreement(evidence), strict=True):
        typical = None if off is None else round(float(off[0]), 2)
        fitted.append(Seen(photo.name, photo.render.sha256, photo.render.taken, typical))
        if off is not None and off[0] > _ODD_PHOTO:
            notes.append(
                f"{photo.name} does not agree with the other photos: where they show the same "
                f"colours it is off by {off[0]:.1f} (dE00), and image-roll is "
                f"{direction(off[1:], np.zeros(3))} in it. The two programs may have read its "
                "exposure differently, as after exposure compensation or with a camera's "
                "dynamic-range mode. No LUT can follow both. Look at it, and take its RAW file "
                "out and fit again if so."
            )
    match = MatchingLut(
        lut,
        camera,
        recipe,
        photos[0].render.engine_version,
        tuple(fitted),
        tuple(
            Seen(
                each.name,
                each.render.sha256,
                each.render.taken,
                with_preset=each.name in with_preset,
            )
            for each in held
        ),
        Coverage.of(evidence),
    )
    return Fitted(match, tuple(refused), tuple(notes), tuple(problems))


def _one_kind(photos: Sequence[Photo]) -> tuple[Camera, str]:
    first = photos[0].render
    for photo in photos:
        if photo.render.camera != first.camera:
            raise MatchError(
                f"{photos[0].name} is from a {first.camera} and {photo.name} from a "
                f"{photo.render.camera}. A matching LUT holds for one camera.",
                hint="Fit one LUT per camera, each from a folder with only its photos.",
            )
    return first.camera, first.recipe


def near_in_time(photo: Seen, others: Iterable[Seen], limit: timedelta) -> Seen | None:
    """The first of ``others`` taken within ``limit`` of the photo: most likely the same scene."""
    for other in others:
        if photo.taken and other.taken and abs(photo.taken - other.taken) <= limit:
            return other
    return None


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
    record: dict[str, object] = {
        "name": seen.name,
        "sha256": seen.sha256,
        "taken": seen.taken.isoformat() if seen.taken else None,
    }
    if seen.off is not None:
        record["off"] = seen.off
    if seen.with_preset:
        record["with_preset"] = True
    return record


def _seen_in(record: dict[str, Any]) -> Seen:
    taken = record["taken"]
    return Seen(
        record["name"],
        record["sha256"],
        datetime.fromisoformat(taken) if taken else None,
        record.get("off"),
        record.get("with_preset", False),
    )


def _plain(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")


def _some(names: Sequence[str]) -> str:
    more = len(names) - _NAMES_SHOWN
    return ", ".join(names[:_NAMES_SHOWN]) + (f" and {more} more" if more > 0 else "")
