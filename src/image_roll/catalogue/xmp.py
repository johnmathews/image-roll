"""The XMP sidecars that carry a kept shot's stars to Immich (ADR-0022).

Promote writes ``<file>.<ext>.xmp`` beside each RAW, rendered and video file of a kept
shot with stars, in the outbox copy only. immich-go v0.32.0 sends that file with its
image as Immich's ``sidecarData``, and Immich reads ``xmp:Rating`` from it.

The sidecars are not catalogued. Promote and the archive recognise one by its name, a
catalogued file's path plus ``.xmp``, and by its bytes, which are exactly one of the five
packets :func:`rating_packet` gives. Promote and upload do not import each other, so the
rules they share live here, beside the catalogue's other knowledge of files.
"""

from __future__ import annotations

import stat
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from image_roll.catalogue.models import (
    MAX_RATING,
    MIN_RATING,
    FileKind,
    FileRecord,
    Shot,
    ShotShape,
    is_rating,
)

#: What a generated sidecar's name ends in: ``DSCF0001.RAF`` gets ``DSCF0001.RAF.xmp``.
SUFFIX = ".xmp"

#: The kinds of file that get a sidecar: the ones immich-go uploads as assets.
_RATED_KINDS: frozenset[FileKind] = frozenset({FileKind.RAW, FileKind.RENDERED, FileKind.VIDEO})

#: The packet, with ``{rating}`` for the stars. One ``rdf:Description`` holding only
#: ``xmp:Rating``: exiftool reads it back as the rating and validates it, and immich-go's
#: parser (``internal/exif/sidecars/xmpsidecar``) reads it without an error. Nothing in it
#: names a tool or a time, so the same stars always give the same bytes.
_PACKET = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<x:xmpmeta xmlns:x="adobe:ns:meta/">\n'
    ' <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n'
    '  <rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/">\n'
    "   <xmp:Rating>{rating}</xmp:Rating>\n"
    "  </rdf:Description>\n"
    " </rdf:RDF>\n"
    "</x:xmpmeta>\n"
)


def rating_packet(rating: int) -> bytes:
    """The sidecar for ``rating`` stars, as promote writes it.

    Stars that are not a whole number from 1 to 5 are a fault in the caller: ``ValueError``.
    """
    if not is_rating(rating):
        raise ValueError(
            f"a rating is a whole number from {MIN_RATING} to {MAX_RATING}, not {rating!r}"
        )
    return _PACKET.format(rating=rating).encode()


_PACKETS: Mapping[bytes, int] = {
    rating_packet(rating): rating for rating in range(MIN_RATING, MAX_RATING + 1)
}
_PACKET_SIZE = len(next(iter(_PACKETS)))


def rating_of(content: bytes) -> int | None:
    """The stars in ``content`` when it is exactly a packet promote writes, else ``None``."""
    return _PACKETS.get(content)


def sidecar_path(rel_path: PurePosixPath) -> PurePosixPath:
    """Where the sidecar of the file at ``rel_path`` goes: beside it, ``<name>.xmp``."""
    return rel_path.with_name(rel_path.name + SUFFIX)


@dataclass(frozen=True, slots=True)
class StarPlan:
    """The sidecars an approved roll's outbox folder holds, and the stars it cannot send."""

    #: Each sidecar by its path in the roll folder, with its bytes.
    sidecars: Mapping[PurePosixPath, bytes] = field(default_factory=dict)
    #: The rated keepers that hold an XMP of their own, so get no sidecar, in the order given.
    own_sidecar: tuple[Shot, ...] = ()


def plan_sidecars(
    shots: Sequence[Shot], records: Sequence[FileRecord], kept: Collection[int]
) -> StarPlan:
    """The sidecars for the kept shots in ``kept`` that hold stars.

    Each RAW, rendered and video file of such a shot gets one, except a Live Photo's
    video, which Immich stores as a hidden part of the photo. A shot that holds a
    catalogued ``.xmp`` of its own gets none: immich-go sends one sidecar per file, and
    ours would take the place of the camera's in Immich.
    """
    by_shot: dict[int, list[FileRecord]] = {}
    for record in records:
        by_shot.setdefault(record.shot_id, []).append(record)
    sidecars: dict[PurePosixPath, bytes] = {}
    own: list[Shot] = []
    for shot in shots:
        if shot.id not in kept or shot.rating is None:
            continue
        files = by_shot.get(shot.id, [])
        if any(_is_xmp(record) for record in files):
            own.append(shot)
            continue
        packet = rating_packet(shot.rating)
        for record in files:
            if _gets_sidecar(shot, record):
                sidecars[sidecar_path(record.rel_path)] = packet
    return StarPlan(sidecars=sidecars, own_sidecar=tuple(own))


def generated_sidecars(folder: Path, records: Sequence[FileRecord]) -> dict[PurePosixPath, int]:
    """The sidecars promote wrote that are in ``folder``, a copy of the roll, with their stars.

    Only a regular file at ``<a catalogued file's path>.xmp`` that is no catalogued file
    itself, and holds exactly one of the five packets, is one. Anything else at such a
    name, a link included, is not: it is never taken for promote's own.
    """
    catalogued = {record.rel_path for record in records}
    found: dict[PurePosixPath, int] = {}
    for record in records:
        if record.kind not in _RATED_KINDS:
            continue
        name = sidecar_path(record.rel_path)
        if name in catalogued:
            continue
        rating = _packet_at(folder.joinpath(*name.parts))
        if rating is not None:
            found[name] = rating
    return found


def _packet_at(path: Path) -> int | None:
    """The stars in the file at ``path`` when it is a regular file that holds a packet."""
    try:
        status = path.lstat()
        if not stat.S_ISREG(status.st_mode) or status.st_size != _PACKET_SIZE:
            return None
        return rating_of(path.read_bytes())
    except OSError:
        return None


def _is_xmp(record: FileRecord) -> bool:
    return record.kind is FileKind.SIDECAR and record.rel_path.suffix.lower() == SUFFIX


def _gets_sidecar(shot: Shot, record: FileRecord) -> bool:
    if record.kind not in _RATED_KINDS:
        return False
    return not (shot.shape is ShotShape.LIVE_PHOTO and record.kind is FileKind.VIDEO)
