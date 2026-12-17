"""A fake U²-Net session, and generated scenes with a subject in them, for the subject tests.

:class:`MaskSession` answers as U²-Net would with a mask made to order, so
:class:`~image_roll.analysis.subject.SubjectSharpness` runs every step of its own on it and only
the model is fake. :func:`scene` paints a preview whose subject and background are each sharp
or soft, and :func:`box_mask` the mask that covers its subject.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from types import SimpleNamespace
from typing import Any

import numpy as np
from numpy.typing import NDArray
from PIL import Image, ImageFilter

from image_roll.analysis.subject import U2NET_EDGE

#: A box as fractions of the frame: left, top, right, bottom.
type Box = tuple[float, float, float, float]

#: The size of a generated preview: the 2048 px edge of a real one, at 3:2.
PREVIEW = (2048, 1365)
#: The subject's box in :func:`scene` unless a test says otherwise.
CENTRE: Box = (0.3, 0.3, 0.7, 0.7)
#: A mask a little inside :data:`CENTRE`, clear of the seam where the subject meets the
#: background: a seam between soft and sharp is itself sharp.
INSET: Box = (0.33, 0.33, 0.67, 0.67)


class MaskSession:
    """Stands in for U²-Net: it answers each run with the next of ``masks``, the last one again
    once they run out, and notes each input."""

    def __init__(self, *masks: NDArray[np.float32]) -> None:
        self.masks = list(masks)
        #: The array each run was given, in order.
        self.inputs: list[NDArray[np.float32]] = []

    def run(self, output_names: Sequence[str] | None, input_feed: Mapping[str, Any]) -> list[Any]:
        (fed,) = input_feed.values()
        self.inputs.append(np.asarray(fed))
        mask = self.masks.pop(0) if len(self.masks) > 1 else self.masks[0]
        # U²-Net has seven outputs, the finest first. Only the first is read.
        return [mask[np.newaxis, np.newaxis]] * 7

    def get_inputs(self) -> list[Any]:
        return [SimpleNamespace(name="input.1", shape=[1, 3, U2NET_EDGE, U2NET_EDGE])]

    def get_outputs(self) -> list[Any]:
        return [SimpleNamespace(name=f"d{index}") for index in range(7)]


def box_mask(box: Box | None, *, low: float = 0.0, high: float = 1.0) -> NDArray[np.float32]:
    """U²-Net's answer for a subject filling ``box``: ``high`` there, ``low`` elsewhere.

    The model sees the preview squashed to a square, so the box's fractions apply to each edge.
    ``None`` is a mask with nothing in it.
    """
    mask = np.full((U2NET_EDGE, U2NET_EDGE), low, np.float32)
    if box is not None:
        left, top, right, bottom = (round(edge * U2NET_EDGE) for edge in box)
        mask[top:bottom, left:right] = high
    return mask


def _texture(size: tuple[int, int], *, sharp: bool, seed: int) -> Image.Image:
    """Grey noise, left as it is when sharp and blurred hard when soft."""
    generator = np.random.default_rng(seed)
    noise = generator.integers(40, 216, (size[1], size[0]), dtype=np.uint8)
    image = Image.fromarray(noise, "L")
    if not sharp:
        image = image.filter(ImageFilter.GaussianBlur(8))
    return image.convert("RGB")


def scene(
    *,
    subject: bool,
    background: bool,
    box: Box = CENTRE,
    size: tuple[int, int] = PREVIEW,
    seed: int = 1,
) -> Image.Image:
    """A preview whose subject, in ``box``, is sharp when ``subject`` is true, and whose
    background is sharp when ``background`` is."""
    image = _texture(size, sharp=background, seed=seed)
    left, top, right, bottom = (
        round(box[0] * size[0]),
        round(box[1] * size[1]),
        round(box[2] * size[0]),
        round(box[3] * size[1]),
    )
    inside = _texture(size, sharp=subject, seed=seed + 1).crop((left, top, right, bottom))
    image.paste(inside, (left, top))
    return image
