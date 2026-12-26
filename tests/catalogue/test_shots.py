from __future__ import annotations

import hashlib
import random
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath

import pytest

from image_roll.catalogue.models import FileKind, FileMetadata, ScannedFile, ShotDraft, ShotShape
from image_roll.catalogue.shots import group_into_shots
from tests.support.rolls import make_card

T0 = datetime(2026, 12, 11, 10, 0, 0)
FOLDER = "DCIM/100MEDIA"


def scanned(
    path: str,
    kind: FileKind,
    at: float | None = 0.0,
    *,
    cid: str | None = None,
    make: str | None = None,
    model: str | None = None,
) -> ScannedFile:
    """A scanned file ``at`` seconds after ``T0`` (``None`` for no capture time)."""
    rel_path = PurePosixPath(path)
    return ScannedFile(
        rel_path=rel_path,
        size=len(path),
        sha256=hashlib.sha256(path.encode()).hexdigest(),
        kind=kind,
        format=rel_path.suffix[1:].lower() or "unknown",
        metadata=FileMetadata(
            capture_time=None if at is None else T0 + timedelta(seconds=at),
            make=make,
            model=model,
            content_identifier=cid,
        ),
    )


def raw(path: str, at: float | None = 0.0) -> ScannedFile:
    return scanned(path, FileKind.RAW, at)


def rendered(path: str, at: float | None = 0.0, *, cid: str | None = None) -> ScannedFile:
    return scanned(path, FileKind.RENDERED, at, cid=cid)


def video(path: str, at: float | None = 0.0, *, cid: str | None = None) -> ScannedFile:
    return scanned(path, FileKind.VIDEO, at, cid=cid)


def sidecar(path: str) -> ScannedFile:
    return scanned(path, FileKind.SIDECAR, None)


def other(path: str) -> ScannedFile:
    return scanned(path, FileKind.OTHER, None)


def summary(shots: list[ShotDraft]) -> list[tuple[str, ShotShape, list[str]]]:
    """Each shot as (key, shape, file names in order), for compact assertions."""
    return [(shot.key, shot.shape, [file.rel_path.name for file in shot.files]) for shot in shots]


# --- Rule 1: same capture ---------------------------------------------------------------


def test_raw_and_jpeg_from_one_capture_are_one_shot() -> None:
    shots = group_into_shots([raw(f"{FOLDER}/IMG_0001.RAF"), rendered(f"{FOLDER}/IMG_0001.JPG")])

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RAW_RENDERED, ["IMG_0001.JPG", "IMG_0001.RAF"])
    ]
    assert shots[0].capture_time == T0


def test_raw_and_heif_from_one_capture_are_one_shot() -> None:
    shots = group_into_shots([raw(f"{FOLDER}/IMG_0001.RAF"), rendered(f"{FOLDER}/IMG_0001.HIF")])

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RAW_RENDERED, ["IMG_0001.HIF", "IMG_0001.RAF"])
    ]


def test_a_jpeg_a_heif_and_a_raw_from_one_capture_are_one_shot() -> None:
    shots = group_into_shots(
        [
            raw(f"{FOLDER}/IMG_0001.RAF"),
            rendered(f"{FOLDER}/IMG_0001.JPG"),
            rendered(f"{FOLDER}/IMG_0001.HIF"),
        ]
    )

    assert summary(shots) == [
        (
            f"{FOLDER}/IMG_0001",
            ShotShape.RAW_RENDERED,
            ["IMG_0001.HIF", "IMG_0001.JPG", "IMG_0001.RAF"],
        )
    ]


@pytest.mark.parametrize(
    ("file", "shape"),
    [
        (raw(f"{FOLDER}/IMG_0001.RAF"), ShotShape.RAW),
        (rendered(f"{FOLDER}/IMG_0001.JPG"), ShotShape.RENDERED),
        (rendered(f"{FOLDER}/IMG_0001.HEIC"), ShotShape.RENDERED),
    ],
)
def test_a_single_still_is_its_own_shot(file: ScannedFile, shape: ShotShape) -> None:
    assert summary(group_into_shots([file])) == [
        (f"{FOLDER}/IMG_0001", shape, [file.rel_path.name])
    ]


def test_two_rendered_formats_without_a_raw_are_one_rendered_shot() -> None:
    shots = group_into_shots(
        [rendered(f"{FOLDER}/IMG_0001.JPG"), rendered(f"{FOLDER}/IMG_0001.HIF")]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RENDERED, ["IMG_0001.HIF", "IMG_0001.JPG"])
    ]


@pytest.mark.parametrize("gap", [0.0, 0.4, 1.9, 2.0])
def test_capture_times_within_two_seconds_are_one_capture(gap: float) -> None:
    shots = group_into_shots(
        [raw(f"{FOLDER}/IMG_0001.RAF", 0.0), rendered(f"{FOLDER}/IMG_0001.JPG", gap)]
    )

    assert [shot.shape for shot in shots] == [ShotShape.RAW_RENDERED]


def test_same_stem_more_than_two_seconds_apart_is_two_captures() -> None:
    """A wrapped file counter: the names match, the captures do not."""
    shots = group_into_shots(
        [rendered(f"{FOLDER}/IMG_0001.JPG", 2.5), raw(f"{FOLDER}/IMG_0001.RAF", 0.0)]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RAW, ["IMG_0001.RAF"]),
        (f"{FOLDER}/IMG_0001~2", ShotShape.RENDERED, ["IMG_0001.JPG"]),
    ]


def test_the_two_second_window_is_measured_from_the_earliest_file() -> None:
    """Times 0, 1.5 and 3 do not chain into one capture."""
    shots = group_into_shots(
        [
            raw(f"{FOLDER}/IMG_0001.RAF", 0.0),
            rendered(f"{FOLDER}/IMG_0001.JPG", 1.5),
            rendered(f"{FOLDER}/IMG_0001.HIF", 3.0),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RAW_RENDERED, ["IMG_0001.JPG", "IMG_0001.RAF"]),
        (f"{FOLDER}/IMG_0001~2", ShotShape.RENDERED, ["IMG_0001.HIF"]),
    ]


@pytest.mark.parametrize(("raw_at", "jpeg_at"), [(None, 0.0), (0.0, None), (None, None)])
def test_a_missing_capture_time_still_pairs_by_stem(
    raw_at: float | None, jpeg_at: float | None
) -> None:
    shots = group_into_shots(
        [raw(f"{FOLDER}/IMG_0001.RAF", raw_at), rendered(f"{FOLDER}/IMG_0001.JPG", jpeg_at)]
    )

    assert [shot.shape for shot in shots] == [ShotShape.RAW_RENDERED]


def test_an_untimed_file_joins_the_earliest_capture_of_its_place() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0001.JPG", 0.0),
            rendered(f"{FOLDER}/IMG_0001.HIF", 100.0),
            raw(f"{FOLDER}/IMG_0001.RAF", None),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RAW_RENDERED, ["IMG_0001.JPG", "IMG_0001.RAF"]),
        (f"{FOLDER}/IMG_0001~2", ShotShape.RENDERED, ["IMG_0001.HIF"]),
    ]


def test_the_same_stem_in_two_folders_is_two_shots() -> None:
    shots = group_into_shots(
        [
            rendered("DCIM/100MEDIA/IMG_0001.JPG", 0.0),
            raw("DCIM/100MEDIA/IMG_0001.RAF", 0.0),
            rendered("DCIM/101MEDIA/IMG_0001.JPG", 0.0),
            raw("DCIM/101MEDIA/IMG_0001.RAF", 0.0),
        ]
    )

    assert summary(shots) == [
        ("DCIM/100MEDIA/IMG_0001", ShotShape.RAW_RENDERED, ["IMG_0001.JPG", "IMG_0001.RAF"]),
        ("DCIM/101MEDIA/IMG_0001", ShotShape.RAW_RENDERED, ["IMG_0001.JPG", "IMG_0001.RAF"]),
    ]


def test_a_leading_dot_is_part_of_the_stem() -> None:
    """Resource-fork files (``._NAME``) must not all collapse into one empty-stem shot."""
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0001.JPG", 0.0),
            rendered(f"{FOLDER}/._IMG_0001.JPG", None),
            rendered(f"{FOLDER}/._IMG_0002.JPG", None),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RENDERED, ["IMG_0001.JPG"]),
        (f"{FOLDER}/._IMG_0001", ShotShape.RENDERED, ["._IMG_0001.JPG"]),
        (f"{FOLDER}/._IMG_0002", ShotShape.RENDERED, ["._IMG_0002.JPG"]),
    ]


# --- Rule 2: Live Photo -----------------------------------------------------------------


def test_a_still_and_a_video_sharing_a_content_identifier_are_a_live_photo() -> None:
    shots = group_into_shots(
        [
            video(f"{FOLDER}/IMG_0001.MOV", 0.0, cid="LIVE-1"),
            rendered(f"{FOLDER}/IMG_0001.HEIC", 0.0, cid="LIVE-1"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.LIVE_PHOTO, ["IMG_0001.HEIC", "IMG_0001.MOV"])
    ]


def test_a_live_photo_pairs_by_identifier_across_names_and_folders() -> None:
    shots = group_into_shots(
        [
            rendered("stills/IMG_0001.HEIC", 0.0, cid="LIVE-1"),
            video("clips/MOV_9000.MOV", 30.0, cid="LIVE-1"),
        ]
    )

    assert summary(shots) == [
        ("stills/IMG_0001", ShotShape.LIVE_PHOTO, ["IMG_0001.HEIC", "MOV_9000.MOV"])
    ]


def test_a_raw_from_the_same_capture_joins_the_live_photo() -> None:
    shots = group_into_shots(
        [
            raw(f"{FOLDER}/IMG_0001.DNG", 0.0),
            rendered(f"{FOLDER}/IMG_0001.HEIC", 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/IMG_0001.MOV", 0.0, cid="LIVE-1"),
        ]
    )

    assert summary(shots) == [
        (
            f"{FOLDER}/IMG_0001",
            ShotShape.LIVE_PHOTO,
            ["IMG_0001.HEIC", "IMG_0001.DNG", "IMG_0001.MOV"],
        )
    ]


def test_live_photos_sharing_an_identifier_pair_up_by_place_first() -> None:
    """An edited export keeps the identifier of its original. Each pair stays a pair."""
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0001.HEIC", 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/IMG_0001.MOV", 0.0, cid="LIVE-1"),
            rendered(f"{FOLDER}/IMG_E0001.HEIC", 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/IMG_E0001.MOV", 0.0, cid="LIVE-1"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.LIVE_PHOTO, ["IMG_0001.HEIC", "IMG_0001.MOV"]),
        (f"{FOLDER}/IMG_E0001", ShotShape.LIVE_PHOTO, ["IMG_E0001.HEIC", "IMG_E0001.MOV"]),
    ]


def test_stills_and_videos_sharing_an_identifier_and_no_place_form_one_shot() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/A.HEIC", 0.0, cid="LIVE-1"),
            rendered(f"{FOLDER}/B.HEIC", 1.0, cid="LIVE-1"),
            video(f"{FOLDER}/C.MOV", 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/D.MOV", 0.0, cid="LIVE-1"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/A", ShotShape.LIVE_PHOTO, ["A.HEIC", "B.HEIC", "C.MOV", "D.MOV"])
    ]


def test_an_extra_video_joins_a_live_photo_that_already_has_its_pair() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0001.HEIC", 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/IMG_0001.MOV", 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/EXTRA.MOV", 0.0, cid="LIVE-1"),
        ]
    )

    assert summary(shots) == [
        (
            f"{FOLDER}/IMG_0001",
            ShotShape.LIVE_PHOTO,
            ["IMG_0001.HEIC", "EXTRA.MOV", "IMG_0001.MOV"],
        )
    ]


def test_a_still_left_without_a_video_stays_an_ordinary_shot() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0001.HEIC", 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/IMG_0001.MOV", 0.0, cid="LIVE-1"),
            rendered(f"{FOLDER}/IMG_0002.HEIC", 5.0, cid="LIVE-1"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.LIVE_PHOTO, ["IMG_0001.HEIC", "IMG_0001.MOV"]),
        (f"{FOLDER}/IMG_0002", ShotShape.RENDERED, ["IMG_0002.HEIC"]),
    ]


def test_a_raw_alone_never_makes_a_live_photo() -> None:
    """Only a rendered still carries the pairing. A RAW with the identifier does not."""
    shots = group_into_shots(
        [
            scanned(f"{FOLDER}/IMG_0001.DNG", FileKind.RAW, 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/IMG_0001.MOV", 0.0, cid="LIVE-1"),
        ]
    )

    assert [shot.shape for shot in shots] == [ShotShape.RAW, ShotShape.VIDEO]


# --- Rule 3: video ----------------------------------------------------------------------


def test_a_video_is_its_own_shot() -> None:
    assert summary(group_into_shots([video(f"{FOLDER}/IMG_0001.MP4")])) == [
        (f"{FOLDER}/IMG_0001", ShotShape.VIDEO, ["IMG_0001.MP4"])
    ]


@pytest.mark.parametrize(
    ("still_cid", "video_cid"),
    [(None, None), ("LIVE-1", None), (None, "LIVE-1"), ("LIVE-1", "LIVE-2"), ("", "")],
)
def test_a_video_beside_a_same_stem_still_is_not_a_live_photo_without_a_shared_identifier(
    still_cid: str | None, video_cid: str | None
) -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0001.JPG", 0.0, cid=still_cid),
            video(f"{FOLDER}/IMG_0001.MOV", 0.0, cid=video_cid),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RENDERED, ["IMG_0001.JPG"]),
        (f"{FOLDER}/IMG_0001~2", ShotShape.VIDEO, ["IMG_0001.MOV"]),
    ]


# --- Rule 4: other ----------------------------------------------------------------------


def test_an_unknown_file_is_its_own_shot() -> None:
    shots = group_into_shots(
        [
            other(f"{FOLDER}/IMG_0001.BIN"),
            rendered(f"{FOLDER}/IMG_0001.JPG"),
            other(f"{FOLDER}/README"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RENDERED, ["IMG_0001.JPG"]),
        (f"{FOLDER}/IMG_0001~2", ShotShape.OTHER, ["IMG_0001.BIN"]),
        (f"{FOLDER}/README", ShotShape.OTHER, ["README"]),
    ]


# --- Rule 5: sidecars -------------------------------------------------------------------


@pytest.mark.parametrize("name", ["IMG_0001.xmp", "IMG_0001.RAF.xmp", "IMG_0001.AAE"])
def test_a_sidecar_joins_its_companions_shot(name: str) -> None:
    shots = group_into_shots(
        [
            sidecar(f"{FOLDER}/{name}"),
            raw(f"{FOLDER}/IMG_0001.RAF"),
            rendered(f"{FOLDER}/IMG_0001.JPG"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RAW_RENDERED, ["IMG_0001.JPG", "IMG_0001.RAF", name])
    ]


def test_a_sidecar_does_not_change_the_shape() -> None:
    shots = group_into_shots([raw(f"{FOLDER}/IMG_0001.RAF"), sidecar(f"{FOLDER}/IMG_0001.xmp")])

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RAW, ["IMG_0001.RAF", "IMG_0001.xmp"])
    ]


def test_a_sidecar_named_after_a_file_follows_that_file() -> None:
    """Two captures share a stem. Each full-name sidecar goes with the file it names."""
    shots = group_into_shots(
        [
            raw(f"{FOLDER}/IMG_0001.RAF", 0.0),
            rendered(f"{FOLDER}/IMG_0001.JPG", 60.0),
            sidecar(f"{FOLDER}/IMG_0001.RAF.xmp"),
            sidecar(f"{FOLDER}/IMG_0001.JPG.xmp"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RAW, ["IMG_0001.RAF", "IMG_0001.RAF.xmp"]),
        (f"{FOLDER}/IMG_0001~2", ShotShape.RENDERED, ["IMG_0001.JPG", "IMG_0001.JPG.xmp"]),
    ]


def test_a_sidecar_whose_named_file_is_absent_falls_back_to_the_stem() -> None:
    shots = group_into_shots(
        [rendered(f"{FOLDER}/IMG_0001.JPG"), sidecar(f"{FOLDER}/IMG_0001.RAF.xmp")]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RENDERED, ["IMG_0001.JPG", "IMG_0001.RAF.xmp"])
    ]


def test_a_stem_sidecar_prefers_the_shot_with_a_still() -> None:
    shots = group_into_shots(
        [
            video(f"{FOLDER}/IMG_0001.MOV", 0.0),
            rendered(f"{FOLDER}/IMG_0001.JPG", 1.0),
            sidecar(f"{FOLDER}/IMG_0001.AAE"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.VIDEO, ["IMG_0001.MOV"]),
        (f"{FOLDER}/IMG_0001~2", ShotShape.RENDERED, ["IMG_0001.JPG", "IMG_0001.AAE"]),
    ]


def test_a_stem_sidecar_picks_the_earliest_of_two_like_shots() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0001.HIF", 60.0),
            rendered(f"{FOLDER}/IMG_0001.JPG", 0.0),
            sidecar(f"{FOLDER}/IMG_0001.xmp"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RENDERED, ["IMG_0001.JPG", "IMG_0001.xmp"]),
        (f"{FOLDER}/IMG_0001~2", ShotShape.RENDERED, ["IMG_0001.HIF"]),
    ]


def test_a_sidecar_joins_a_video_or_an_unknown_file_when_that_is_its_companion() -> None:
    shots = group_into_shots(
        [
            video(f"{FOLDER}/CLIP_0001.MP4", 0.0),
            sidecar(f"{FOLDER}/CLIP_0001.xmp"),
            other(f"{FOLDER}/DATA.BIN"),
            sidecar(f"{FOLDER}/DATA.BIN.xmp"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/CLIP_0001", ShotShape.VIDEO, ["CLIP_0001.MP4", "CLIP_0001.xmp"]),
        (f"{FOLDER}/DATA", ShotShape.OTHER, ["DATA.BIN", "DATA.BIN.xmp"]),
    ]


def test_a_sidecar_with_no_companion_is_its_own_shot() -> None:
    shots = group_into_shots(
        [
            sidecar(f"{FOLDER}/IMG_0099.xmp"),
            sidecar(f"{FOLDER}/IMG_0099.AAE"),
            rendered(f"{FOLDER}/IMG_0001.JPG"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0001", ShotShape.RENDERED, ["IMG_0001.JPG"]),
        (f"{FOLDER}/IMG_0099", ShotShape.OTHER, ["IMG_0099.AAE"]),
        (f"{FOLDER}/IMG_0099~2", ShotShape.OTHER, ["IMG_0099.xmp"]),
    ]


# --- Rule 6: an .aae with the letter O --------------------------------------------------


@pytest.mark.parametrize("name", ["IMG_O0901.aae", "IMG_O0901.AAE"])
def test_an_aae_with_the_letter_o_joins_the_photo_without_it(name: str) -> None:
    """How Apple Photos names an edited original's sidecar on export (#33)."""
    shots = group_into_shots([sidecar(f"{FOLDER}/{name}"), rendered(f"{FOLDER}/IMG_0901.HEIC")])

    assert summary(shots) == [(f"{FOLDER}/IMG_0901", ShotShape.RENDERED, ["IMG_0901.HEIC", name])]


def test_an_aae_with_the_letter_o_joins_beside_the_photos_own_aae() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0901.HEIC"),
            sidecar(f"{FOLDER}/IMG_0901.AAE"),
            sidecar(f"{FOLDER}/IMG_O0901.AAE"),
        ]
    )

    assert summary(shots) == [
        (
            f"{FOLDER}/IMG_0901",
            ShotShape.RENDERED,
            ["IMG_0901.HEIC", "IMG_0901.AAE", "IMG_O0901.AAE"],
        )
    ]


def test_a_photo_really_named_with_the_letter_o_keeps_its_own_aae() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0901.HEIC", 0.0),
            rendered(f"{FOLDER}/IMG_O0901.HEIC", 60.0),
            sidecar(f"{FOLDER}/IMG_O0901.aae"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0901", ShotShape.RENDERED, ["IMG_0901.HEIC"]),
        (f"{FOLDER}/IMG_O0901", ShotShape.RENDERED, ["IMG_O0901.HEIC", "IMG_O0901.aae"]),
    ]


def test_an_aae_with_the_letter_o_and_no_photo_in_its_folder_is_its_own_shot() -> None:
    shots = group_into_shots(
        [sidecar(f"{FOLDER}/IMG_O0901.aae"), rendered("DCIM/101MEDIA/IMG_0901.HEIC")]
    )

    assert summary(shots) == [
        ("DCIM/101MEDIA/IMG_0901", ShotShape.RENDERED, ["IMG_0901.HEIC"]),
        (f"{FOLDER}/IMG_O0901", ShotShape.OTHER, ["IMG_O0901.aae"]),
    ]


@pytest.mark.parametrize(
    "name",
    [
        "IMG_O0901.xmp",  # another kind of sidecar
        "IMG_E0901.aae",  # the edited picture's own letter
        "IMG_o0901.aae",
        "IMG_00901.aae",  # a zero
        "IMG_O0901A.aae",
        "IMG_O.aae",
        "DSC_O0901.aae",
        "XIMG_O0901.aae",
    ],
)
def test_no_other_name_is_read_as_the_letter_o_form(name: str) -> None:
    photos = [
        rendered(f"{FOLDER}/{stem}.HEIC") for stem in ("IMG_0901", "IMG_", "DSC_0901", "XIMG_0901")
    ]

    shots = group_into_shots([*photos, sidecar(f"{FOLDER}/{name}")])

    assert [name] in [[file.rel_path.name for file in shot.files] for shot in shots]


def test_the_edited_picture_of_a_phone_stays_a_shot_of_its_own_with_its_aae() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0901.HEIC", 0.0),
            rendered(f"{FOLDER}/IMG_E0901.HEIC", 0.0),
            sidecar(f"{FOLDER}/IMG_E0901.aae"),
            sidecar(f"{FOLDER}/IMG_O0901.aae"),
        ]
    )

    assert summary(shots) == [
        (f"{FOLDER}/IMG_0901", ShotShape.RENDERED, ["IMG_0901.HEIC", "IMG_O0901.aae"]),
        (f"{FOLDER}/IMG_E0901", ShotShape.RENDERED, ["IMG_E0901.HEIC", "IMG_E0901.aae"]),
    ]


def test_a_sidecar_never_joins_a_shot_in_another_folder() -> None:
    shots = group_into_shots(
        [rendered("DCIM/100MEDIA/IMG_0001.JPG"), sidecar("DCIM/101MEDIA/IMG_0001.xmp")]
    )

    assert summary(shots) == [
        ("DCIM/100MEDIA/IMG_0001", ShotShape.RENDERED, ["IMG_0001.JPG"]),
        ("DCIM/101MEDIA/IMG_0001", ShotShape.OTHER, ["IMG_0001.xmp"]),
    ]


def test_a_live_photo_keeps_its_sidecar() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/IMG_0001.HEIC", 0.0, cid="LIVE-1"),
            video(f"{FOLDER}/IMG_0001.MOV", 0.0, cid="LIVE-1"),
            sidecar(f"{FOLDER}/IMG_0001.AAE"),
        ]
    )

    assert summary(shots) == [
        (
            f"{FOLDER}/IMG_0001",
            ShotShape.LIVE_PHOTO,
            ["IMG_0001.HEIC", "IMG_0001.MOV", "IMG_0001.AAE"],
        )
    ]


# --- Primary file, key and order --------------------------------------------------------


def test_shot_fields_come_from_the_primary_file() -> None:
    shots = group_into_shots(
        [
            scanned(f"{FOLDER}/IMG_0001.RAF", FileKind.RAW, 0.0, make="RawMake", model="RawModel"),
            scanned(f"{FOLDER}/IMG_0001.JPG", FileKind.RENDERED, 1.0, make="Make", model="Model"),
        ]
    )

    assert shots[0].files[0].rel_path.name == "IMG_0001.JPG"
    assert (shots[0].capture_time, shots[0].make, shots[0].model) == (
        T0 + timedelta(seconds=1),
        "Make",
        "Model",
    )


def test_shot_fields_fall_back_to_another_file_when_the_primary_lacks_them() -> None:
    shots = group_into_shots(
        [
            scanned(f"{FOLDER}/IMG_0001.RAF", FileKind.RAW, 0.0, make="RawMake", model="RawModel"),
            rendered(f"{FOLDER}/IMG_0001.JPG", None),
        ]
    )

    assert shots[0].files[0].rel_path.name == "IMG_0001.JPG"
    assert (shots[0].capture_time, shots[0].make, shots[0].model) == (T0, "RawMake", "RawModel")


def test_a_file_in_the_roll_root_has_a_plain_key() -> None:
    assert [shot.key for shot in group_into_shots([rendered("IMG_0001.JPG")])] == ["IMG_0001"]


def test_keys_stay_unique_when_a_real_stem_looks_like_a_suffixed_key() -> None:
    shots = group_into_shots(
        [
            rendered(f"{FOLDER}/A.JPG", 0.0),
            video(f"{FOLDER}/A.MOV", 1.0),
            rendered(f"{FOLDER}/A~2.JPG", 2.0),
        ]
    )

    assert [(shot.key, shot.files[0].rel_path.name) for shot in shots] == [
        (f"{FOLDER}/A", "A.JPG"),
        (f"{FOLDER}/A~3", "A.MOV"),
        (f"{FOLDER}/A~2", "A~2.JPG"),
    ]


def test_shots_are_ordered_by_capture_time_then_key_with_untimed_last() -> None:
    shots = group_into_shots(
        [
            other(f"{FOLDER}/B.BIN"),
            rendered(f"{FOLDER}/IMG_0003.JPG", 0.0),
            other(f"{FOLDER}/A.BIN"),
            rendered(f"{FOLDER}/IMG_0002.JPG", 5.0),
            rendered(f"{FOLDER}/IMG_0001.JPG", 5.0),
        ]
    )

    assert [shot.key.rsplit("/", 1)[1] for shot in shots] == [
        "IMG_0003",
        "IMG_0001",
        "IMG_0002",
        "A",
        "B",
    ]


def test_no_files_give_no_shots() -> None:
    assert group_into_shots([]) == []


# --- The whole card and the every-file-once property ------------------------------------


def test_the_synthetic_card_groups_into_its_expected_shots(tmp_path: Path) -> None:
    card = make_card(tmp_path)

    shots = group_into_shots(card.scanned_files())

    assert [(shot.key, shot.shape) for shot in shots] == [
        (expected.key, expected.shape) for expected in card.expected_shots
    ]
    for shot, expected in zip(shots, card.expected_shots, strict=True):
        assert {file.rel_path for file in shot.files} == expected.rel_paths, shot.key
        assert shot.files[0].rel_path == expected.primary, shot.key
    assert {shot.shape for shot in shots} == set(ShotShape), "the card must hold every shape"


_FOLDERS = ("", "DCIM/100A", "DCIM/101B")
_STEMS = ("IMG_0001", "IMG_0002", "IMG_0003", "._IMG_0001", "A~2", "A")
_SUFFIXES: tuple[tuple[str, FileKind], ...] = (
    (".JPG", FileKind.RENDERED),
    (".HIF", FileKind.RENDERED),
    (".RAF", FileKind.RAW),
    (".DNG", FileKind.RAW),
    (".MOV", FileKind.VIDEO),
    (".MP4", FileKind.VIDEO),
    (".xmp", FileKind.SIDECAR),
    (".AAE", FileKind.SIDECAR),
    (".RAF.xmp", FileKind.SIDECAR),
    (".JPG.xmp", FileKind.SIDECAR),
    (".BIN", FileKind.OTHER),
    ("", FileKind.OTHER),
)
_TIMES = (None, 0.0, 1.0, 2.0, 2.5, 100.0, 5000.0)
_IDENTIFIERS = (None, None, "", "LIVE-A", "LIVE-B")
_KIND_ORDER = (
    FileKind.RENDERED,
    FileKind.RAW,
    FileKind.VIDEO,
    FileKind.OTHER,
    FileKind.SIDECAR,
)


def random_tree(rng: random.Random) -> list[ScannedFile]:
    """A random roll built from a small pool of names, so collisions are common."""
    files: dict[str, ScannedFile] = {}
    for _ in range(rng.randrange(0, 40)):
        suffix, kind = rng.choice(_SUFFIXES)
        folder = rng.choice(_FOLDERS)
        path = f"{folder}/{rng.choice(_STEMS)}{suffix}".lstrip("/")
        files[path] = scanned(path, kind, rng.choice(_TIMES), cid=rng.choice(_IDENTIFIERS))
    return list(files.values())


def expected_shape(shot: ShotDraft) -> ShotShape:
    kinds = {file.kind for file in shot.files} - {FileKind.SIDECAR}
    if FileKind.VIDEO in kinds and FileKind.RENDERED in kinds:
        return ShotShape.LIVE_PHOTO
    if kinds == {FileKind.RAW, FileKind.RENDERED}:
        return ShotShape.RAW_RENDERED
    if kinds == {FileKind.RAW}:
        return ShotShape.RAW
    if kinds == {FileKind.RENDERED}:
        return ShotShape.RENDERED
    if kinds == {FileKind.VIDEO}:
        return ShotShape.VIDEO
    return ShotShape.OTHER


@pytest.mark.parametrize("seed", range(300))
def test_every_file_lands_in_exactly_one_shot_for_any_tree(seed: int) -> None:
    rng = random.Random(seed)
    files = random_tree(rng)

    shots = group_into_shots(files)

    # Every input file is in exactly one shot, and nothing else is.
    grouped = Counter(file.rel_path for shot in shots for file in shot.files)
    assert grouped == Counter(file.rel_path for file in files)
    # Keys are unique within the roll.
    assert len({shot.key for shot in shots}) == len(shots)
    for shot in shots:
        # The primary is the best kind the shot has, and the shape matches its files.
        best = min(_KIND_ORDER.index(file.kind) for file in shot.files)
        assert _KIND_ORDER.index(shot.files[0].kind) == best
        assert shot.shape == expected_shape(shot)
        # A shot never spans captures that rule 1 keeps apart: one video at most
        # unless a shared identifier joined them.
        if shot.shape is ShotShape.VIDEO:
            assert sum(file.kind is FileKind.VIDEO for file in shot.files) == 1
    # Timed shots come first, in time order.
    times = [shot.capture_time for shot in shots]
    timed = [time for time in times if time is not None]
    assert times == sorted(timed) + [None] * (len(times) - len(timed))
    # The result does not depend on the order of the input.
    shuffled = files[:]
    rng.shuffle(shuffled)
    assert group_into_shots(shuffled) == shots
