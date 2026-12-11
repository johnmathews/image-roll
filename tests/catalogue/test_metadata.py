from __future__ import annotations

import json
import os
import shutil
import stat
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from image_roll.catalogue.metadata import (
    MINIMUM_EXIFTOOL_VERSION,
    ExiftoolReader,
    MetadataReader,
    metadata_from_tags,
)
from image_roll.catalogue.models import FileMetadata
from image_roll.config import ENV_EXIFTOOL
from image_roll.errors import ImageRollError
from tests.support.rolls import (
    CAMERA_MAKE,
    CAMERA_MODEL,
    IMAGE_SIZE,
    LIVE_PHOTO_ID,
    FakeMetadataReader,
    make_card,
    write_heic,
    write_jpeg,
)

TINY_MOV = Path(__file__).parent.parent / "fixtures" / "tiny.mov"

# --- exiftool output captured from exiftool 13.55 with the reader's own arguments --------
# Each dict is one JSON object exactly as the binary printed it, minus "SourceFile".

#: A Pillow JPEG with sub-seconds, an offset and exposure tags.
JPEG_TAGS: dict[str, Any] = {
    "Composite:SubSecDateTimeOriginal": "2026:12:11 10:00:00.25+01:00",
    "ExifIFD:DateTimeOriginal": "2026:12:11 10:00:00",
    "ExifIFD:OffsetTimeOriginal": "+01:00",
    "IFD0:Make": "ExampleCam",
    "IFD0:Model": "EC-1",
    "Composite:ImageSize": "96x64",
    "File:ImageWidth": 96,
    "File:ImageHeight": 64,
    "ExifIFD:LensModel": "23mm F2",
    "ExifIFD:ISO": 400,
    "ExifIFD:ExposureTime": 0.004,
    "ExifIFD:FNumber": 2.8,
    "ExifIFD:FocalLength": 23,
    "IFD0:Orientation": 6,
}

#: A JPEG with ``DateTimeOriginal`` only: exiftool builds no composite time for it.
JPEG_BARE_TAGS: dict[str, Any] = {
    "ExifIFD:DateTimeOriginal": "2026:12:11 10:00:00",
    "IFD0:Make": "ExampleCam",
    "IFD0:Model": "EC-1",
    "Composite:ImageSize": "96x64",
    "File:ImageWidth": 96,
    "File:ImageHeight": 64,
}

#: A JPEG with an offset and no sub-seconds.
JPEG_OFFSET_TAGS: dict[str, Any] = {
    "Composite:SubSecDateTimeOriginal": "2026:12:11 10:00:00-05:30",
    "ExifIFD:DateTimeOriginal": "2026:12:11 10:00:00",
    "ExifIFD:OffsetTimeOriginal": "-05:30",
    "IFD0:Make": "ExampleCam",
    "IFD0:Model": "EC-1",
    "Composite:ImageSize": "96x64",
    "File:ImageWidth": 96,
    "File:ImageHeight": 64,
}

#: A JPEG whose clock was never set.
JPEG_ZERO_DATE_TAGS: dict[str, Any] = {
    "ExifIFD:DateTimeOriginal": "0000:00:00 00:00:00",
    "IFD0:Make": "ExampleCam",
    "IFD0:Model": "EC-1",
    "Composite:ImageSize": "96x64",
    "File:ImageWidth": 96,
    "File:ImageHeight": 64,
}

#: A JPEG whose make and model are digits: exiftool prints them as JSON numbers.
JPEG_NUMERIC_NAMES_TAGS: dict[str, Any] = {
    "IFD0:Make": 1,
    "IFD0:Model": 5300,
    "Composite:ImageSize": "96x64",
    "File:ImageWidth": 96,
    "File:ImageHeight": 64,
}

#: A pillow-heif HEIC.
HEIC_TAGS: dict[str, Any] = {
    "Composite:SubSecDateTimeOriginal": "2026:12:11 10:20:00+01:00",
    "ExifIFD:DateTimeOriginal": "2026:12:11 10:20:00",
    "ExifIFD:OffsetTimeOriginal": "+01:00",
    "IFD0:Make": "ExamplePhone",
    "IFD0:Model": "EP-2",
    "Composite:ImageSize": "96x64",
    "File:ImageWidth": 96,
    "File:ImageHeight": 64,
}

#: ``tests/fixtures/tiny.mov``: an ffmpeg MOV with the phone-style ``Keys`` tags added.
MOV_TAGS: dict[str, Any] = {
    "Keys:CreationDate": "2026:12:11 10:25:00+01:00",
    "QuickTime:CreateDate": "2026:12:11 09:25:00",
    "Keys:Make": "ExamplePhone",
    "Keys:Model": "EP-2",
    "Composite:ImageSize": "32x24",
    "Track1:ImageWidth": 32,
    "Track1:ImageHeight": 24,
    "QuickTime:Duration": 0.5,
    "Track1:CompressorID": "avc1",
    "Keys:ContentIdentifier": "1F2E3D4C-AAAA-BBBB-CCCC-0123456789AB",
    "Composite:Rotation": 0,
    "Track1:VideoFrameRate": 10,
}

#: An ffmpeg MOV as written: no ``Keys`` tags, so only the header's ``CreateDate``.
MOV_PLAIN_TAGS: dict[str, Any] = {
    "QuickTime:CreateDate": "2026:12:11 13:03:09",
    "Composite:ImageSize": "32x24",
    "Track1:ImageWidth": 32,
    "Track1:ImageHeight": 24,
    "QuickTime:Duration": 0.5,
    "Track1:CompressorID": "avc1",
    "Composite:Rotation": 0,
    "Track1:VideoFrameRate": 10,
}


# --- Mapping exiftool tags to FileMetadata (no binary needed) ---------------------------


def test_a_jpeg_maps_to_capture_time_camera_and_dimensions() -> None:
    metadata = metadata_from_tags(JPEG_TAGS)

    assert metadata == FileMetadata(
        capture_time=datetime(2026, 12, 11, 10, 0, 0, 250_000),
        utc_offset_minutes=60,
        make="ExampleCam",
        model="EC-1",
        width=96,
        height=64,
    )
    assert metadata.extra == {
        "capture_time_source": "Composite:SubSecDateTimeOriginal",
        "LensModel": "23mm F2",
        "ISO": 400,
        "ExposureTime": 0.004,
        "FNumber": 2.8,
        "FocalLength": 23,
        "Orientation": 6,
    }


def test_capture_time_is_naive_local_time() -> None:
    capture_time = metadata_from_tags(JPEG_TAGS).capture_time

    assert capture_time is not None
    assert capture_time.tzinfo is None


def test_a_jpeg_with_only_date_time_original_has_no_offset() -> None:
    metadata = metadata_from_tags(JPEG_BARE_TAGS)

    assert metadata.capture_time == datetime(2026, 12, 11, 10, 0, 0)
    assert metadata.utc_offset_minutes is None
    assert metadata.extra == {"capture_time_source": "ExifIFD:DateTimeOriginal"}


def test_a_negative_offset_is_read_in_minutes() -> None:
    metadata = metadata_from_tags(JPEG_OFFSET_TAGS)

    assert metadata.capture_time == datetime(2026, 12, 11, 10, 0, 0)
    assert metadata.utc_offset_minutes == -330


def test_offset_time_original_supplies_the_offset_when_the_timestamp_has_none() -> None:
    tags = {key: value for key, value in JPEG_OFFSET_TAGS.items() if "SubSec" not in key}

    assert metadata_from_tags(tags).utc_offset_minutes == -330


def test_a_zero_date_is_no_capture_time() -> None:
    metadata = metadata_from_tags(JPEG_ZERO_DATE_TAGS)

    assert metadata.capture_time is None
    assert metadata.make == "ExampleCam"
    assert "capture_time_source" not in metadata.extra


def test_numeric_make_and_model_become_strings() -> None:
    metadata = metadata_from_tags(JPEG_NUMERIC_NAMES_TAGS)

    assert (metadata.make, metadata.model) == ("1", "5300")


def test_a_heic_maps_like_a_jpeg() -> None:
    assert metadata_from_tags(HEIC_TAGS) == FileMetadata(
        capture_time=datetime(2026, 12, 11, 10, 20, 0),
        utc_offset_minutes=60,
        make="ExamplePhone",
        model="EP-2",
        width=96,
        height=64,
    )


def test_a_video_maps_to_duration_codec_and_content_identifier() -> None:
    metadata = metadata_from_tags(MOV_TAGS)

    assert metadata == FileMetadata(
        capture_time=datetime(2026, 12, 11, 10, 25, 0),
        utc_offset_minutes=60,
        make="ExamplePhone",
        model="EP-2",
        width=32,
        height=24,
        duration_seconds=0.5,
        codec="avc1",
        content_identifier=LIVE_PHOTO_ID,
    )
    assert metadata.extra == {
        "capture_time_source": "Keys:CreationDate",
        "Rotation": 0,
        "VideoFrameRate": 10,
    }


def test_quicktime_create_date_is_kept_as_written_with_no_offset() -> None:
    """The header date may be UTC or local. Nothing in the file says which."""
    metadata = metadata_from_tags(MOV_PLAIN_TAGS)

    assert metadata.capture_time == datetime(2026, 12, 11, 13, 3, 9)
    assert metadata.utc_offset_minutes is None
    assert metadata.extra["capture_time_source"] == "QuickTime:CreateDate"
    assert (metadata.make, metadata.model, metadata.content_identifier) == (None, None, None)


def test_no_tags_give_empty_metadata() -> None:
    """exiftool prints only ``SourceFile`` for a file it cannot parse."""
    metadata = metadata_from_tags({"SourceFile": "DCIM/100MEDIA/IMG_0001.RAF"})

    assert metadata == FileMetadata()
    assert metadata.extra == {}


# The tags below were not captured from a file. exiftool cannot write maker notes into a
# file that has none, and no real camera RAW or Live Photo is in the repository (F10).
# The names come from exiftool 13.55's tag tables.


def test_a_live_photo_still_carries_its_content_identifier_in_the_maker_notes() -> None:
    tags = {**HEIC_TAGS, "Apple:ContentIdentifier": LIVE_PHOTO_ID, "Apple:BurstUUID": "B-1"}

    metadata = metadata_from_tags(tags)

    assert metadata.content_identifier == LIVE_PHOTO_ID
    assert metadata.extra["BurstUUID"] == "B-1"


def test_the_older_tag_name_for_the_content_identifier_is_accepted() -> None:
    assert metadata_from_tags({"Apple:MediaGroupUUID": "OLD-1"}).content_identifier == "OLD-1"
    both = {"Apple:MediaGroupUUID": "OLD-1", "Keys:ContentIdentifier": "NEW-1"}
    assert metadata_from_tags(both).content_identifier == "NEW-1"


def test_burst_tags_are_kept_in_extra() -> None:
    tags = {
        **JPEG_BARE_TAGS,
        "FujiFilm:SequenceNumber": 3,
        "FujiFilm:DriveMode": "Continuous High",
        "FujiFilm:ImageCount": 1042,
        "FujiFilm:AutoBracketing": "Off",
        "Keys:StillImageTime": -1,
    }

    assert metadata_from_tags(tags).extra == {
        "capture_time_source": "ExifIFD:DateTimeOriginal",
        "SequenceNumber": 3,
        "DriveMode": "Continuous High",
        "ImageCount": 1042,
        "AutoBracketing": "Off",
        "StillImageTime": -1,
    }


def test_extra_is_json_serialisable_and_drops_values_that_are_not_plain() -> None:
    tags = {
        **JPEG_TAGS,
        "ExifIFD:LensModel": "(Binary data 1024 bytes, use -b option to extract)",
        "ExifIFD:ISO": [100, 200],
        "MakerNotes:DriveMode": {"nested": True},
        "MakerNotes:SequenceNumber": None,
        "XMP-x:Unlisted": "not in the selection",
    }

    extra = metadata_from_tags(tags).extra

    assert json.loads(json.dumps(extra)) == extra
    assert not {"LensModel", "ISO", "DriveMode", "SequenceNumber", "Unlisted"} & set(extra)


@pytest.mark.parametrize(
    ("value", "expected", "offset"),
    [
        ("2026:12:11 10:00:00.5", datetime(2026, 12, 11, 10, 0, 0, 500_000), None),
        ("2026:12:11 10:00:00.123456", datetime(2026, 12, 11, 10, 0, 0, 123_456), None),
        ("2026:12:11 10:00:00.1234567", datetime(2026, 12, 11, 10, 0, 0, 123_456), None),
        ("2026:12:11 10:00:00.045+01:00", datetime(2026, 12, 11, 10, 0, 0, 45_000), 60),
        ("2026:12:11 10:00:00Z", datetime(2026, 12, 11, 10, 0, 0), 0),
        ("2026:12:11 10:00:00+0930", datetime(2026, 12, 11, 10, 0, 0), 570),
        ("2026:12:11 10:00:00-08:00", datetime(2026, 12, 11, 10, 0, 0), -480),
        ("2026-12-11T10:00:00+01:00", datetime(2026, 12, 11, 10, 0, 0), 60),
    ],
)
def test_timestamps_keep_sub_seconds_and_split_off_the_offset(
    value: str, expected: datetime, offset: int | None
) -> None:
    metadata = metadata_from_tags({"Composite:SubSecDateTimeOriginal": value})

    assert (metadata.capture_time, metadata.utc_offset_minutes) == (expected, offset)


@pytest.mark.parametrize(
    "value",
    ["", "    :  :     :  :  ", "2026:13:45 10:00:00", "2026:12:11", "not a date", 20261211, None],
)
def test_a_malformed_timestamp_falls_through_to_the_next_tag(value: object) -> None:
    metadata = metadata_from_tags(
        {
            "Composite:SubSecDateTimeOriginal": value,
            "ExifIFD:DateTimeOriginal": value,
            "QuickTime:CreateDate": "2026:12:11 09:00:00",
        }
    )

    assert metadata.capture_time == datetime(2026, 12, 11, 9, 0, 0)
    assert metadata.extra["capture_time_source"] == "QuickTime:CreateDate"


def test_date_time_original_is_read_from_any_group() -> None:
    metadata = metadata_from_tags({"RIFF:DateTimeOriginal": "2026:12:11 10:00:00"})

    assert metadata.capture_time == datetime(2026, 12, 11, 10, 0, 0)


def test_a_malformed_offset_is_ignored() -> None:
    tags = {"ExifIFD:DateTimeOriginal": "2026:12:11 10:00:00", "ExifIFD:OffsetTimeOriginal": "x"}

    assert metadata_from_tags(tags).utc_offset_minutes is None


def test_create_date_outside_the_quicktime_header_is_not_a_capture_time() -> None:
    """``ExifIFD:CreateDate`` is when a still was digitised, and a scan can set it alone."""
    assert metadata_from_tags({"ExifIFD:CreateDate": "2026:12:11 10:00:00"}).capture_time is None
    assert metadata_from_tags({"PDF:CreationDate": "2026:12:11 10:00:00"}).capture_time is None


def test_make_and_model_prefer_the_main_image_group_and_are_stripped() -> None:
    tags = {"XMP-tiff:Make": "Other", "IFD0:Make": "  ExampleCam ", "IFD0:Model": "   "}

    metadata = metadata_from_tags(tags)

    assert (metadata.make, metadata.model) == ("ExampleCam", None)


@pytest.mark.parametrize("size", ["6240x4160", "6240 4160"])
def test_image_size_is_read_in_both_of_exiftools_spellings(size: str) -> None:
    metadata = metadata_from_tags({"Composite:ImageSize": size, "IFD0:ImageWidth": 160})

    assert (metadata.width, metadata.height) == (6240, 4160)


def test_dimensions_fall_back_to_width_and_height_preferring_the_file_group() -> None:
    tags = {
        "IFD0:ImageWidth": 160,
        "IFD0:ImageHeight": 120,
        "File:ImageWidth": 6240,
        "File:ImageHeight": 4160,
    }

    metadata = metadata_from_tags(tags)

    assert (metadata.width, metadata.height) == (6240, 4160)


@pytest.mark.parametrize(
    "tags",
    [
        {"Composite:ImageSize": "unknown"},
        {"File:ImageWidth": 96},
        {"File:ImageWidth": "wide", "File:ImageHeight": 64},
        {"File:ImageWidth": 0, "File:ImageHeight": 64},
        {"File:ImageWidth": True, "File:ImageHeight": 64},
    ],
)
def test_unusable_dimensions_are_left_empty(tags: dict[str, Any]) -> None:
    metadata = metadata_from_tags(tags)

    assert (metadata.width, metadata.height) == (None, None)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(12, 12.0), (0.5, 0.5), ("2.25", 2.25), ("0.50 s", None), (-1, None), (True, None)],
)
def test_duration_is_a_number_of_seconds(value: object, expected: float | None) -> None:
    assert metadata_from_tags({"QuickTime:Duration": value}).duration_seconds == expected


def test_duration_prefers_the_container_over_a_track() -> None:
    tags = {"Track1:Duration": 0.4, "QuickTime:Duration": 0.5}

    assert metadata_from_tags(tags).duration_seconds == 0.5


def test_codec_falls_back_to_video_codec() -> None:
    assert metadata_from_tags({"RIFF:VideoCodec": "mjpg"}).codec == "mjpg"
    both = {"RIFF:VideoCodec": "mjpg", "Track1:CompressorID": "hvc1"}
    assert metadata_from_tags(both).codec == "hvc1"


def test_tags_without_a_group_are_read_too() -> None:
    metadata = metadata_from_tags({"Make": "ExampleCam", "DateTimeOriginal": "2026:12:11 10:00:00"})

    assert (metadata.make, metadata.capture_time) == ("ExampleCam", datetime(2026, 12, 11, 10))


# --- ExiftoolReader against a stand-in binary (no exiftool needed) ----------------------


def fake_exiftool(
    folder: Path,
    *,
    version: str = "13.55",
    version_exit: int = 0,
    stdout: str = "[]",
    stderr: str = "",
    exit_code: int = 0,
) -> Path:
    """A shell script that answers ``-ver`` and prints canned output for anything else.

    It appends each call's arguments to ``calls.log`` and its stdin to ``stdin.log``
    in ``folder``, and a line to ``versions.log`` for each ``-ver``, so a test can see
    what the reader asked for.
    """
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "stdout.txt").write_text(stdout, encoding="utf-8")
    (folder / "stderr.txt").write_text(stderr, encoding="utf-8")
    script = folder / "fake-exiftool"
    script.write_text(
        "#!/bin/sh\n"
        f'here="{folder}"\n'
        'if [ "$1" = "-ver" ]; then\n'
        '  echo asked >> "$here/versions.log"\n'
        f'  echo "{version}"\n'
        f"  exit {version_exit}\n"
        "fi\n"
        'echo "$@" >> "$here/calls.log"\n'
        'cat >> "$here/stdin.log"\n'
        'cat "$here/stderr.txt" >&2\n'
        'cat "$here/stdout.txt"\n'
        f"exit {exit_code}\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def calls(folder: Path) -> list[str]:
    log = folder / "calls.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_a_missing_exiftool_names_the_binary_and_how_to_install_it(tmp_path: Path) -> None:
    reader = ExiftoolReader(exiftool="exiftool-that-is-not-installed")

    with pytest.raises(ImageRollError) as raised:
        reader.read([tmp_path / "a.jpg"])

    error = raised.value
    assert "exiftool-that-is-not-installed" in error.message
    assert "not found" in error.message
    assert error.hint is not None
    assert "brew install exiftool" in error.hint
    assert "apt install libimage-exiftool-perl" in error.hint
    assert ENV_EXIFTOOL in error.hint


def test_an_exiftool_that_cannot_be_started_is_an_error_a_person_can_act_on(
    tmp_path: Path,
) -> None:
    not_executable = tmp_path / "exiftool"
    not_executable.write_text("#!/bin/sh\n", encoding="utf-8")
    not_executable.chmod(0o644)

    with pytest.raises(ImageRollError) as raised:
        ExiftoolReader(exiftool=str(not_executable)).read([tmp_path / "a.jpg"])

    assert str(not_executable) in raised.value.message
    assert "could not be started" in raised.value.message
    assert raised.value.hint is not None and ENV_EXIFTOOL in raised.value.hint


def test_an_older_exiftool_says_which_version_was_found_and_which_is_needed(
    tmp_path: Path,
) -> None:
    script = fake_exiftool(tmp_path, version="12.76")

    with pytest.raises(ImageRollError) as raised:
        ExiftoolReader(exiftool=str(script)).read([tmp_path / "a.jpg"])

    assert "12.76" in raised.value.message
    assert "12.88" in raised.value.message
    assert raised.value.hint is not None and ENV_EXIFTOOL in raised.value.hint
    assert calls(tmp_path) == [], "no file may be read with an unsupported exiftool"


@pytest.mark.parametrize("version", ["12.88", "13.00", "13.55", "14.1"])
def test_exiftool_from_the_minimum_version_up_is_accepted(tmp_path: Path, version: str) -> None:
    reader = ExiftoolReader(exiftool=str(fake_exiftool(tmp_path, version=version)))

    assert reader.version() == version
    assert reader.read([tmp_path / "a.jpg"]) == {tmp_path / "a.jpg": FileMetadata()}


def test_the_minimum_version_is_the_one_the_adr_records() -> None:
    assert MINIMUM_EXIFTOOL_VERSION == (12, 88)


@pytest.mark.parametrize(
    ("version", "version_exit"), [("this is not exiftool", 0), ("", 0), ("13.55", 3)]
)
def test_a_binary_that_does_not_report_a_version_is_refused(
    tmp_path: Path, version: str, version_exit: int
) -> None:
    script = fake_exiftool(tmp_path, version=version, version_exit=version_exit)

    with pytest.raises(ImageRollError) as raised:
        ExiftoolReader(exiftool=str(script)).read([tmp_path / "a.jpg"])

    assert "did not report an exiftool version" in raised.value.message
    assert raised.value.hint is not None and ENV_EXIFTOOL in raised.value.hint


def test_the_reader_maps_the_binarys_json_and_returns_every_path(tmp_path: Path) -> None:
    jpeg, mov, unread, absent = (tmp_path / name for name in ("a.jpg", "b.mov", "c.raf", "d.jpg"))
    output = json.dumps(
        [
            {"SourceFile": str(jpeg), **JPEG_TAGS},
            {"SourceFile": str(mov), **MOV_TAGS},
            {"SourceFile": str(unread)},
            {"SourceFile": str(tmp_path / "never-asked-for.jpg"), **JPEG_TAGS},
        ]
    )
    script = fake_exiftool(tmp_path / "bin", stdout=output, exit_code=1)
    reader: MetadataReader = ExiftoolReader(exiftool=str(script))

    result = reader.read([jpeg, mov, unread, absent])

    assert list(result) == [jpeg, mov, unread, absent]
    assert result[jpeg] == metadata_from_tags(JPEG_TAGS)
    assert result[mov] == metadata_from_tags(MOV_TAGS)
    assert result[unread] == FileMetadata()
    assert result[absent] == FileMetadata()


def test_files_are_read_in_batches_and_the_version_is_checked_once(tmp_path: Path) -> None:
    script = fake_exiftool(tmp_path / "bin")
    reader = ExiftoolReader(exiftool=str(script), batch_size=2)
    paths = [tmp_path / f"{index}.jpg" for index in range(5)]

    assert list(reader.read(paths)) == paths
    assert list(reader.read(paths[:1])) == paths[:1]

    assert len(calls(tmp_path / "bin")) == 3 + 1
    versions = (tmp_path / "bin" / "versions.log").read_text(encoding="utf-8").splitlines()
    assert versions == ["asked"]
    stdin = (tmp_path / "bin" / "stdin.log").read_text(encoding="utf-8").splitlines()
    assert [line for line in stdin if line.endswith(".jpg")] == [
        str(path) for path in [*paths, paths[0]]
    ]


def test_arguments_go_to_exiftool_on_stdin_one_per_line(tmp_path: Path) -> None:
    script = fake_exiftool(tmp_path / "bin")
    path = tmp_path / "a folder" / "ü b.jpg"

    ExiftoolReader(exiftool=str(script)).read([path])

    assert calls(tmp_path / "bin") == ["-@ -"]
    stdin = (tmp_path / "bin" / "stdin.log").read_text(encoding="utf-8").splitlines()
    assert stdin[-1] == str(path)
    assert {"-json", "-G1", "-DateTimeOriginal", "-Duration#", "-ContentIdentifier"} <= set(stdin)


def test_relative_and_awkward_names_cannot_be_read_as_options(tmp_path: Path) -> None:
    script = fake_exiftool(tmp_path / "bin")
    dash, hash_, newline = Path("-dash.jpg"), Path("#hash.jpg"), Path("new\nline.jpg")

    result = ExiftoolReader(exiftool=str(script)).read([dash, hash_, newline])

    assert list(result) == [dash, hash_, newline]
    stdin = (tmp_path / "bin" / "stdin.log").read_text(encoding="utf-8").splitlines()
    assert stdin[-2:] == ["./-dash.jpg", "./#hash.jpg"]
    # A name with a line break cannot go in a one-argument-per-line file.
    assert calls(tmp_path / "bin") == ["-@ - ./new", "line.jpg"]


def test_no_paths_need_no_exiftool() -> None:
    assert ExiftoolReader(exiftool="exiftool-that-is-not-installed").read([]) == {}


def test_a_repeated_path_is_one_key(tmp_path: Path) -> None:
    script = fake_exiftool(tmp_path / "bin")
    path = tmp_path / "a.jpg"

    assert ExiftoolReader(exiftool=str(script)).read([path, path]) == {path: FileMetadata()}


@pytest.mark.parametrize("stdout", ["this is not json", '{"SourceFile": "a.jpg"}', "[1, 2]"])
def test_output_that_is_not_the_expected_json_is_an_error(tmp_path: Path, stdout: str) -> None:
    script = fake_exiftool(tmp_path / "bin", stdout=stdout)

    with pytest.raises(ImageRollError) as raised:
        ExiftoolReader(exiftool=str(script)).read([tmp_path / "a.jpg"])

    assert "was not the JSON" in raised.value.message
    assert raised.value.hint is not None


def test_a_crashed_exiftool_is_an_error_that_carries_what_it_printed(tmp_path: Path) -> None:
    script = fake_exiftool(
        tmp_path / "bin", stdout="", stderr="Can't locate Image/ExifTool.pm\n", exit_code=2
    )

    with pytest.raises(ImageRollError) as raised:
        ExiftoolReader(exiftool=str(script)).read([tmp_path / "a.jpg"])

    assert "exit status 2" in raised.value.message
    assert "Can't locate Image/ExifTool.pm" in raised.value.message
    assert raised.value.hint is not None


def test_no_output_with_a_per_file_error_status_means_no_file_was_readable(
    tmp_path: Path,
) -> None:
    """exiftool exits 1 and prints nothing when every file in the batch is missing."""
    script = fake_exiftool(
        tmp_path / "bin", stdout="", stderr="Error: File not found - a.jpg\n", exit_code=1
    )
    path = tmp_path / "a.jpg"

    assert ExiftoolReader(exiftool=str(script)).read([path]) == {path: FileMetadata()}


def test_a_batch_size_below_one_is_refused() -> None:
    with pytest.raises(ValueError, match="batch_size"):
        ExiftoolReader(batch_size=0)


def test_the_fake_reader_satisfies_the_protocol(tmp_path: Path) -> None:
    reader: MetadataReader = FakeMetadataReader()

    assert reader.read([tmp_path / "a.jpg"]) == {tmp_path / "a.jpg": FileMetadata()}


# --- ExiftoolReader against the real binary ---------------------------------------------


@pytest.fixture
def exiftool_reader() -> ExiftoolReader:
    """The reader a deployment would build: ``IMAGE_ROLL_EXIFTOOL`` or ``exiftool``."""
    return ExiftoolReader(exiftool=os.environ.get(ENV_EXIFTOOL, "").strip() or "exiftool")


@pytest.mark.requires_exiftool
def test_exiftool_reports_a_supported_version(exiftool_reader: ExiftoolReader) -> None:
    major, minor = (int(part) for part in exiftool_reader.version().split(".")[:2])

    assert (major, minor) >= MINIMUM_EXIFTOOL_VERSION


@pytest.mark.requires_exiftool
def test_exiftool_reads_capture_time_make_model_and_dimensions_from_a_real_jpeg(
    tmp_path: Path, exiftool_reader: ExiftoolReader
) -> None:
    jpeg = tmp_path / "IMG_0001.JPG"
    written = FileMetadata(
        capture_time=datetime(2026, 12, 11, 10, 0, 0, 250_000),
        utc_offset_minutes=60,
        make=CAMERA_MAKE,
        model=CAMERA_MODEL,
    )
    write_jpeg(jpeg, seed=1, metadata=written)

    metadata = exiftool_reader.read([jpeg])[jpeg]

    assert metadata.capture_time == datetime(2026, 12, 11, 10, 0, 0, 250_000)
    assert metadata.utc_offset_minutes == 60
    assert (metadata.make, metadata.model) == (CAMERA_MAKE, CAMERA_MODEL)
    assert (metadata.width, metadata.height) == IMAGE_SIZE


@pytest.mark.requires_exiftool
def test_exiftool_reads_duration_from_a_real_mov(exiftool_reader: ExiftoolReader) -> None:
    metadata = exiftool_reader.read([TINY_MOV])[TINY_MOV]

    assert metadata.duration_seconds == 0.5
    assert metadata.codec == "avc1"
    assert (metadata.width, metadata.height) == (32, 24)
    assert metadata.content_identifier == LIVE_PHOTO_ID
    assert metadata.capture_time == datetime(2026, 12, 11, 10, 25, 0)
    assert metadata.utc_offset_minutes == 60


@pytest.mark.requires_exiftool
def test_the_canned_mov_tags_are_what_exiftool_prints_today(
    exiftool_reader: ExiftoolReader,
) -> None:
    """Guards the canned dicts above against drifting from the binary.

    A newer exiftool may print more tags. Every canned tag must still be there.
    """
    printed = exiftool_reader.read_tags([TINY_MOV])[TINY_MOV]

    assert {key: printed.get(key) for key in MOV_TAGS} == MOV_TAGS


@pytest.mark.requires_exiftool
def test_exiftool_reads_a_real_heic(tmp_path: Path, exiftool_reader: ExiftoolReader) -> None:
    heic = tmp_path / "IMG_0001.HEIC"
    written = FileMetadata(capture_time=datetime(2026, 12, 11, 10, 20, 0), make="M", model="N")
    write_heic(heic, seed=1, metadata=written)

    metadata = exiftool_reader.read([heic])[heic]

    assert (metadata.capture_time, metadata.make, metadata.model) == (
        datetime(2026, 12, 11, 10, 20, 0),
        "M",
        "N",
    )


@pytest.mark.requires_exiftool
def test_every_path_is_a_key_even_when_exiftool_cannot_read_the_file(
    tmp_path: Path, exiftool_reader: ExiftoolReader
) -> None:
    jpeg = tmp_path / "ok.jpg"
    write_jpeg(jpeg, seed=1, metadata=FileMetadata(make=CAMERA_MAKE))
    fake_raw = tmp_path / "broken.RAF"
    fake_raw.write_bytes(b"this is not a raw file")
    text = tmp_path / "notes.txt"
    text.write_text("hello", encoding="utf-8")
    missing = tmp_path / "missing.jpg"

    result = exiftool_reader.read([fake_raw, jpeg, text, missing])

    assert list(result) == [fake_raw, jpeg, text, missing]
    assert result[jpeg].make == CAMERA_MAKE
    assert result[fake_raw] == result[text] == result[missing] == FileMetadata()


@pytest.mark.requires_exiftool
def test_only_unreadable_files_is_not_an_error(
    tmp_path: Path, exiftool_reader: ExiftoolReader
) -> None:
    missing = [tmp_path / "a.jpg", tmp_path / "b.jpg"]

    assert exiftool_reader.read(missing) == dict.fromkeys(missing, FileMetadata())


@pytest.mark.requires_exiftool
def test_exiftool_reads_names_with_spaces_unicode_and_awkward_first_characters(
    tmp_path: Path, exiftool_reader: ExiftoolReader, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    names = [
        "with space.jpg",
        "ünïcödé 写真.jpg",
        "-dash.jpg",
        "#hash.jpg",
        " leading space.jpg",
        "new\nline.jpg",
        "sub folder/@at.jpg",
    ]
    paths = [Path(name) for name in names]
    for index, path in enumerate(paths):
        write_jpeg(path, seed=index, metadata=FileMetadata(model=f"model-{index}"))

    result = exiftool_reader.read(paths)

    assert {path: metadata.model for path, metadata in result.items()} == {
        path: f"model-{index}" for index, path in enumerate(paths)
    }


@pytest.mark.requires_exiftool
def test_exiftool_reads_many_files_across_batches(tmp_path: Path) -> None:
    reader = ExiftoolReader(
        exiftool=os.environ.get(ENV_EXIFTOOL, "").strip() or "exiftool", batch_size=2
    )
    paths = [tmp_path / f"IMG_{index:04d}.JPG" for index in range(5)]
    for index, path in enumerate(paths):
        write_jpeg(path, seed=index, metadata=FileMetadata(model=f"model-{index}"))

    result = reader.read(paths)

    assert [metadata.model for metadata in result.values()] == [f"model-{i}" for i in range(5)]


@pytest.mark.requires_exiftool
def test_the_cards_rendered_files_read_the_same_through_exiftool_and_the_fake(
    tmp_path: Path, exiftool_reader: ExiftoolReader
) -> None:
    """The fake reader is only worth trusting if the real one agrees where it can."""
    card = make_card(tmp_path / "card")
    copy = tmp_path / "00_inbox" / ".incoming" / "roll"
    shutil.copytree(card.root, copy)
    rendered = [file for file in card.files if file.format in ("jpeg", "heic")]
    paths = [copy / file.rel_path for file in rendered]

    real = exiftool_reader.read(paths)
    fake = card.metadata_reader.read(paths)

    assert len(rendered) == 12
    for path in paths:
        assert (
            real[path].capture_time,
            real[path].utc_offset_minutes,
            real[path].make,
            real[path].model,
            real[path].width,
            real[path].height,
        ) == (
            fake[path].capture_time,
            fake[path].utc_offset_minutes,
            fake[path].make,
            fake[path].model,
            fake[path].width,
            fake[path].height,
        ), path
