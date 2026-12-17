"""Look-alikes: CLIP ViT-B/32's embedding of each photo shot, which grouping reads.

:class:`LookAlikes` is a model pass, not a signal: its result is no reading but one
L2-normalised embedding per photo shot with a preview, made from the shot's 2048 px preview
the way the measuring harness made it (``scripts/measure_candidates.py``), as John's marks were
taken on those (John's call D8 on #76). Grouping then merges today's groups that hold two
frames this alike (:func:`~image_roll.analysis.grouping.group_shots`). Nothing of it is stored
(D4 (a)): a re-rank does not regroup. ``docs/analysis.md`` §3.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.analysis.grouping import Embedding
from image_roll.analysis.models import (
    CLIP_EDGE,
    CLIP_MEAN,
    CLIP_STD,
    CLIP_VISION,
    ModelFile,
    OnnxSession,
)

LOOK_ALIKES = "look_alikes"
#: The export's projected image embedding, which the harness read.
CLIP_OUTPUT = "image_embeds"

#: The export's ``rescale_factor``: 8-bit values to 0..1.
_RESCALE = 1 / 255
_MEAN = np.asarray(CLIP_MEAN, dtype=np.float32)
_STD = np.asarray(CLIP_STD, dtype=np.float32)


def clip_input(preview: Image.Image) -> NDArray[np.float32]:
    """The preview as CLIP takes it, a batch of one, channels first.

    The shorter edge is resized to 224 px (bicubic) and the longer in proportion, rounded
    down; the centre 224 by 224 is cropped, scaled to 0..1 and normalised per channel. Each
    step is the harness's, in float32, so the embedding is the one that was measured.
    """
    image = preview.convert("RGB")
    short, long = sorted(image.size)
    scaled = (CLIP_EDGE, int(CLIP_EDGE * long / short))
    width, height = scaled if image.width <= image.height else scaled[::-1]
    image = image.resize((width, height), Image.Resampling.BICUBIC)
    left, top = (image.width - CLIP_EDGE) // 2, (image.height - CLIP_EDGE) // 2
    image = image.crop((left, top, left + CLIP_EDGE, top + CLIP_EDGE))
    pixels = np.multiply(np.asarray(image, dtype=np.float32), _RESCALE, dtype=np.float32)
    pixels = np.divide(pixels - _MEAN, _STD, dtype=np.float32)
    return np.ascontiguousarray(pixels.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)


def normalised(answer: NDArray[np.floating]) -> Embedding:
    """The model's answer as one vector of length 1. An answer of zeros stays zeros."""
    vector = np.asarray(answer, dtype=np.float32).reshape(-1)
    return np.divide(vector, max(float(np.linalg.norm(vector)), 1e-12), dtype=np.float32)


class LookAlikes:
    """Each photo shot's CLIP ViT-B/32 embedding, for grouping its look-alikes."""

    name = LOOK_ALIKES
    files: tuple[ModelFile, ...] = (CLIP_VISION,)

    def load(self, sessions: Sequence[OnnxSession]) -> Callable[[Image.Image], Embedding]:
        (session,) = sessions
        feed = str(session.get_inputs()[0].name)

        def measure(preview: Image.Image) -> Embedding:
            (answer,) = session.run([CLIP_OUTPUT], {feed: clip_input(preview)})
            return normalised(np.asarray(answer))

        return measure
