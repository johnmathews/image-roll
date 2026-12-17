"""Model passes: what analysis measures with a model, one model at a time.

The cheap signals (:mod:`image_roll.analysis.signals`) measure each photo shot's 1024 px frame
in the run's single pass over the roll. A model pass comes after that pass, when every preview
exists. It opens its model files through :func:`~image_roll.analysis.models.open_session`,
looks at the cached 2048 px preview of each photo shot that has one, and lets its sessions go
before the next pass opens its own. An analysis so holds one pass's models at a time, and its
peak memory is the largest pass's, not the sum of them all. ``docs/analysis.md`` §4.1.

A :class:`ModelSignal` is a pass whose result is a :class:`~image_roll.analysis.signals.Reading`,
stored and weighted like a cheap signal's. A pass whose result is something else, such as the
embedding that grouping reads (:data:`DEFAULT_LOOK_ALIKES`), is a :class:`ModelPass` of that
type, and :func:`run_model_pass` runs it the same way.
"""

from __future__ import annotations

import gc
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Protocol

from PIL import Image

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
    signals only.
    """


#: The model signals an analysis measures, in the order their readings are stored, after the
#: cheap signals'. The tuning file and ``GET /api/tuning`` list them in the same order, which is
#: the sliders mockup's (John's call D15 on #76). A roll is analysed only when every file they
#: need is fetched. ``image-roll analyse`` measures them all. The demo roll and the tests pass
#: none, as no model file is there (``docs/analysis.md`` §4.1).
DEFAULT_MODEL_SIGNALS: tuple[ModelSignal, ...] = (SubjectSharpness(), ClosedEyes())

#: The pass whose embeddings merge look-alike groups (John's call D8 on #76): CLIP ViT-B/32.
#: ``image-roll analyse`` runs it after the model signals, and needs its file like theirs. The
#: demo roll and the tests pass ``None``, as no model file is there (``docs/analysis.md`` §3).
DEFAULT_LOOK_ALIKES: ModelPass[Embedding] = LookAlikes()


def required_files(passes: Iterable[ModelPass[object]]) -> tuple[ModelFile, ...]:
    """Each file the passes need, once, in the order they first need it."""
    return tuple(dict.fromkeys(file for model in passes for file in model.files))


def files_not_ready(passes: Iterable[ModelPass[object]], directory: Path) -> list[ModelCheck]:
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
    if not previews:
        return {}
    measure = model.load([opener(file, directory, threads=threads) for file in model.files])
    try:
        results: dict[int, T] = {}
        for shot_id, path in previews:
            results[shot_id] = measure(open_preview(path))
            if measured is not None:
                measured()
        return results
    finally:
        # The measure holds the sessions and nothing else does: dropping it frees them. The
        # collection frees any that a reference cycle kept, before the next pass loads.
        del measure
        gc.collect()
