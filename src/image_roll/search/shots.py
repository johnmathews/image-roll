"""How a shot search reads its query (``docs/api.md`` §4.14).

A query that is one word of :data:`WORDS` finds by that word alone: a reason a tile
shows, a state, the suggested pick or a video. Any other query is free text, matched
against the names of a shot's files, its camera and its capture time. Nothing here
assumes a camera: the text is compared with what the catalogue stores.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from image_roll.analysis.composition import REASON_CUT_OFF
from image_roll.analysis.depth import REASON_FLAT as REASON_FLAT_DEPTH
from image_roll.analysis.depth import REASON_SOFTER_LAYER
from image_roll.analysis.detection import REASON_CLUTTERED
from image_roll.analysis.eyes import REASON_EYES_CLOSED
from image_roll.analysis.scoring import REASON_BLURRY, REASON_DUPLICATE
from image_roll.analysis.signals import REASON_HIGHLIGHTS, REASON_SHADOWS, REASON_SOFT
from image_roll.catalogue.analysis_models import Suggestion
from image_roll.catalogue.models import ShotShape
from image_roll.catalogue.store import REASON_COUNT_OPENS, ShotMatch

#: The shortest query that finds anything, in characters.
MIN_QUERY = 2
#: The longest query taken, in characters.
MAX_QUERY = 200
#: The most shots one answer lists. ``count`` counts them all.
SHOWN = 200


#: The states of a shot, as the contact sheet has them (``docs/api.md`` §4.14 item 8).
KEPT = "kept"
REJECTED = "rejected"
NOT_VIEWED = "not_viewed"
#: No state of a shot, but a word that finds both kinds that are not kept in a roll under review.
UNDECIDED = "undecided"

#: A year, then optionally the rest of a date and a time: the start of a capture time.
_CAPTURED = re.compile(r"\d{4}(?:-[\d-]*(?:[ t][\d:.]*)?)?")
#: An hour and a colon, then optionally minutes and seconds: the start of a time of day.
_CLOCK = re.compile(r"(\d{1,2})(:[\d:.]*)")


class Kind(StrEnum):
    """What a word of :data:`WORDS` finds by."""

    REASON = "reason"
    STATE = "state"
    PICK = "pick"
    VIDEO = "video"


@dataclass(frozen=True, slots=True)
class Word:
    """A query that finds by one fact of a shot."""

    kind: Kind
    #: What the answer's ``matched`` says, as the panel shows it.
    label: str
    #: The reason, or the state, the word stands for.
    value: str
    #: The reason may carry a count after it: "Eyes closed (2 of 5 faces)".
    counted: bool = False

    def match(self) -> ShotMatch:
        """What the catalogue is asked. A state is worked out after it answers."""
        if self.kind is Kind.REASON:
            return ShotMatch(reason=self.value, reason_counted=self.counted)
        if self.kind is Kind.PICK:
            return ShotMatch(suggestion=Suggestion.PICK, has_company=True)
        if self.kind is Kind.VIDEO:
            return ShotMatch(shape=ShotShape.VIDEO)
        return ShotMatch()

    def names(self, reason: str) -> bool:
        """Whether a reason a tile shows is this word's, with its count when it may have one."""
        if reason == self.value:
            return True
        return self.counted and reason.startswith(f"{self.value}{REASON_COUNT_OPENS}")


def _words() -> dict[str, Word]:
    reasons: Mapping[str, Sequence[str]] = {
        REASON_BLURRY: ("blurry",),
        REASON_SOFT: ("soft",),
        REASON_DUPLICATE: ("exact duplicate", "duplicate"),
        REASON_HIGHLIGHTS: ("highlights clipped", "highlights", "clipped"),
        REASON_SHADOWS: ("shadows crushed", "shadows", "crushed"),
        REASON_CUT_OFF: ("subject cut off", "cut off"),
        REASON_CLUTTERED: ("cluttered", "clutter"),
        REASON_FLAT_DEPTH: ("flat depth", "flat"),
        REASON_SOFTER_LAYER: ("subject in a softer layer", "softer layer", "soft layer"),
    }
    words = {
        typed: Word(Kind.REASON, reason, reason)
        for reason, spellings in reasons.items()
        for typed in spellings
    }
    # Closed eyes names a count of faces when it judged several (``analysis.md`` §4.2).
    for typed in ("eyes closed", "closed eyes", "eyes"):
        words[typed] = Word(Kind.REASON, REASON_EYES_CLOSED, REASON_EYES_CLOSED, counted=True)
    # Two words, matched whole: "viewed" or "not" alone is free text.
    for state in (KEPT, REJECTED, NOT_VIEWED, UNDECIDED):
        typed = state.replace("_", " ")
        words[typed] = Word(Kind.STATE, typed.capitalize(), state)
    # The tile's word, and the one it had before. A shot alone in its group has no tag.
    words["suggested"] = words["pick"] = Word(Kind.PICK, "Suggested", "pick")
    words["video"] = words["videos"] = Word(Kind.VIDEO, "Video", "video")
    return words


#: Every word that finds by one fact, in lower case, and what it stands for.
WORDS: Mapping[str, Word] = _words()


@dataclass(frozen=True, slots=True)
class Query:
    """A shot query as typed: trimmed, in lower case, each run of spaces one space."""

    text: str
    word: Word | None

    def match(self) -> ShotMatch:
        """What the catalogue is asked for this query."""
        if self.word is not None:
            return self.word.match()
        captured = self.text.replace(" ", "t") if _CAPTURED.fullmatch(self.text) else None
        clock = _CLOCK.fullmatch(self.text)
        return ShotMatch(
            text=self.text,
            captured=captured,
            clock=None if clock is None else f"{int(clock[1]):02d}{clock[2]}",
        )

    def shows(self, reasons: Sequence[str], state: str, *, under_review: bool) -> bool:
        """Whether a shot the catalogue found shows what the word names.

        The catalogue finds every shot whose signals gave a reason, and a tile leaves
        some out (``analysis.md`` §5.1). It cannot know a state, which needs the rule its
        roll was approved with. So both are checked here, against what the shot shows.
        ``under_review`` is whether its roll is: "undecided" finds nothing in any other.
        """
        if self.word is None:
            return True
        if self.word.kind is Kind.REASON:
            return any(self.word.names(reason) for reason in reasons)
        if self.word.value == UNDECIDED:
            return under_review and state != KEPT
        if self.word.kind is Kind.STATE:
            return state == self.word.value
        return True


def read_query(raw: str) -> Query | None:
    """The query, or ``None`` when it is under :data:`MIN_QUERY` characters."""
    text = " ".join(raw.split()).lower()
    if len(text) < MIN_QUERY:
        return None
    return Query(text=text, word=WORDS.get(text))
