"""Read the progress records for the app: stalled runs, the ETA, and whether the card is free.

``GET /api/progress`` calls :func:`read_progress`. The web app and the commands
run as the same user, perhaps in different containers, so nothing here relies
on process ids: a run's liveness is read from its record's ``updated_at``.
``docs/api.md`` §4.11.
"""

from __future__ import annotations

import json
import os
import stat
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from image_roll.progress.record import (
    KIND_RULES,
    Phase,
    ProgressRecord,
    RunKind,
    eta_seconds,
    is_expired,
    is_stalled,
)

#: Where the card script mounts a card: ``<CARD_MOUNTS>/card-<device>``. It makes the folder
#: for the mount and removes it after the unmount (``deploy/bin/image-roll-ingest-card``).
CARD_MOUNTS = Path("/run/image-roll")
CARD_PREFIX = "card-"


@dataclass(frozen=True, slots=True)
class RunProgress:
    """One run as the app sees it."""

    record: ProgressRecord
    stalled: bool
    eta_seconds: int | None
    #: ``None`` for a run that reads no card (``KindRules.reads_card``).
    card_removable: bool | None
    #: Whether the card script unmounts this card when the ingest ends. ``None`` as above.
    card_unmounts: bool | None

    def as_json(self) -> dict[str, Any]:
        return {
            **self.record.as_json(),
            "stalled": self.stalled,
            "eta_seconds": self.eta_seconds,
            "card_removable": self.card_removable,
            "card_unmounts": self.card_unmounts,
        }


def read_progress(folder: Path, now: datetime) -> list[RunProgress]:
    """Every run that is going or ended within ``KEPT_FOR``, oldest first.

    An ended record older than that is removed. A file that cannot be read as
    a record is left out and left alone.
    """
    records: list[ProgressRecord] = []
    # A missing folder globs to nothing: no run has written progress yet.
    for path in sorted(folder.glob("*.json")):
        try:
            record = ProgressRecord.from_json(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if is_expired(record, now):
            with suppress(OSError):
                path.unlink()
            continue
        records.append(record)
    records.sort(key=lambda record: (record.started_at, record.run_id))
    analyses = [record for record in records if record.kind is RunKind.ANALYSIS]
    return [
        RunProgress(
            record=record,
            stalled=is_stalled(record, now),
            eta_seconds=eta_seconds(record, now),
            card_removable=_card_removable(record, analyses)
            if KIND_RULES[record.kind].reads_card
            else None,
            card_unmounts=_script_card(record.source_path) is not None
            if KIND_RULES[record.kind].reads_card
            else None,
        )
        for record in records
    ]


def ingest_under_way(folder: Path, now: datetime) -> bool:
    """Whether an ingest is running. One whose record stands still for a minute was killed.

    Only looks: :func:`read_progress` clears away old records too.
    """
    for path in folder.glob("*.json"):
        try:
            record = ProgressRecord.from_json(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if record.kind is RunKind.INGEST and not record.ended and not is_stalled(record, now):
            return True
    return False


def _card_removable(ingest: ProgressRecord, analyses: list[ProgressRecord]) -> bool:
    """Whether the card script has unmounted the card this ingest read.

    The script runs the ingest, unmounts the card whatever the result, then runs
    the analysis unless the ingest failed (``deploy/bin/image-roll-ingest-card``).
    It unmounts only what it mounted, so an ingest of any other path is never
    answered with a yes. For its own card the mount folder answers first
    (:func:`_unmounted`): still there means no, gone means yes. Where this process
    cannot see it, only the analysis of the ingest's roll, or one that started after
    the ingest ended, says yes. Nothing says so for a failed ingest then. When in
    doubt the answer is no.
    """
    card = _script_card(ingest.source_path)
    if card is None or not ingest.ended or ingest.ended_at is None:
        return False
    unmounted = _unmounted(card)
    if unmounted is not None:
        return unmounted
    if ingest.phase is not Phase.FINISHED:
        return False
    ended = ingest.ended_at
    return any(
        (ingest.roll is not None and analysis.roll == ingest.roll) or analysis.started_at >= ended
        for analysis in analyses
    )


def _script_card(source_path: str | None) -> Path | None:
    """The mount folder the card script made for this source, or ``None`` for any other path."""
    if source_path is None:
        return None
    card = Path(source_path)
    if card.parent != CARD_MOUNTS or not card.name.startswith(CARD_PREFIX):
        return None
    return card


def _unmounted(card: Path) -> bool | None:
    """Whether the card script has unmounted the card at ``card``. ``None``: can't tell.

    The script removes the mount folder after the unmount, and ``rmdir`` refuses a
    folder that something is mounted on. So a folder that is gone is an unmounted
    card, as long as the folder it stood in is there: an app in a container sees
    neither.
    """
    try:
        if not stat.S_ISDIR(os.lstat(CARD_MOUNTS).st_mode):
            return None
        os.lstat(card)
    except FileNotFoundError:
        return True if CARD_MOUNTS.is_dir() else None
    except OSError:
        return None
    return False
