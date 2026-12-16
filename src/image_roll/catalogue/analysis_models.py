"""What analysis stores about a roll: groups, per-shot results and signal readings.

These types carry no I/O, like the ones in ``models.py``. The analysis package
builds the drafts, ``Catalogue`` stores them, and the review API reads the
results back. ``docs/catalogue.md`` §10 describes the tables.

Everything here is a **suggestion**. The reviewer's decision is
``Shot.decision``, which analysis never sets.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class GroupKind(StrEnum):
    """How the shots of a group came together."""

    BURST = "burst"  # joined by capture time alone
    SIMILAR = "similar"  # at least one near-duplicate merge joined shots that time kept apart
    SINGLE = "single"  # one shot


class Suggestion(StrEnum):
    """What analysis proposes for a shot. The contact sheet shows it. Nothing acts on it."""

    NONE = "none"
    PICK = "pick"  # the best frame of its group
    REJECT = "reject"  # a clear failure: blurred, or an exact duplicate of a better frame


@dataclass(frozen=True, slots=True)
class SignalValue:
    """One signal's reading of one shot."""

    name: str
    #: The measurement in the signal's own unit, for example a Laplacian variance.
    value: float
    #: The same reading from 0 to 1, where 1 is best, on a fixed scale. Ranking weighs it for
    #: every signal but sharpness, which counts on its roll's scale from ``value``; the blur
    #: floor and "Soft" read this absolute score (``docs/analysis.md`` §5.2).
    score: float
    #: Short reasons in plain words, for example ``Highlights clipped``.
    reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ShotRanking:
    """A shot's place in its group: what a re-rank rewrites."""

    shot_id: int
    #: 1 is the best frame of the group. ``None`` for a shot with no score.
    rank: int | None = None
    #: From 0 to 100. ``None`` for a shot with no preview.
    score: float | None = None
    suggestion: Suggestion = Suggestion.NONE
    #: Why the shot is a suggested reject, in plain words.
    suggestion_reason: str | None = None


@dataclass(frozen=True, slots=True)
class ShotAnalysisDraft:
    """One shot's result, ready to store."""

    shot_id: int
    #: The file the shot was seen through. ``None`` when nothing could be decoded.
    source_file_id: int | None = None
    #: Why there is no preview, in plain words. ``None`` when there is one.
    no_preview_reason: str | None = None
    #: The 64-bit difference hash as 16 hex digits.
    dhash: str | None = None
    #: SHA-256 of the cached preview file. Two shots share it when their previews are identical.
    proxy_digest: str | None = None
    signals: tuple[SignalValue, ...] = ()
    rank: int | None = None
    score: float | None = None
    suggestion: Suggestion = Suggestion.NONE
    suggestion_reason: str | None = None


@dataclass(frozen=True, slots=True)
class AnalysisGroupDraft:
    """A group, ready to store. Its shots are in capture order."""

    kind: GroupKind
    shots: tuple[ShotAnalysisDraft, ...]


@dataclass(frozen=True, slots=True)
class ShotAnalysis:
    """One shot's stored result."""

    shot_id: int
    roll_id: int
    group_id: int
    #: The shot's place in its group in capture order, from 0. Stable across re-ranks.
    position: int
    #: Time zone aware, UTC. A re-rank leaves it alone.
    analysed_at: datetime
    source_file_id: int | None = None
    #: The checksum of the source file, which is the key of the shot's cached proxies.
    source_sha256: str | None = None
    no_preview_reason: str | None = None
    dhash: str | None = None
    proxy_digest: str | None = None
    rank: int | None = None
    score: float | None = None
    suggestion: Suggestion = Suggestion.NONE
    suggestion_reason: str | None = None
    signals: tuple[SignalValue, ...] = ()

    @property
    def has_preview(self) -> bool:
        return self.source_file_id is not None

    @property
    def reasons(self) -> tuple[str, ...]:
        """Every signal's reasons, in the order the signals were measured."""
        return tuple(reason for signal in self.signals for reason in signal.reasons)


@dataclass(frozen=True, slots=True)
class AnalysisGroup:
    """A stored group with its shots' results in capture order."""

    id: int
    roll_id: int
    #: The group's place in the roll, from 0, by its earliest shot.
    position: int
    kind: GroupKind
    shots: tuple[ShotAnalysis, ...]

    @property
    def pick(self) -> ShotAnalysis | None:
        """The suggested pick, when the group has one."""
        return next((shot for shot in self.shots if shot.suggestion is Suggestion.PICK), None)
