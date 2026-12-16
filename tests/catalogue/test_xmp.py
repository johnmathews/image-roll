"""The XMP sidecars that carry a keeper's stars to Immich (ADR-0022)."""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree
from pathlib import Path, PurePosixPath

import pytest

from image_roll.catalogue.models import Decision, FileKind, FileRecord, Shot, ShotShape, Stage
from image_roll.catalogue.xmp import (
    generated_sidecars,
    plan_sidecars,
    rating_of,
    rating_packet,
    sidecar_path,
)

NAMESPACES = {
    "x": "adobe:ns:meta/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "xmp": "http://ns.adobe.com/xap/1.0/",
}


def shot(shot_id: int, shape: ShotShape, rating: int | None = 3) -> Shot:
    decision = Decision.UNDECIDED if rating is None else Decision.KEEP
    return Shot(shot_id, 1, f"DCIM/S{shot_id}", shape, decision, rating=rating)


def record(file_id: int, shot_id: int, path: str, kind: FileKind) -> FileRecord:
    return FileRecord(
        id=file_id,
        roll_id=1,
        shot_id=shot_id,
        rel_path=PurePosixPath(path),
        size=1,
        sha256=f"{file_id:064x}",
        kind=kind,
        format=PurePosixPath(path).suffix.lstrip(".").lower(),
        stage=Stage.INBOX,
    )


# --- the packet ----------------------------------------------------------------------------


@pytest.mark.parametrize("rating", [1, 2, 3, 4, 5])
def test_the_packet_is_xmp_that_holds_the_rating_and_nothing_else(rating: int) -> None:
    packet = rating_packet(rating)

    root = ElementTree.fromstring(packet)
    assert root.tag == f"{{{NAMESPACES['x']}}}xmpmeta"
    (description,) = root.findall("rdf:RDF/rdf:Description", NAMESPACES)
    assert [child.tag for child in description] == [f"{{{NAMESPACES['xmp']}}}Rating"]
    assert description.findtext("xmp:Rating", namespaces=NAMESPACES) == str(rating)
    assert packet.startswith(b'<?xml version="1.0" encoding="UTF-8"?>\n')


def test_every_packet_is_the_same_length_and_differs_only_in_its_rating() -> None:
    packets = [rating_packet(rating) for rating in range(1, 6)]

    assert len({len(packet) for packet in packets}) == 1
    assert len(set(packets)) == 5


@pytest.mark.parametrize("rating", [0, 6, -1, True, 3.0])
def test_a_packet_for_stars_outside_one_to_five_is_a_fault_in_the_caller(rating: object) -> None:
    with pytest.raises(ValueError, match="1 to 5"):
        rating_packet(rating)  # type: ignore[arg-type]


def test_rating_of_recognises_only_the_exact_packet() -> None:
    assert [rating_of(rating_packet(rating)) for rating in range(1, 6)] == [1, 2, 3, 4, 5]
    camera = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><!-- tag --></x:xmpmeta>'
    assert rating_of(camera) is None
    assert rating_of(rating_packet(3) + b"\n") is None
    assert rating_of(rating_packet(3).replace(b"3", b"7")) is None
    assert rating_of(b"") is None


def test_the_sidecar_is_named_after_the_whole_file_name() -> None:
    assert sidecar_path(PurePosixPath("DCIM/100/DSCF0001.RAF")) == PurePosixPath(
        "DCIM/100/DSCF0001.RAF.xmp"
    )


# --- which files get one -------------------------------------------------------------------


def test_each_raw_rendered_and_video_file_of_a_rated_keeper_gets_a_sidecar() -> None:
    shots = [
        shot(1, ShotShape.RAW_RENDERED, 3),
        shot(2, ShotShape.VIDEO, 5),
        shot(3, ShotShape.OTHER, 2),
    ]
    records = [
        record(1, 1, "A/S1.RAF", FileKind.RAW),
        record(2, 1, "A/S1.JPG", FileKind.RENDERED),
        record(3, 1, "A/S1.aae", FileKind.SIDECAR),
        record(4, 2, "A/S2.MP4", FileKind.VIDEO),
        record(5, 3, "A/S3.bin", FileKind.OTHER),
    ]

    planned = plan_sidecars(shots, records, kept={1, 2, 3})

    assert planned.sidecars == {
        PurePosixPath("A/S1.RAF.xmp"): rating_packet(3),
        PurePosixPath("A/S1.JPG.xmp"): rating_packet(3),
        PurePosixPath("A/S2.MP4.xmp"): rating_packet(5),
    }
    assert planned.own_sidecar == ()


def test_a_live_photos_video_gets_no_sidecar() -> None:
    shots = [shot(1, ShotShape.LIVE_PHOTO, 4)]
    records = [
        record(1, 1, "A/IMG_1.HEIC", FileKind.RENDERED),
        record(2, 1, "A/IMG_1.MOV", FileKind.VIDEO),
    ]

    planned = plan_sidecars(shots, records, kept={1})

    assert planned.sidecars == {PurePosixPath("A/IMG_1.HEIC.xmp"): rating_packet(4)}


def test_a_keeper_without_stars_and_a_shot_not_kept_get_none() -> None:
    shots = [shot(1, ShotShape.RENDERED, None), shot(2, ShotShape.RENDERED, 2)]
    records = [
        record(1, 1, "A/S1.JPG", FileKind.RENDERED),
        record(2, 2, "A/S2.JPG", FileKind.RENDERED),
    ]

    assert plan_sidecars(shots, records, kept={1}).sidecars == {}


@pytest.mark.parametrize("own", ["A/S1.xmp", "A/S1.RAF.xmp", "A/S1.JPG.XMP"])
def test_a_rated_keeper_with_its_own_xmp_gets_none_and_is_named(own: str) -> None:
    rated = shot(1, ShotShape.RAW_RENDERED, 3)
    records = [
        record(1, 1, "A/S1.RAF", FileKind.RAW),
        record(2, 1, "A/S1.JPG", FileKind.RENDERED),
        record(3, 1, own, FileKind.SIDECAR),
        record(4, 2, "A/S2.JPG", FileKind.RENDERED),
    ]

    planned = plan_sidecars([rated, shot(2, ShotShape.RENDERED, 1)], records, kept={1, 2})

    assert planned.sidecars == {PurePosixPath("A/S2.JPG.xmp"): rating_packet(1)}
    assert planned.own_sidecar == (rated,)


def test_an_aae_is_not_an_xmp_of_its_own() -> None:
    rated = shot(1, ShotShape.RENDERED, 2)
    records = [
        record(1, 1, "A/IMG_1.HEIC", FileKind.RENDERED),
        record(2, 1, "A/IMG_1.AAE", FileKind.SIDECAR),
    ]

    planned = plan_sidecars([rated], records, kept={1})

    assert planned.sidecars == {PurePosixPath("A/IMG_1.HEIC.xmp"): rating_packet(2)}
    assert planned.own_sidecar == ()


# --- what is found on disk -----------------------------------------------------------------


def test_generated_sidecars_finds_exactly_the_packets_beside_catalogued_files(
    tmp_path: Path,
) -> None:
    records = [
        record(1, 1, "A/S1.RAF", FileKind.RAW),
        record(2, 1, "A/S1.JPG", FileKind.RENDERED),
        record(3, 1, "A/S1.JPG.xmp", FileKind.SIDECAR),  # the camera's, catalogued
        record(4, 2, "A/S2.JPG", FileKind.RENDERED),
        record(5, 3, "A/S3.JPG", FileKind.RENDERED),
    ]
    folder = tmp_path / "roll"
    (folder / "A").mkdir(parents=True)
    (folder / "A/S1.RAF.xmp").write_bytes(rating_packet(3))  # ours
    (folder / "A/S1.JPG.xmp").write_bytes(rating_packet(3))  # catalogued: never ours
    (folder / "A/S2.JPG.xmp").write_bytes(rating_packet(5) + b" ")  # other bytes
    (folder / "A/S9.JPG.xmp").write_bytes(rating_packet(2))  # beside no catalogued file
    (folder / "A/S3.JPG.xmp").mkdir()  # not a file

    assert generated_sidecars(folder, records) == {PurePosixPath("A/S1.RAF.xmp"): 3}
    assert generated_sidecars(tmp_path / "absent", records) == {}


def test_a_link_to_a_packet_is_not_a_generated_sidecar(tmp_path: Path) -> None:
    records = [record(1, 1, "S1.JPG", FileKind.RENDERED)]
    elsewhere = tmp_path / "packet.xmp"
    elsewhere.write_bytes(rating_packet(4))
    folder = tmp_path / "roll"
    folder.mkdir()
    (folder / "S1.JPG.xmp").symlink_to(elsewhere)

    assert generated_sidecars(folder, records) == {}
