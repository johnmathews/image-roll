"""Scoring: the tuning file, the sharpness scales, the weighted score, ranking and suggestions.

``rank_group`` is a pure function over stored readings and the roll's
:class:`RollScales`, so a re-rank opens no image. ``docs/analysis.md`` §5
states the rules and the file's keys, and ADR-0025 why sharpness ranks on a
scale of its roll. Subject sharpness ranks on a scale of its own, built the same way.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from image_roll.analysis.errors import TuningFileError
from image_roll.analysis.eyes import CLOSED_EYES
from image_roll.analysis.grouping import HASH_BITS
from image_roll.analysis.model_passes import DEFAULT_MODEL_SIGNALS, readings_of
from image_roll.analysis.signals import DEFAULT_SIGNALS, REASON_SOFT, SHARPNESS, Weighted
from image_roll.analysis.subject import SUBJECT_SHARPNESS
from image_roll.catalogue.analysis_models import ShotRanking, SignalValue, Suggestion

REASON_BLURRY = "Blurry"
REASON_DUPLICATE = "Exact duplicate"

_WEIGHTS = "weights"
_BLUR_FLOOR = "blur_floor"
_BURST_GAP = "burst_gap_seconds"
_SIMILAR_DISTANCE = "similar_distance"
_LOOK_ALIKE = "look_alike_similarity"
_KEYS = (_WEIGHTS, _BLUR_FLOOR, _BURST_GAP, _SIMILAR_DISTANCE, _LOOK_ALIKE)

#: Every signal the tuning file weighs, cheap and model: their names are its legal weights. A
#: model pass contributes each reading it can give, so a pass of several readings weighs each.
TUNED_SIGNALS: tuple[Weighted, ...] = (*DEFAULT_SIGNALS, *readings_of(DEFAULT_MODEL_SIGNALS))

DEFAULT_BLUR_FLOOR = 0.05
DEFAULT_BURST_GAP_SECONDS = 2.0
DEFAULT_SIMILAR_DISTANCE = 8
#: CLIP's cosine at which John marked 43 of 44 merges right on the measured roll, the loosest
#: threshold measured (``docs/analysis.md`` §3).
DEFAULT_LOOK_ALIKE_SIMILARITY = 0.951


@dataclass(frozen=True, slots=True)
class Tuning:
    """Everything a person tunes: the contents of ``Settings.weights_file``."""

    #: One weight of 0 or more per signal name.
    weights: Mapping[str, float]
    #: A frame whose absolute sharpness score is below this is a suggested skip.
    blur_floor: float = DEFAULT_BLUR_FLOOR
    #: The largest gap between neighbouring frames of one burst.
    burst_gap_seconds: float = DEFAULT_BURST_GAP_SECONDS
    #: The largest difference-hash distance that merges two shots into one group.
    similar_distance: int = DEFAULT_SIMILAR_DISTANCE
    #: The smallest cosine similarity of two shots' embeddings that merges their groups.
    look_alike_similarity: float = DEFAULT_LOOK_ALIKE_SIMILARITY

    def as_json(self) -> dict[str, Any]:
        return {
            _WEIGHTS: dict(self.weights),
            _BLUR_FLOOR: self.blur_floor,
            _BURST_GAP: self.burst_gap_seconds,
            _SIMILAR_DISTANCE: self.similar_distance,
            _LOOK_ALIKE: self.look_alike_similarity,
        }


def default_tuning(signals: Sequence[Weighted] = TUNED_SIGNALS) -> Tuning:
    """The tuning a new dataset starts with."""
    return Tuning(weights={signal.name: signal.default_weight for signal in signals})


def load_tuning(path: Path, signals: Sequence[Weighted] = TUNED_SIGNALS) -> Tuning:
    """Read the tuning file, writing it with the defaults first when it is missing.

    A key left out keeps its default. Anything else unusable raises
    :class:`TuningFileError`: the file is never repaired or overwritten.
    """
    if not path.exists():
        defaults = default_tuning(signals)
        save_tuning(path, defaults, signals)
        return defaults
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise _unusable(path, f"it could not be read ({error})") from error
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise _unusable(path, f"it is not valid JSON ({error})") from error
    return _from_json(path, data, signals)


def save_tuning(path: Path, tuning: Tuning, signals: Sequence[Weighted] = TUNED_SIGNALS) -> None:
    """Check ``tuning`` and write it to ``path`` in one step, so no reader sees half a file."""
    checked = _from_json(path, tuning.as_json(), signals)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(json.dumps(checked.as_json(), indent=2) + "\n", encoding="utf-8")
        temporary.replace(path)
    except OSError as error:
        with suppress(OSError):
            temporary.unlink(missing_ok=True)
        raise TuningFileError(
            f"Couldn't write the tuning file {path}: {error}.",
            hint="Check that this user can write to the folder and that the disk has space.",
        ) from error


def _from_json(path: Path, data: object, signals: Sequence[Weighted]) -> Tuning:
    if not isinstance(data, dict):
        raise _unusable(path, "it must hold one JSON object with the keys " + ", ".join(_KEYS))
    unknown = sorted(str(key) for key in data if key not in _KEYS)
    if unknown:
        raise _unusable(
            path, f"it has the unknown key {unknown[0]!r}. The keys are {', '.join(_KEYS)}"
        )
    known = {signal.name: signal.default_weight for signal in signals}
    given = data.get(_WEIGHTS, {})
    if not isinstance(given, dict):
        raise _unusable(path, f"{_WEIGHTS!r} must be an object of signal names and numbers")
    for name, weight in given.items():
        if name not in known:
            raise _unusable(
                path,
                f"{_WEIGHTS!r} names the unknown signal {name!r}. The signals are "
                f"{', '.join(known)}",
            )
        if not _is_number(weight) or weight < 0:
            raise _unusable(
                path, f"the weight of {name!r} is {weight!r}. A weight is a number of 0 or more"
            )
    blur_floor = data.get(_BLUR_FLOOR, DEFAULT_BLUR_FLOOR)
    if not _is_number(blur_floor) or not 0 <= blur_floor <= 1:
        raise _unusable(
            path,
            f"{_BLUR_FLOOR!r} is {blur_floor!r}. It is an absolute sharpness score from 0 to 1",
        )
    burst_gap = data.get(_BURST_GAP, DEFAULT_BURST_GAP_SECONDS)
    if not _is_number(burst_gap) or burst_gap < 0:
        raise _unusable(
            path, f"{_BURST_GAP!r} is {burst_gap!r}. It is a number of seconds, 0 or more"
        )
    distance = data.get(_SIMILAR_DISTANCE, DEFAULT_SIMILAR_DISTANCE)
    if type(distance) is not int or not 0 <= distance <= HASH_BITS:
        raise _unusable(
            path,
            f"{_SIMILAR_DISTANCE!r} is {distance!r}. It is a whole number from 0 to {HASH_BITS}",
        )
    look_alike = data.get(_LOOK_ALIKE, DEFAULT_LOOK_ALIKE_SIMILARITY)
    if not _is_number(look_alike) or not 0 <= look_alike <= 1:
        raise _unusable(
            path,
            f"{_LOOK_ALIKE!r} is {look_alike!r}. It is a cosine similarity from 0 to 1",
        )
    return Tuning(
        weights={name: float(given.get(name, default)) for name, default in known.items()},
        blur_floor=float(blur_floor),
        burst_gap_seconds=float(burst_gap),
        similar_distance=distance,
        look_alike_similarity=float(look_alike),
    )


def _is_number(value: object) -> bool:
    """A finite JSON number. ``true`` and ``false`` are not numbers here."""
    return type(value) in (int, float) and math.isfinite(value)  # type: ignore[arg-type]


def _unusable(path: Path, why: str) -> TuningFileError:
    return TuningFileError(
        f"Couldn't use the tuning file {path}: {why}.",
        hint="Fix that value in the file, or delete the file and image-roll writes a new one "
        "with the defaults on the next run.",
    )


@dataclass(frozen=True, slots=True)
class Candidate:
    """What ranking needs to know about one shot of a group."""

    shot_id: int
    #: The shot's stored readings. Empty for a shot with no preview.
    signals: tuple[SignalValue, ...] = ()
    proxy_digest: str | None = None


#: The roll percentiles of log sharpness between which the scale is a straight line.
SPREAD_PERCENTILES = (5.0, 95.0)
#: The share of the scale left at each end for the frames beyond those percentiles. The low
#: percentile lands on this score and the high one on 1 minus it.
TAIL = 0.15
#: The narrowest spread the line takes, in natural log of the variance: a factor of 4. A roll
#: whose frames lie closer together than that (one shot, one burst) is not stretched further.
MIN_SPREAD = math.log(4.0)


@dataclass(frozen=True, slots=True)
class SharpnessScale:
    """Where a roll's sharpness readings lie, so that ranking can spread them out.

    The relative score of a Laplacian variance ``v`` is read on ``x = ln(1 + v)``.
    From ``low`` to ``high`` it is a straight line from :data:`TAIL` to
    ``1 - TAIL``, so 10% more detail counts the same anywhere in the roll's
    middle. Beyond them it bends toward 0 or 1 without reaching it, with no
    kink, so the roll's softest and sharpest frames keep their order. Build one
    with :func:`sharpness_scale`. ``docs/analysis.md`` §5.2.
    """

    #: ``ln(1 + v)`` at the roll's 5th percentile, and at its 95th. ``high`` is above ``low``.
    low: float
    high: float

    def relative(self, value: float) -> float:
        """The variance ``value`` on this roll's scale, from 0 to 1 where 1 is sharpest."""
        position = math.log1p(max(value, 0.0))
        slope = (1.0 - 2.0 * TAIL) / (self.high - self.low)
        if position < self.low:
            return TAIL * math.exp(-slope * (self.low - position) / TAIL)
        if position > self.high:
            return 1.0 - TAIL * math.exp(-slope * (position - self.high) / TAIL)
        return TAIL + slope * (position - self.low)


def sharpness_scale(candidates: Iterable[Candidate], name: str = SHARPNESS) -> SharpnessScale:
    """The scale of a roll's sharpness, from the readings of all its photo shots.

    ``name`` is the reading the scale is built from: the whole frame's sharpness, or the
    subject's (``subject.SUBJECT_SHARPNESS``) from the shots that have a subject.
    Pass every shot of the roll, not one group: a group ranks against its roll.
    A spread narrower than :data:`MIN_SPREAD` is widened about its middle, so a
    roll of one shot, or of identical frames, scores them at 0.5.
    """
    logs = [
        math.log1p(max(signal.value, 0.0))
        for candidate in candidates
        for signal in candidate.signals
        if signal.name == name
    ]
    low, high = (float(x) for x in np.percentile(logs, SPREAD_PERCENTILES)) if logs else (0.0, 0.0)
    if high - low < MIN_SPREAD:
        middle = (low + high) / 2.0
        low, high = middle - MIN_SPREAD / 2.0, middle + MIN_SPREAD / 2.0
    return SharpnessScale(low=low, high=high)


@dataclass(frozen=True, slots=True)
class RollScales:
    """A roll's two sharpness scales: the whole frame's, and the subject's.

    Each is built from its own readings over the whole roll (:func:`roll_scales`), so a
    subject's detail ranks against the roll's other subjects, not against whole frames.
    """

    sharpness: SharpnessScale
    subject: SharpnessScale

    def score(self, signal: SignalValue) -> float:
        """What a reading counts with: a sharpness on its roll's scale, any other its score."""
        if signal.name == SHARPNESS:
            return self.sharpness.relative(signal.value)
        if signal.name == SUBJECT_SHARPNESS:
            return self.subject.relative(signal.value)
        return signal.score


def roll_scales(candidates: Iterable[Candidate]) -> RollScales:
    """Both sharpness scales of a roll, from the readings of all its photo shots."""
    shots = list(candidates)
    return RollScales(
        sharpness=sharpness_scale(shots), subject=sharpness_scale(shots, SUBJECT_SHARPNESS)
    )


def rank_group(
    candidates: Sequence[Candidate], tuning: Tuning, scales: RollScales
) -> list[ShotRanking]:
    """Score, rank and mark the shots of one group. Results are in the order given.

    ``candidates`` are in capture order, which breaks a tie. ``scales`` are the
    roll's (:func:`roll_scales`): each sharpness counts toward the score on its
    own, and the blur floor reads the absolute score. A shot with no readings gets
    no score, no rank and no suggestion. The best-ranked frame that is no suggested
    reject is the pick.
    """
    scores = {
        index: _score(candidate, tuning, scales)
        for index, candidate in enumerate(candidates)
        if candidate.signals
    }
    ordered = sorted(scores, key=lambda index: (-scores[index], index))
    rankings: dict[int, ShotRanking] = {}
    better_digests: set[str | None] = set()
    picked = False
    for rank, index in enumerate(ordered, start=1):
        candidate = candidates[index]
        reason = _reject_reason(candidate, tuning, better_digests)
        better_digests.add(candidate.proxy_digest)
        if reason is not None:
            suggestion = Suggestion.REJECT
        elif not picked:
            suggestion, picked = Suggestion.PICK, True
        else:
            suggestion = Suggestion.NONE
        rankings[index] = ShotRanking(
            shot_id=candidate.shot_id,
            rank=rank,
            score=scores[index],
            suggestion=suggestion,
            suggestion_reason=reason,
        )
    return [
        rankings.get(index, ShotRanking(shot_id=candidate.shot_id))
        for index, candidate in enumerate(candidates)
    ]


def _score(candidate: Candidate, tuning: Tuning, scales: RollScales) -> float:
    """The weighted mean of the signal scores, from 0 to 100, with sharpness on the roll's scale."""
    weighted = [
        (tuning.weights.get(signal.name, 0.0), scales.score(signal)) for signal in candidate.signals
    ]
    total = sum(weight for weight, _ in weighted)
    if total <= 0:
        return 0.0
    return round(100.0 * sum(weight * score for weight, score in weighted) / total, 2)


def displayed_reasons(
    signal_reasons: Sequence[str], suggestion_reason: str | None
) -> tuple[str, ...]:
    """The signal reasons a shot shows, given why the ranking suggests a reject.

    Sharpness gives one word, not two. Below the blur floor the ranking says
    "Blurry" (:func:`_reject_reason`, which follows the tuned floor), and the
    signal's "Soft" is dropped. From the floor up to the soft threshold the
    signal's "Soft" stands alone. The boundaries: a score exactly at the floor
    is "Soft", and a score exactly at the soft threshold has neither.
    """
    if suggestion_reason == REASON_BLURRY:
        return tuple(reason for reason in signal_reasons if reason != REASON_SOFT)
    return tuple(signal_reasons)


def _reject_reason(candidate: Candidate, tuning: Tuning, better: set[str | None]) -> str | None:
    """Why this frame is a clear failure, or ``None``. ``better`` holds better-ranked digests.

    "Blurry" reads the absolute sharpness score, never the roll's scale, so a roll
    that is blurred throughout still says so. It reads the subject's when the frame
    has a subject, else the whole frame's (John's call D3 (a) on #76). Closed eyes give
    the reason their stored reading carries ("Eyes closed", or "Eyes closed (2 of 5
    faces)"): the reading has one only when a judged face has its eyes shut
    (``eyes.read_eyes``).
    """
    readings = {signal.name: signal for signal in candidate.signals}
    sharpness = readings.get(SUBJECT_SHARPNESS, readings.get(SHARPNESS))
    if sharpness is not None and sharpness.score < tuning.blur_floor:
        return REASON_BLURRY
    for signal in candidate.signals:
        if signal.name == CLOSED_EYES and signal.reasons:
            return signal.reasons[0]
    if candidate.proxy_digest is not None and candidate.proxy_digest in better:
        return REASON_DUPLICATE
    return None
