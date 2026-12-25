"""Where an original is now: in the inbox, in the library, set aside, or gone.

A file's catalogue row says how far it has come, and a stage that stopped half way can leave
the file one step ahead of its row. :func:`locate_original` reads the row, then looks. It
opens no file and changes nothing.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import assert_never

from image_roll.catalogue.models import FileRecord, Stage
from image_roll.config import Settings


class Place(StrEnum):
    """Where an original was found."""

    INBOX = "inbox"  # its roll's folder under ``00_inbox/``, or ``.incoming/`` before the rename
    LIBRARY = "library"
    SET_ASIDE = "set_aside"
    #: At none of the places its stage names. The row's stage tells a file that was deleted on
    #: purpose (``Stage.DELETED``) from one that is missing.
    GONE = "gone"


@dataclass(frozen=True, slots=True)
class Original:
    """An original's place, and its path unless it is gone."""

    place: Place
    path: Path | None


def locate_original(settings: Settings, roll_name: str, record: FileRecord) -> Original:
    """Where the original of ``record``, a file of the roll ``roll_name``, is now.

    Only a regular file at a place its stage names counts, never a link. Its
    size and content are not checked: a caller that must have these exact bytes
    compares them with the row. Read the row just before the call, because the
    archive and the close move files.

    ``GONE`` says only that no file stands there now. An unmounted dataset looks
    the same, so nothing may be deleted, or recorded as lost, on this answer.
    Raises ``OSError`` when the disk does not say whether the file is there.
    """
    for place, path in _candidates(settings, roll_name, record):
        if _is_file(path):
            return Original(place, path)
    return Original(Place.GONE, None)


def _candidates(
    settings: Settings, roll_name: str, record: FileRecord
) -> Iterator[tuple[Place, Path]]:
    """The places a file at this stage can be, the likeliest first.

    ``image_roll.ingest.run._places`` lists the same for a row of its own type,
    and a test holds the two together.
    """
    inbox = settings.inbox.joinpath(roll_name, *record.rel_path.parts)
    # The inbox again last: an ingest can rename the folder between the first two looks.
    in_roll = [
        (Place.INBOX, inbox),
        (Place.INBOX, settings.incoming.joinpath(roll_name, *record.rel_path.parts)),
        (Place.INBOX, inbox),
    ]
    aside = (Place.SET_ASIDE, settings.rejected.joinpath(roll_name, *record.rel_path.parts))
    match record.stage:
        case Stage.INBOX | Stage.PROMOTED | Stage.UPLOADED:
            yield from in_roll
        case Stage.ARCHIVED:
            if record.library_path is not None:
                yield Place.LIBRARY, settings.library.joinpath(*record.library_path.parts)
            yield from in_roll  # until the close removes the inbox copy
        case Stage.REJECTED:
            yield from in_roll
            yield aside  # a close renamed the folder and stopped before the catalogue knew
        case Stage.SET_ASIDE:
            yield aside
        case Stage.DELETED:
            return
        case _:
            assert_never(record.stage)


def _is_file(path: Path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False
