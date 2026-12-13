"""Read the progress records for the app: stalled runs, the ETA, and whether the card is free.

``GET /api/progress`` calls :func:`read_progress`. The web app and the commands
run as the same user, perhaps in different containers, so nothing here relies
on process ids: a run's liveness is read from its record's ``updated_at``.
``docs/api.md`` §4.11.
"""

from __future__ import annotations

import json
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from image_roll.progress.record import (
    Phase,
    ProgressRecord,
    RunKind,
    eta_seconds,
    is_expired,
    is_stalled,
)


@dataclass(frozen=True, slots=True)
class RunProgress:
    """One run as the app sees it."""

    record: ProgressRecord
    stalled: bool
    eta_seconds: int | None
    #: ``None`` for an analysis: it is about no card.
    card_removable: bool | None

    def as_json(self) -> dict[str, Any]:
        return {
            **self.record.as_json(),
            "stalled": self.stalled,
            "eta_seconds": self.eta_seconds,
            "card_removable": self.card_removable,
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
            card_removable=None
            if record.kind is RunKind.ANALYSIS
            else _card_removable(record, analyses),
        )
        for record in records
    ]


def _card_removable(ingest: ProgressRecord, analyses: list[ProgressRecord]) -> bool:
    """Whether the card script has unmounted the card this ingest read.

    The script runs the ingest, unmounts the card, then runs the analysis
    (``deploy/bin/image-roll-ingest-card``). So an analysis of the ingest's roll,
    or any analysis that started after the ingest ended, means the card is out
    of use. After a failed ingest the script runs no analysis, so nothing says so.
    """
    if ingest.phase is not Phase.FINISHED or ingest.ended_at is None:
        return False
    ended = ingest.ended_at
    return any(
        (ingest.roll is not None and analysis.roll == ingest.roll) or analysis.started_at >= ended
        for analysis in analyses
    )
