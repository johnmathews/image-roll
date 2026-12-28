"""The tags of a finished photo, written and read back by the real exiftool."""

from __future__ import annotations

import json
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageOps

from image_roll.catalogue.edit import Edit
from image_roll.catalogue.finished import Frozen, FrozenOriginal, PhotoState
from image_roll.catalogue.models import FileKind
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.finished import tags as tags_module
from image_roll.finished.make import photo_file
from image_roll.finished.tags import write_tags
from image_roll.render.errors import FileNotRenderedError, Why
from tests.finished.rolls import CROPPED, JPG_ONLY, closed, jpg
from tests.finished.test_make import make_all
from tests.render.stub import StubExiftool

#: The tags that Immich 3.4 looks for a capture time in, the first that a file has first
#: (``server/src/services/metadata.service.ts``, lines 44 to 57).
IMMICH_DATES = (
    *("SubSecDateTimeOriginal", "SubSecCreateDate", "DateTimeOriginal", "CreationDate"),
    *("CreateDate", "MediaCreateDate", "DateTimeCreated", "GPSDateTime", "DateTimeUTC"),
    *("SonyDateTime2", "SourceImageCreateTime"),
)
TAKEN = datetime(2026, 12, 1, 23, 30, 15, 250000)
FROZEN = Frozen(Edit(), "1" * 64, (FrozenOriginal("1" * 64, "A.JPG", FileKind.RENDERED),))
#: What a camera writes, most of it.
CAMERA = {
    "ExifIFD:DateTimeOriginal": "2026:12:01 23:30:15",
    "ExifIFD:SubSecTimeOriginal": "25",
    "ExifIFD:OffsetTimeOriginal": "+05:30",
    "ExifIFD:CreateDate": "2026:12:01 23:30:16",
    "IFD0:ModifyDate": "2026:12:02 09:00:00",
    "IFD0:Make": "Demo",
    "IFD0:Model": "Demo Camera",
    "ExifIFD:LensModel": "Demo 23mm F2",
    "ExifIFD:ExposureTime": "1/250",
    "ExifIFD:FNumber": "2.8",
    "ExifIFD:ISO": "400",
    "ExifIFD:FocalLength": "23",
    "ExifIFD:FocalLengthIn35mmFormat": "35",
    "GPS:GPSLatitude": "52.5",
    "GPS:GPSLatitudeRef": "N",
    "GPS:GPSLongitude": "4.25",
    "GPS:GPSLongitudeRef": "W",
    "GPS:GPSDateStamp": "2026:12:01",
    "GPS:GPSTimeStamp": "18:00:15",
}


@pytest.fixture
def real() -> str:
    found = shutil.which("exiftool")
    assert found is not None
    return found


def written(folder: Path, given: Mapping[str, str], *more: str) -> Path:
    path = folder / "original.jpg"
    path.write_bytes(jpg("original", (90, 60)))
    told = [f"-{tag}={value}" for tag, value in given.items()]
    subprocess.run(
        ["exiftool", "-q", "-overwrite_original", *told, *more, str(path)], check=True, timeout=60
    )
    return path


def read(path: Path) -> dict[str, Any]:
    said = subprocess.run(
        ["exiftool", "-json", "-n", str(path)], capture_output=True, check=True, timeout=60
    )
    found: dict[str, Any] = json.loads(said.stdout)[0]
    return found


def finished_from(exiftool: str, original: Path, frozen: Frozen = FROZEN) -> Path:
    photo = original.with_name("photo.jpg")
    photo.write_bytes(jpg("photo", (60, 90)))
    before = original.read_bytes()
    write_tags(exiftool, photo, original, frozen, (60, 90))
    assert original.read_bytes() == before
    return photo


def seen_by_immich(tags: Mapping[str, Any]) -> tuple[str, Any] | None:
    return next(((name, tags[name]) for name in IMMICH_DATES if name in tags), None)


# --- when -------------------------------------------------------------------------------------


@pytest.mark.requires_exiftool
@pytest.mark.parametrize(
    "given",
    [
        pytest.param(CAMERA, id="all of it"),
        pytest.param(
            {name: CAMERA[name] for name in CAMERA if "SubSec" not in name and "Offs" not in name},
            id="no second's part and no zone",
        ),
        pytest.param({"ExifIFD:CreateDate": "2026:12:01 23:30:16"}, id="digitized alone"),
        pytest.param(
            {"XMP-exif:DateTimeOriginal": "2026:12:01 23:30:15.25+05:30"}, id="only in its XMP"
        ),
    ],
)
def test_immich_reads_the_time_that_it_reads_in_the_original(
    tmp_path: Path, real: str, given: Mapping[str, str]
) -> None:
    """In Immich's own order of tags. Another day would put the stack elsewhere in the timeline."""
    original = written(tmp_path, given)
    frozen = FROZEN
    if "XMP-exif:DateTimeOriginal" in given:
        # As ingest reads it.
        frozen = replace(FROZEN, capture_time=TAKEN, utc_offset=330)
    wanted, ours = (
        seen_by_immich(read(path)) for path in (original, finished_from(real, original, frozen))
    )
    assert wanted is not None and ours is not None
    assert ours[1] == wanted[1]


@pytest.mark.requires_exiftool
def test_the_zone_is_the_originals_or_the_catalogues_and_never_a_guess(
    tmp_path: Path, real: str
) -> None:
    known = replace(FROZEN, utc_offset=-210)
    original = written(tmp_path, CAMERA)
    assert read(finished_from(real, original, known))["OffsetTimeOriginal"] == "+05:30"
    without = written(tmp_path, {**CAMERA, "ExifIFD:OffsetTimeOriginal": ""})
    assert read(finished_from(real, without, known))["OffsetTimeOriginal"] == "-03:30"
    nobody_knows = read(finished_from(real, without))
    assert not {name for name in nobody_knows if name.startswith("OffsetTime")}


@pytest.mark.requires_exiftool
def test_a_photo_without_any_time_gets_the_catalogues(tmp_path: Path, real: str) -> None:
    original = written(tmp_path, {"IFD0:Make": "Demo"})
    frozen = replace(FROZEN, capture_time=TAKEN, utc_offset=60)
    tags = read(finished_from(real, original, frozen))
    assert tags["SubSecDateTimeOriginal"] == "2026:12:01 23:30:15.25+01:00"
    whole_second = replace(frozen, capture_time=TAKEN.replace(microsecond=0), utc_offset=None)
    assert seen_by_immich(read(finished_from(real, original, whole_second))) == (
        "DateTimeOriginal",
        "2026:12:01 23:30:15",
    )
    assert seen_by_immich(read(finished_from(real, original))) is None


# --- what else ---------------------------------------------------------------------------------


@pytest.mark.requires_exiftool
def test_the_camera_the_lens_the_exposure_the_place_and_the_stars_are_there(
    tmp_path: Path, real: str
) -> None:
    original = written(tmp_path, CAMERA, "-Rating=1")
    tags = read(finished_from(real, original, replace(FROZEN, rating=4)))
    wanted = {
        "Make": "Demo",
        "Model": "Demo Camera",
        "LensModel": "Demo 23mm F2",
        "ExposureTime": 0.004,
        "FNumber": 2.8,
        "ISO": 400,
        "FocalLength": 23,
        "FocalLengthIn35mmFormat": 35,
        "GPSLatitude": 52.5,
        "GPSLongitude": -4.25,
        "GPSDateTime": "2026:12:01 18:00:15Z",
        "Rating": 4,
        "Orientation": 1,
        "ExifImageWidth": 60,
        "ExifImageHeight": 90,
    }
    assert {name: tags.get(name) for name in wanted} == wanted


@pytest.mark.requires_exiftool
def test_a_photo_without_stars_does_not_take_the_originals(tmp_path: Path, real: str) -> None:
    original = written(tmp_path, CAMERA, "-Rating=1")
    assert "Rating" not in read(finished_from(real, original))


@pytest.mark.requires_exiftool
def test_nothing_that_turns_it_shows_another_picture_or_links_it_is_copied(
    tmp_path: Path, real: str
) -> None:
    thumbnail = tmp_path / "thumbnail.jpg"
    thumbnail.write_bytes(jpg("thumbnail", (16, 12)))
    original = written(
        tmp_path,
        {
            **CAMERA,
            "IFD0:Orientation#": "6",
            "XMP-tiff:Orientation#": "6",
            "ThumbnailImage<": str(thumbnail),
            "XMP-GCamera:BurstID": "a-burst",
            "XMP-iptcExt:DigitalImageGUID": "a-photo",
            "IFD0:ImageDescription": "from the camera",
        },
    )
    tags = read(finished_from(real, original))
    assert tags["Orientation"] == 1
    # Immich makes stacks and Live Photos of names in the camera's notes.
    kept_out = ("Thumbnail", "Preview", "Burst", "GUID", "UniqueID", "ContentId", "MakerNote")
    assert [name for name in tags if any(part in name for part in kept_out)] == []


@pytest.mark.requires_exiftool
def test_the_colour_profile_stays(tmp_path: Path, real: str) -> None:
    from image_roll.lut.colour import is_srgb, srgb_profile

    original, photo = written(tmp_path, CAMERA), tmp_path / "photo.jpg"
    Image.new("RGB", (60, 90)).save(photo, icc_profile=srgb_profile())
    write_tags(real, photo, original, FROZEN, (60, 90))
    with Image.open(photo) as image:
        assert is_srgb(image.info["icc_profile"])


@pytest.mark.requires_exiftool
def test_a_whole_run_leaves_a_photo_with_its_tags(
    settings: Settings, catalogue: Catalogue, tmp_path: Path, real: str
) -> None:
    content = written(tmp_path, {**CAMERA, "IFD0:Orientation#": "6"}).read_bytes()
    _, photos = closed(
        settings, catalogue, {JPG_ONLY: CROPPED}, contents={JPG_ONLY + ".JPG": content}
    )
    make_all(replace(settings, exiftool=real))
    photo = catalogue.finished_photo(photos[JPG_ONLY].id)
    assert photo.state is PhotoState.MADE
    path = photo_file(settings, photo.id)
    tags = read(path)
    assert tags["SubSecDateTimeOriginal"] == "2026:12:01 23:30:15.25+05:30"
    with Image.open(path) as image:
        # The camera held on its side: 90 by 60 in the file is 60 by 90 to look at.
        assert (image.size, tags["Orientation"]) == ((30, 45), 1)


@pytest.mark.requires_exiftool
def test_a_photo_that_was_turned_opens_upright_and_is_not_turned_twice(
    settings: Settings, catalogue: Catalogue, tmp_path: Path, real: str
) -> None:
    """A viewer that goes by the orientation, as Immich does, shows what the Edit view showed."""
    original = written(tmp_path, {**CAMERA, "IFD0:Orientation#": "6"})
    _, photos = closed(
        settings,
        catalogue,
        {JPG_ONLY: Edit(turn=1)},
        contents={JPG_ONLY + ".JPG": original.read_bytes()},
    )
    make_all(replace(settings, exiftool=real))
    path = photo_file(settings, photos[JPG_ONLY].id)
    tags = read(path)

    assert (tags["Orientation"], tags["ExifImageWidth"], tags["ExifImageHeight"]) == (1, 90, 60)
    with Image.open(path) as image, Image.open(original) as before:
        opened, upright = ImageOps.exif_transpose(image), ImageOps.exif_transpose(before)
        assert (upright.size, opened.size) == ((60, 90), (90, 60))
        wanted = np.rot90(np.asarray(upright).astype(int), -1)
        assert np.abs(np.asarray(opened) - wanted).mean() < 2


@pytest.mark.requires_exiftool
def test_exiftools_own_leftover_does_not_stop_the_next_run(
    settings: Settings, catalogue: Catalogue, real: str
) -> None:
    """exiftool refuses to write a file beside which a killed exiftool left its copy."""
    _, photos = closed(settings, catalogue, {JPG_ONLY: CROPPED})
    path = photo_file(settings, photos[JPG_ONLY].id)
    path.parent.mkdir()
    path.with_name(f".{path.stem}.part.jpg_exiftool_tmp").touch()
    make_all(replace(settings, exiftool=real))
    assert catalogue.finished_photo(photos[JPG_ONLY].id).state is PhotoState.MADE
    assert [each.name for each in path.parent.iterdir()] == [path.name]


# --- when it fails -----------------------------------------------------------------------------


def test_one_that_refuses_is_told_in_its_own_words(tmp_path: Path) -> None:
    from tests.render.stub import make_stub_exiftool

    refusing: StubExiftool = make_stub_exiftool(tmp_path / "refusing")
    refusing.goes("refuses")
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"photo")
    with pytest.raises(FileNotRenderedError, match="tags: Error: Can't write this") as raised:
        write_tags(str(refusing.program), photo, photo, FROZEN, (1, 1))
    assert raised.value.why is Why.UNKNOWN


def test_one_that_never_answers_or_never_starts_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow, photo = tmp_path / "slow", tmp_path / "photo.jpg"
    slow.write_text("#!/bin/sh\nexec sleep 60\n")
    slow.chmod(0o755)
    monkeypatch.setattr(tags_module, "_TIME_LIMIT_SECONDS", 0.2)
    with pytest.raises(FileNotRenderedError, match="gave no answer in"):
        write_tags(str(slow), photo, photo, FROZEN, (1, 1))
    with pytest.raises(FileNotRenderedError, match="does not start") as raised:
        write_tags("/nowhere/exiftool", photo, photo, FROZEN, (1, 1))
    assert raised.value.why is Why.PROGRAM


@pytest.mark.parametrize("code", [126, 127])
def test_a_helper_that_can_not_start_exiftool_is_told_as_such(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    """On Linux ``setpriv`` starts exiftool, so a missing one is an exit code and no OSError."""
    helper, photo = tmp_path / "helper", tmp_path / "photo.jpg"
    helper.write_text(f"#!/bin/sh\necho 'helper: failed to execute' >&2\nexit {code}\n")
    helper.chmod(0o755)
    monkeypatch.setattr(tags_module, "dies_with_us", lambda: [str(helper)])
    with pytest.raises(FileNotRenderedError, match="does not start: helper: failed") as raised:
        write_tags("/nowhere/exiftool", photo, photo, FROZEN, (1, 1))
    assert raised.value.why is Why.PROGRAM
