"""Model passes: what analysis measures with a model, one model at a time.

The cheap signals (:mod:`image_roll.analysis.signals`) measure each photo shot's 1024 px frame
in the run's single pass over the roll. A model pass comes after that pass, when every preview
exists. It opens its model files through :func:`~image_roll.analysis.models.open_session`,
looks at the cached 2048 px preview of each photo shot that has one, and lets its sessions go
before the next pass opens its own. An analysis so holds one pass's models at a time, and its
peak memory is the largest pass's, not the sum of them all. ``docs/analysis.md`` §4.1.

A :class:`SignalPass` gives any number of named readings per shot, stored and weighted like a
cheap signal's, and may hand a small array per shot, a shared result such as the subject's
mask, to the passes after it in the same run. A :class:`ModelSignal` is its short form: a pass
whose result is one :class:`~image_roll.analysis.signals.Reading`, under the signal's name.
:func:`signal_pass` turns one into the other, and :func:`run_signal_pass` runs a signal pass. A
pass whose result is something else, such as the embedding that grouping reads
(:data:`DEFAULT_LOOK_ALIKES`), is a :class:`ModelPass` of that type, and :func:`run_model_pass`
runs it the same way.
"""

from __future__ import annotations

import gc
from collections.abc import Callable, Iterable, Iterator, Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.aesthetic import Aesthetic
from image_roll.analysis.composition import Composition
from image_roll.analysis.depth import Depth
from image_roll.analysis.detection import Detection
from image_roll.analysis.eyes import ClosedEyes
from image_roll.analysis.grouping import Embedding
from image_roll.analysis.look_alikes import LookAlikes
from image_roll.analysis.models import (
    ModelCheck,
    ModelFile,
    ModelState,
    OnnxSession,
    check_size,
    open_session,
)
from image_roll.analysis.signals import Reading, Weighted
from image_roll.analysis.subject import SubjectSharpness
from image_roll.catalogue.analysis_models import SignalValue

#: The most bytes one shared result may take for one shot: a 64 by 64 map of float32. The
#: subject's mask takes at most 4 KiB (``subject.MASK_EDGE``), so a roll of 900 photos holds
#: under 4 MB of masks (``docs/analysis.md`` §4.1).
SHARED_LIMIT = 16 * 1024

#: One shot's shared results, as a signal pass's measure is given them: it reads those its
#: ``reads`` name, and hands on those its ``gives`` name, with ``shared[name] = array``.
type Shared = MutableMapping[str, NDArray[Any]]
#: What a signal pass's ``load`` returns: it measures one preview, given its shot's shared
#: results, and returns the shot's readings by name.
type Measure = Callable[[Image.Image, Shared], Mapping[str, Reading]]


class SessionOpener(Protocol):
    """How a pass opens a model: :func:`~image_roll.analysis.models.open_session`, or a fake."""

    def __call__(self, file: ModelFile, directory: Path, *, threads: int) -> OnnxSession:
        """An open session for ``file``, run on ``threads`` intra-op threads."""
        ...


class ModelPass[T](Protocol):
    """One look at every photo shot's preview, with one or more models loaded together.

    ``load`` gets one open session for each of ``files``, in that order, and returns the
    function that measures one preview. The pass ends when the run drops that function, and
    whatever the function holds, its sessions included, goes with it. So ``load`` keeps no
    session anywhere else, least of all on the pass itself, where it would outlive the pass
    and hold its memory while the next model loads.
    """

    @property
    def name(self) -> str:
        """The pass's name: the run records its seconds under it."""

    @property
    def files(self) -> tuple[ModelFile, ...]:
        """The model files the pass needs, each pinned in ``models.MODEL_FILES``."""

    def load(self, sessions: Sequence[OnnxSession]) -> Callable[[Image.Image], T]:
        """Ready the pass on its open sessions. The function measures one RGB preview."""


class ModelSignal(Weighted, ModelPass[Reading | None], Protocol):
    """A model pass whose result is a reading, stored and weighted like a cheap signal's.

    A measure that returns ``None`` has nothing to say about that shot (a frame with no face
    to judge, say). The shot then has no reading of the signal, and its score weighs its other
    signals only. It is the short form of a :class:`SignalPass` of one reading under the
    signal's name, which reads and hands on nothing: :func:`signal_pass`.
    """


@runtime_checkable
class SignalPass(Protocol):
    """A model pass that gives named readings, and may read and hand on shared results.

    ``readings`` names every reading the pass can give, with its default weight: the tuning
    file weighs each, and the pass may give no other. ``reads`` names the shared results it
    needs from the passes before it, and ``gives`` those it hands to the passes after it: the
    run refuses an order in which a pass reads what no pass before it gives, before it opens
    anything. A shared result is a small numpy array for one shot, kept in memory for the run
    alone (:data:`SHARED_LIMIT`).

    ``reads_preview`` says whether the pass looks at the preview at all. A pass that measures
    only what the passes before it handed on, as composition reads the subject's mask, says
    no: the run then never opens its shots' previews, and hands its function an empty image,
    0 by 0, in their place (:func:`run_signal_pass`).

    ``load`` gets one open session for each of ``files``, in that order, and returns the
    function that measures one RGB preview, given its shot's shared results. The function
    returns the shot's readings by name, leaving out any it has nothing to say about, and hands
    a result on with ``shared[name] = array``. As for any pass, the function holds the sessions
    and nothing else does.
    """

    @property
    def name(self) -> str:
        """The pass's name: the run records its seconds under it."""

    @property
    def files(self) -> tuple[ModelFile, ...]:
        """The model files the pass needs, each pinned in ``models.MODEL_FILES``."""

    @property
    def readings(self) -> tuple[Weighted, ...]:
        """Every reading the pass can give, in the order they are stored."""

    @property
    def reads(self) -> tuple[str, ...]:
        """The shared results the pass needs from the passes before it."""

    @property
    def gives(self) -> tuple[str, ...]:
        """The shared results the pass hands to the passes after it."""

    @property
    def reads_preview(self) -> bool:
        """Whether the pass looks at the preview. With ``False`` the run opens none for it."""

    def load(self, sessions: Sequence[OnnxSession]) -> Measure:
        """Ready the pass on its open sessions. The function measures one RGB preview."""


#: The model passes an analysis runs, in the order their readings are stored, after the cheap
#: signals'. A pass that reads a shared result comes after the pass that gives it: composition
#: reads the subject's mask, so it follows subject sharpness. The tuning file and
#: ``GET /api/tuning`` list their readings in the same order, the sliders mockup's (John's call
#: D15 on #76) with composition's two after it, then detection's, then depth's, then the
#: aesthetic score. Detection and depth read the subject's mask too, so they follow subject
#: sharpness, beside composition: the sliders list the readings of the subject's place and
#: layers together. The aesthetic pass reads and hands on nothing, so it may run anywhere: it
#: runs last so that every earlier reading keeps its place and its slider, and as each pass's
#: sessions are freed before the next opens, the order moves no peak (NIMA's 586 MiB is under
#: U²-Net's 987 MiB). A roll is analysed only when every file they need is fetched;
#: composition needs none. ``image-roll analyse`` runs them all. The demo roll and the tests
#: pass none, as no model file is there (``docs/analysis.md`` §4.1). ``scoring.TUNED_SIGNALS``
#: lists every reading they can give (:func:`readings_of`).
DEFAULT_MODEL_SIGNALS: tuple[
    SubjectSharpness, ClosedEyes, Composition, Detection, Depth, Aesthetic
] = (
    SubjectSharpness(),
    ClosedEyes(),
    Composition(),
    Detection(),
    Depth(),
    Aesthetic(),
)

#: The pass whose embeddings merge look-alike groups (John's call D8 on #76): CLIP ViT-B/32.
#: ``image-roll analyse`` runs it after the model signals, and needs its file like theirs. The
#: demo roll and the tests pass ``None``, as no model file is there (``docs/analysis.md`` §3).
DEFAULT_LOOK_ALIKES: ModelPass[Embedding] = LookAlikes()


class _OneReading:
    """A model signal as a signal pass: its one reading under its name, and nothing shared."""

    reads: tuple[str, ...] = ()
    gives: tuple[str, ...] = ()
    #: A model signal's model reads the preview.
    reads_preview = True

    def __init__(self, signal: ModelSignal) -> None:
        self._signal = signal

    @property
    def name(self) -> str:
        return self._signal.name

    @property
    def files(self) -> tuple[ModelFile, ...]:
        return self._signal.files

    @property
    def readings(self) -> tuple[Weighted, ...]:
        return (self._signal,)

    def load(self, sessions: Sequence[OnnxSession]) -> Measure:
        measure = self._signal.load(sessions)
        name = self._signal.name

        def one(preview: Image.Image, _shared: Shared) -> Mapping[str, Reading]:
            reading = measure(preview)
            return {} if reading is None else {name: reading}

        return one


def signal_pass(model: ModelSignal | SignalPass) -> SignalPass:
    """``model`` as a signal pass: a signal pass as it is, a model signal as one of one reading."""
    if isinstance(model, SignalPass):
        return model
    return _OneReading(model)


def readings_of(passes: Iterable[ModelSignal | SignalPass]) -> tuple[Weighted, ...]:
    """Every reading the passes can give, pass by pass: the weights the tuning file takes."""
    return tuple(reading for model in passes for reading in signal_pass(model).readings)


def required_files(passes: Iterable[ModelPass[object] | SignalPass]) -> tuple[ModelFile, ...]:
    """Each file the passes need, once, in the order they first need it."""
    return tuple(dict.fromkeys(file for model in passes for file in model.files))


def files_not_ready(
    passes: Iterable[ModelPass[object] | SignalPass], directory: Path
) -> list[ModelCheck]:
    """The files the passes need that are missing or the wrong size in ``directory``.

    It reads sizes only, as opening a session does: ``image-roll models check`` hashes.
    """
    return [
        found
        for file in required_files(passes)
        if (found := check_size(file, directory)).state is not ModelState.PRESENT
    ]


def open_preview(path: Path) -> Image.Image:
    """A cached preview at its own size, in RGB, with its file closed."""
    with Image.open(path) as image:
        return image.convert("RGB")


def run_model_pass[T](
    model: ModelPass[T],
    previews: Sequence[tuple[int, Path]],
    *,
    directory: Path,
    threads: int,
    opener: SessionOpener = open_session,
    measured: Callable[[], None] | None = None,
) -> dict[int, T]:
    """Open the pass's models, measure each preview, then let the models go.

    ``previews`` are ``(shot id, cached preview)`` pairs in the order to measure them, and the
    result maps each shot id to what the pass made of its preview. With no preview to look at
    the pass opens nothing. ``measured`` is called after each preview, for progress. A fault in
    the pass is raised: it stops the run, as a cheap signal's fault does.
    """

    def look(measure: Callable[[Image.Image], T], _shot_id: int, preview: Image.Image) -> T:
        return measure(preview)

    return _each_preview(
        model.files,
        model.load,
        previews,
        look,
        directory=directory,
        threads=threads,
        opener=opener,
        measured=measured,
    )


def run_signal_pass(
    model: SignalPass,
    previews: Sequence[tuple[int, Path]],
    shared: dict[int, dict[str, NDArray[Any]]],
    *,
    directory: Path,
    threads: int,
    opener: SessionOpener = open_session,
    measured: Callable[[], None] | None = None,
) -> dict[int, tuple[SignalValue, ...]]:
    """Run a signal pass as :func:`run_model_pass` runs any pass, with each shot's shared results.

    ``shared`` maps a shot id to the shared results the passes before this one handed on for
    it, and gains those this pass hands on. The result maps each shot id to the readings the
    pass gave it, named, in the order of its ``readings``: none when it had nothing to say. A
    pass whose ``reads_preview`` is false still measures each shot in ``previews``, and only
    those, but no preview is opened for it: its function gets an empty image instead. A
    reading its ``readings`` do not name, or a shared result it uses without declaring it or
    larger than :data:`SHARED_LIMIT`, is a fault in the pass, raised as ``ValueError``.
    """
    names = [reading.name for reading in model.readings]

    def look(measure: Measure, shot_id: int, preview: Image.Image) -> tuple[SignalValue, ...]:
        given = measure(preview, _SharedResults(model, shared.setdefault(shot_id, {})))
        unknown = [name for name in given if name not in names]
        if unknown:
            raise ValueError(
                f"the model pass {model.name!r} gave the reading {unknown[0]!r}, which its "
                f"readings do not name: they are {', '.join(map(repr, names)) or 'none'}"
            )
        return tuple(given[name].named(name) for name in names if name in given)

    return _each_preview(
        model.files,
        model.load,
        previews,
        look,
        directory=directory,
        threads=threads,
        opener=opener,
        measured=measured,
        reads_preview=model.reads_preview,
    )


def no_preview() -> Image.Image:
    """What a pass that reads no preview is handed in its place: an empty RGB image, 0 by 0."""
    return Image.new("RGB", (0, 0))


def _each_preview[M, T](
    files: tuple[ModelFile, ...],
    load: Callable[[Sequence[OnnxSession]], M],
    previews: Sequence[tuple[int, Path]],
    look: Callable[[M, int, Image.Image], T],
    *,
    directory: Path,
    threads: int,
    opener: SessionOpener,
    measured: Callable[[], None] | None,
    reads_preview: bool = True,
) -> dict[int, T]:
    """Open ``files``, ready the pass on them, look at each preview, then let the models go.

    Only shots with a preview are looked at. With ``reads_preview`` false none is opened or
    decoded: the pass gets :func:`no_preview` for each, which saves a decode per shot.
    """
    if not previews:
        return {}
    measure = load([opener(file, directory, threads=threads) for file in files])
    try:
        results: dict[int, T] = {}
        for shot_id, path in previews:
            preview = open_preview(path) if reads_preview else no_preview()
            results[shot_id] = look(measure, shot_id, preview)
            if measured is not None:
                measured()
        return results
    finally:
        # The measure holds the sessions and nothing else does: dropping it frees them. The
        # collection frees any that a reference cycle kept, before the next pass loads.
        del measure
        gc.collect()


class _SharedResults(MutableMapping[str, NDArray[Any]]):
    """One shot's shared results, as one signal pass may use them.

    The pass reads only those its ``reads`` name and hands on only those its ``gives`` name.
    A result handed on is kept as a copy that owns its memory, so a view of a larger array
    keeps nothing else alive, and that is marked read-only, so no pass changes another's by
    accident. It must hold numbers and take at most :data:`SHARED_LIMIT` bytes.
    """

    def __init__(self, model: SignalPass, results: dict[str, NDArray[Any]]) -> None:
        self._model = model
        self._results = results

    def __getitem__(self, name: str) -> NDArray[Any]:
        if name not in self._model.reads:
            raise ValueError(
                f"the model pass {self._model.name!r} reads the shared result {name!r}, which "
                "its reads do not name: a pass reads only what it declares"
            )
        return self._results[name]

    def __setitem__(self, name: str, value: NDArray[Any]) -> None:
        given = np.asarray(value)
        if name not in self._model.gives:
            raise ValueError(
                f"the model pass {self._model.name!r} hands on the shared result {name!r}, "
                "which its gives do not name: a pass hands on only what it declares"
            )
        if given.dtype.hasobject:
            raise ValueError(
                f"the model pass {self._model.name!r} hands on the shared result {name!r} as "
                "Python objects: a shared result is an array of numbers"
            )
        if given.nbytes > SHARED_LIMIT:
            raise ValueError(
                f"the model pass {self._model.name!r} hands on the shared result {name!r} at "
                f"{given.nbytes} bytes for one shot, over the {SHARED_LIMIT} a shared result "
                "may take: reduce it, as the subject's mask is reduced to 64 px"
            )
        kept = np.array(given)
        kept.flags.writeable = False
        self._results[name] = kept

    def __delitem__(self, name: str) -> None:
        raise ValueError(
            f"the model pass {self._model.name!r} may not take the shared result {name!r} "
            "away: the passes after it may read it"
        )

    def __iter__(self) -> Iterator[str]:
        return iter([name for name in self._results if name in self._model.reads])

    def __len__(self) -> int:
        return sum(1 for name in self._results if name in self._model.reads)
