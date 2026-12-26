"""Group the files of one roll into shots.

A shot is the set of files from one capture: a RAW and its rendered file, a
single still, a Live Photo (still and short video), or a video, each with any
sidecars. ``group_into_shots`` is pure: no I/O, and the same files in any order
give the same shots. Every input file lands in exactly one shot.

Nothing here looks at a device's make or model. The rules use only a file's kind,
folder, stem, capture time and content identifier, and one reads a format name:
an ``.aae`` sidecar with the letter O (:data:`_LETTER_O`).
``docs/shots.md`` §1 states them in full.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Container, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import PurePosixPath

from image_roll.catalogue.models import FileKind, ScannedFile, ShotDraft, ShotShape

#: RAW and rendered files with one stem are one capture when their times are this close.
SAME_CAPTURE_TOLERANCE = timedelta(seconds=2)

#: Which file leads a shot: the rendered still when there is one (it is what analysis
#: looks at), then the RAW, the video, an unknown file, and last a sidecar.
_PRIMARY_ORDER: dict[FileKind, int] = {
    FileKind.RENDERED: 0,
    FileKind.RAW: 1,
    FileKind.VIDEO: 2,
    FileKind.OTHER: 3,
    FileKind.SIDECAR: 4,
}

#: The stem of the ``.aae`` that a photo library's export can write for an edited original:
#: ``IMG_O0901.aae``, with the letter O, beside ``IMG_0901.HEIC``.
_LETTER_O = re.compile(r"(IMG_)O([0-9]+)")

#: A folder and a stem. Two files in the same place may be the same capture.
type _Place = tuple[PurePosixPath, str]


@dataclass(slots=True, eq=False)
class _Group:
    """The files of one shot while it is being built."""

    files: list[ScannedFile]
    #: Set when a video joined a still by content identifier.
    live: bool = False


def group_into_shots(files: Sequence[ScannedFile]) -> list[ShotDraft]:
    """Group a roll's files into shots, ordered by capture time and then key.

    Shots with no capture time come last. See the module docstring for the rules.
    """
    stills: defaultdict[_Place, list[ScannedFile]] = defaultdict(list)
    videos: list[ScannedFile] = []
    sidecars: list[ScannedFile] = []
    others: list[ScannedFile] = []
    for file in files:
        if file.kind in (FileKind.RAW, FileKind.RENDERED):
            stills[_place(file)].append(file)
        elif file.kind is FileKind.VIDEO:
            videos.append(file)
        elif file.kind is FileKind.SIDECAR:
            sidecars.append(file)
        else:
            others.append(file)

    # Rule 1: RAW and rendered files in one place, taken at the same moment.
    groups = [
        _Group(capture) for place in sorted(stills) for capture in _split_by_time(stills[place])
    ]
    # Rule 2: a video joins the still that shares its content identifier.
    unclaimed_videos = _join_live_photos(groups, videos)
    # Rules 3 and 4: every other video and every unknown file is its own shot.
    groups.extend(_Group([file]) for file in (*unclaimed_videos, *others))
    # Rules 5 and 6: sidecars follow their companion.
    groups.extend(_attach_sidecars(groups, sidecars))

    return _to_drafts(groups)


def place_of(rel_path: PurePosixPath) -> _Place:
    """A path's folder and its stem: the file name up to its first dot, leading dots kept.

    Two files in one place may be the same capture, and a sidecar joins a shot in
    its own place. The stem is ``ScannedFile.stem`` for every name that does not
    start with a dot. Keeping the leading dots stops hidden files such as
    ``._IMG_0001.JPG`` from all sharing an empty stem and collapsing into one shot.
    """
    name = rel_path.name
    bare = name.lstrip(".")
    return (rel_path.parent, name[: len(name) - len(bare)] + bare.split(".", 1)[0])


def sidecar_place(rel_path: PurePosixPath, places: Container[_Place]) -> _Place:
    """The place whose shot a sidecar belongs to, given the ``places`` that hold another file.

    That is the sidecar's own place. An ``IMG_O0901.aae`` whose own place holds nothing else
    belongs to the photo ``IMG_0901`` in its folder.
    """
    own = place_of(rel_path)
    named = _LETTER_O.fullmatch(own[1]) if rel_path.suffix.lower() == ".aae" else None
    return own if named is None or own in places else (own[0], named[1] + named[2])


def _stem(file: ScannedFile) -> str:
    return place_of(file.rel_path)[1]


def _place(file: ScannedFile) -> _Place:
    return place_of(file.rel_path)


def _path(file: ScannedFile) -> str:
    return file.rel_path.as_posix()


def _split_by_time(files: Sequence[ScannedFile]) -> list[list[ScannedFile]]:
    """Split one place's stills into captures.

    A capture is the files whose times lie within the tolerance of its earliest
    file. Files with no capture time join the earliest capture.
    """
    timed = [file for file in files if file.metadata.capture_time is not None]
    untimed = [file for file in files if file.metadata.capture_time is None]
    captures: list[list[ScannedFile]] = []
    started = datetime.min
    for file in sorted(timed, key=lambda file: (_time(file), _path(file))):
        if captures and _time(file) - started <= SAME_CAPTURE_TOLERANCE:
            captures[-1].append(file)
        else:
            captures.append([file])
            started = _time(file)
    if not captures:
        return [untimed]
    captures[0].extend(untimed)
    return captures


def _time(file: ScannedFile) -> datetime:
    return file.metadata.capture_time or datetime.max


def _join_live_photos(groups: list[_Group], videos: Sequence[ScannedFile]) -> list[ScannedFile]:
    """Move each video into the group that holds its still, and return the rest.

    A video and a rendered still pair up when they share a non-empty content
    identifier. Within one identifier, a still in the video's own place wins.
    Whatever is left over with that identifier, stills and videos alike, forms
    one shot.
    """
    by_identifier: defaultdict[str, list[ScannedFile]] = defaultdict(list)
    unclaimed: list[ScannedFile] = []
    for video in sorted(videos, key=_path):
        identifier = video.metadata.content_identifier
        if identifier:
            by_identifier[identifier].append(video)
        else:
            unclaimed.append(video)

    for identifier in sorted(by_identifier):
        holders = [group for group in groups if _holds_still(group, identifier)]
        if not holders:
            unclaimed.extend(by_identifier[identifier])
            continue
        paired: list[_Group] = []
        loose: list[ScannedFile] = []
        for video in by_identifier[identifier]:
            place = _place(video)
            partner = next(
                (group for group in holders if any(_place(f) == place for f in group.files)),
                None,
            )
            if partner is None:
                loose.append(video)
            else:
                partner.files.append(video)
                partner.live = True
                paired.append(partner)
        if loose:
            unpaired = [group for group in holders if group not in paired]
            target, *rest = unpaired or holders[:1]
            for group in rest:
                target.files.extend(group.files)
                groups.remove(group)
            target.files.extend(loose)
            target.live = True
    return unclaimed


def _holds_still(group: _Group, identifier: str) -> bool:
    return any(
        file.kind is FileKind.RENDERED and file.metadata.content_identifier == identifier
        for file in group.files
    )


def _attach_sidecars(groups: Sequence[_Group], sidecars: Iterable[ScannedFile]) -> list[_Group]:
    """Add each sidecar to its companion's group. Return new groups for the orphans.

    ``IMG.RAF.xmp`` belongs to the file named ``IMG.RAF`` in its folder. Failing
    that, a sidecar belongs to a group with its stem in its folder, which covers
    ``IMG.xmp`` and ``IMG.AAE``. Failing that too, ``IMG_O0901.aae`` belongs to the
    group of ``IMG_0901`` in its folder.
    """
    by_name: dict[tuple[PurePosixPath, str], _Group] = {}
    by_place: defaultdict[_Place, list[_Group]] = defaultdict(list)
    for group in groups:
        for file in group.files:
            by_name[(file.rel_path.parent, file.rel_path.name)] = group
            if group not in by_place[_place(file)]:
                by_place[_place(file)].append(group)

    orphans: list[_Group] = []
    for sidecar in sorted(sidecars, key=_path):
        folder, name = sidecar.rel_path.parent, sidecar.rel_path.name
        companion = by_name.get((folder, name.rsplit(".", 1)[0]))
        if companion is None:
            candidates = by_place.get(sidecar_place(sidecar.rel_path, by_place))
            if candidates:
                companion = min(candidates, key=_sidecar_preference)
        if companion is None:
            orphans.append(_Group([sidecar]))
        else:
            companion.files.append(sidecar)
    return orphans


def _sidecar_preference(group: _Group) -> tuple[int, datetime, str]:
    """Order for groups that share a stem: best primary kind, then earliest, then path."""
    primary = _ordered(group.files)[0]
    return (
        _PRIMARY_ORDER[primary.kind],
        _capture_time(group.files) or datetime.max,
        _path(primary),
    )


def _ordered(files: Iterable[ScannedFile]) -> list[ScannedFile]:
    """A shot's files with the primary first, then by kind and path."""
    return sorted(files, key=lambda file: (_PRIMARY_ORDER[file.kind], _path(file)))


def _capture_time(ordered: Sequence[ScannedFile]) -> datetime | None:
    return next(
        (f.metadata.capture_time for f in ordered if f.metadata.capture_time is not None), None
    )


def _shape(group: _Group) -> ShotShape:
    kinds = {file.kind for file in group.files}
    if group.live:
        return ShotShape.LIVE_PHOTO
    if FileKind.RAW in kinds and FileKind.RENDERED in kinds:
        return ShotShape.RAW_RENDERED
    if FileKind.RAW in kinds:
        return ShotShape.RAW
    if FileKind.RENDERED in kinds:
        return ShotShape.RENDERED
    if FileKind.VIDEO in kinds:
        return ShotShape.VIDEO
    return ShotShape.OTHER


def _to_drafts(groups: Sequence[_Group]) -> list[ShotDraft]:
    """Turn groups into shots with unique keys, in output order."""
    pending: list[tuple[datetime, str, str, _Group, list[ScannedFile]]] = []
    for group in groups:
        ordered = _ordered(group.files)
        primary = ordered[0]
        key = (primary.rel_path.parent / _stem(primary)).as_posix()
        pending.append(
            (_capture_time(ordered) or datetime.max, _path(primary), key, group, ordered)
        )
    # The earliest capture keeps the plain key. Later shots that would share it get
    # ``~2``, ``~3``, skipping any name that is some other shot's plain key.
    pending.sort(key=lambda item: item[:2])
    plain_keys = {key for _, _, key, _, _ in pending}
    taken: set[str] = set()
    drafts: list[ShotDraft] = []
    for _, _, plain, group, ordered in pending:
        key, number = plain, 2
        while key in taken or (key != plain and key in plain_keys):
            key = f"{plain}~{number}"
            number += 1
        taken.add(key)
        drafts.append(
            ShotDraft(
                key=key,
                shape=_shape(group),
                files=tuple(ordered),
                capture_time=_capture_time(ordered),
                make=next((f.metadata.make for f in ordered if f.metadata.make), None),
                model=next((f.metadata.model for f in ordered if f.metadata.model), None),
            )
        )
    drafts.sort(key=lambda shot: (shot.capture_time or datetime.max, shot.key))
    return drafts
