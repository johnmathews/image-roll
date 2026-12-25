"""What the preset check found, as the file the app's page is drawn from.

``check.json`` is written whole and renamed into place after every photo, so a reader sees one
state or the next and never half of one. It names only pictures that are already on the disk,
and a picture's name never comes to stand for another picture (:mod:`image_roll.presets.files`).

A second small file says that a check is running. Its time is written by the same machine that
reads it, so a check that was killed stops counting as running after :data:`GONE_AFTER`.
"""

from __future__ import annotations

import json
import threading
import unicodedata
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from image_roll.config import Settings
from image_roll.lut.files import write_whole
from image_roll.lut.own_change import Change
from image_roll.lut.validate import Score, Tally, Verdict, limits
from image_roll.presets.errors import PresetCheckError

#: 1 judged every preset by one LUT for the camera, and 2 by a LUT alone.
_FORMAT = 3
_RECORD = "check.json"
_ALIVE = "running.json"
#: How often a running check says so, and how long after the last time it counts as gone.
_SAY_SO_EVERY = 10.0
GONE_AFTER = timedelta(seconds=60)

_RUN_AGAIN = "Run the preset check again. It goes on where it was."


class State(StrEnum):
    """What is known of a photo with a preset, or of a preset."""

    PASSES = "passes"
    FAILS = "fails"
    #: This check still has to judge it.
    WAITING = "waiting"
    #: The editor exported no such photo, or not the chart.
    PHOTO_MISSING = "photo_missing"
    CHART_MISSING = "chart_missing"
    #: It could not be judged, and the reason says why.
    NOT_JUDGED = "not_judged"


class Step(StrEnum):
    """What a running check is doing."""

    RENDERING = "rendering"
    FITTING = "fitting"
    JUDGING = "judging"


@dataclass(frozen=True, slots=True)
class KindOff:
    """One kind of colour in the photo and its typical score."""

    name: str
    typical: float
    direction: str


@dataclass(frozen=True, slots=True)
class SpotOff:
    """The place that is furthest off, in shares of the picture."""

    across: float
    down: float
    side: float
    mean: float


@dataclass(frozen=True, slots=True)
class Result:
    """The figures of one photo with one preset, and the key its pictures are found by."""

    key: str
    width: int
    height: int
    #: The two scores, on the one decimal they are judged on.
    typical: float
    worst: float
    #: The share of the photo that was judged, and the shares of that by how far off they are.
    judged: float
    within: float
    seen: float
    over: float
    kinds: tuple[KindOff, ...]
    spot: SpotOff
    #: The photo's own change before the LUT.
    change: Change

    @property
    def state(self) -> State:
        return State.PASSES if Score(self.typical, self.worst).passes else State.FAILS

    @property
    def badly(self) -> bool:
        return Score(self.typical, self.worst).badly

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Result:
        kinds = tuple(KindOff(**each) for each in data["kinds"])
        spot, change = SpotOff(**data["spot"]), Change(**data["change"])
        return cls(**{**data, "kinds": kinds, "spot": spot, "change": change})


@dataclass(frozen=True, slots=True)
class PhotoCheck:
    """One photo with one preset. ``inputs`` stands for the files it was judged from."""

    name: str
    state: State
    inputs: str = ""
    reason: str | None = None
    hint: str | None = None
    result: Result | None = None

    @property
    def badly(self) -> bool:
        """Whether it fails by so much that its preset cannot pass."""
        return self.result is not None and self.result.badly


@dataclass(frozen=True, slots=True)
class PresetCheck:
    """One preset, or what was exported with none when ``name`` is ``None``."""

    id: str
    name: str | None
    photos: tuple[PhotoCheck, ...]
    #: What is worth knowing about its LUT, whatever the verdict.
    remarks: tuple[str, ...] = ()
    #: Why no photo of it could be judged. There is always one when nothing waits any more.
    reason: str | None = None
    hint: str | None = None

    @property
    def unjudged(self) -> int:
        """How many of its photos have no figures."""
        return sum(photo.result is None for photo in self.photos)

    @property
    def tally(self) -> Tally:
        states = [photo.state for photo in self.photos]
        passing, failing, waiting = (
            states.count(each) for each in (State.PASSES, State.FAILS, State.WAITING)
        )
        return Tally(
            passing,
            failing,
            len(states) - passing - failing - waiting,
            waiting,
            badly=any(photo.badly for photo in self.photos),
        )

    @property
    def verdict(self) -> Verdict | None:
        return self.tally.verdict

    @property
    def state(self) -> State:
        """The verdict, or why there is none. ``PHOTO_MISSING`` is a photo's alone."""
        if (verdict := self.verdict) is not None:
            return State(verdict.value)
        states = {photo.state for photo in self.photos}
        for state in (State.WAITING, State.CHART_MISSING):
            if state in states:
                return state
        return State.NOT_JUDGED


@dataclass(frozen=True, slots=True)
class Stopped:
    """Why a check ended before it was done."""

    message: str
    hint: str | None


@dataclass(frozen=True, slots=True)
class Check:
    """One run of the check, as far as it got."""

    started: datetime
    finished: datetime | None = None
    stopped: Stopped | None = None
    presets: tuple[PresetCheck, ...] = field(default=())

    @property
    def keys(self) -> set[str]:
        """The keys of every result this check shows."""
        return {
            photo.result.key
            for preset in self.presets
            for photo in preset.photos
            if photo.result is not None
        }


def shown(name: str) -> str:
    """A file or folder name as it is shown: one line, with nothing in it that hides or turns text.

    A name is whatever its maker typed. One that is not text at all would stop the JSON.
    """
    return "".join(
        "\ufffd" if unicodedata.category(each) in {"Cc", "Cf", "Cs", "Co", "Zl", "Zp"} else each
        for each in unicodedata.normalize("NFC", name)
    )


def write_check(settings: Settings, check: Check) -> None:
    content = {"format": _FORMAT, "limits": limits(), **asdict(check)}
    for name in ("started", "finished"):
        moment = getattr(check, name)
        content[name] = None if moment is None else moment.isoformat()
    path = settings.preset_check / _RECORD
    write_whole(path, [json.dumps(content, indent=1), "\n"], failure=PresetCheckError)


def read_check(settings: Settings) -> Check | None:
    """The last check, or ``None`` when there was none."""
    path = settings.preset_check / _RECORD
    try:
        data: Any = json.loads(path.read_text(encoding="utf-8"))
        if data["format"] != _FORMAT:
            raise ValueError("another version of image-roll wrote it")
        if data["limits"] != limits():
            raise ValueError("its verdicts are by other limits than those of now")
        return Check(
            _moment(data["started"]),
            None if data["finished"] is None else _moment(data["finished"]),
            None if data["stopped"] is None else Stopped(**data["stopped"]),
            tuple(_preset_in(each) for each in data["presets"]),
        )
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise PresetCheckError(
            f"The results of the preset check in {path} cannot be read: {error}.",
            hint=_RUN_AGAIN,
        ) from error


def _preset_in(data: dict[str, Any]) -> PresetCheck:
    photos = tuple(_photo_in(each) for each in data["photos"])
    return PresetCheck(**{**data, "photos": photos, "remarks": tuple(data["remarks"])})


def _photo_in(data: dict[str, Any]) -> PhotoCheck:
    result = None if data["result"] is None else Result.from_json(data["result"])
    return PhotoCheck(**{**data, "state": State(data["state"]), "result": result})


def _moment(text: str) -> datetime:
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError(f"{text} has no time zone")
    return moment


# --- whether a check runs --------------------------------------------------------------------


class Alive:
    """Says every few seconds that the check is still running, and what it does."""

    def __init__(self, settings: Settings) -> None:
        self._path = settings.preset_check / _ALIVE
        self._step = Step.RENDERING
        self._ended = threading.Event()
        # A signal can come while this thread writes, and what it runs ends the writing.
        self._writing = threading.RLock()

    def step(self, step: Step) -> None:
        self._step = step
        self._say_so()

    def _say_so(self) -> None:
        with self._writing:
            if self._ended.is_set():
                return
            content = {"at": datetime.now(UTC).isoformat(), "step": self._step.value}
            # A check goes on when nobody can be told that it does.
            with suppress(PresetCheckError):
                write_whole(self._path, [json.dumps(content)], failure=PresetCheckError)

    def _keep_saying_so(self) -> None:
        while not self._ended.wait(_SAY_SO_EVERY):
            self._say_so()

    @contextmanager
    def running(self) -> Iterator[None]:
        self._say_so()
        thread = threading.Thread(target=self._keep_saying_so, daemon=True)
        thread.start()
        try:
            yield
        finally:
            self.end()
            thread.join()

    def end(self) -> None:
        """Say that it no longer runs. A signal ends a run where it is, so it calls this too."""
        self._ended.set()
        with self._writing, suppress(OSError):
            self._path.unlink(missing_ok=True)


def running_step(settings: Settings, now: datetime | None = None) -> Step | None:
    """What a running check is doing, or ``None`` when none runs."""
    try:
        data: Any = json.loads((settings.preset_check / _ALIVE).read_text(encoding="utf-8"))
        since = (now or datetime.now(UTC)) - _moment(data["at"])
        return Step(data["step"]) if abs(since) <= GONE_AFTER else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def left_unfinished(check: Check) -> Stopped | None:
    """Why a check that no longer runs is not done. A killed one could not say so itself."""
    if check.stopped is not None:
        return check.stopped
    if check.finished is None:
        return Stopped("The last preset check stopped before it was done.", _RUN_AGAIN)
    return None
