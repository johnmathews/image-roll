"""Two developments of one photo, brought to one size and laid on one another.

Two programs never put a photo's pixels in quite the same places: one crops a few pixels more,
or bends the picture back by another lens table. Compared pixel by pixel, every edge would look
like a wrong colour. So both pictures are reduced by averaging, the shift between them is
measured in many places, and the second is moved onto the first. A pair that shows another
photo, or that does not lie still under one smooth movement, is refused.

``docs/matching.md`` §3 says what is compared, and has the measurements behind the numbers.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.apply import apply_lut
from image_roll.lut.cube import Lut
from image_roll.lut.errors import PairError

type Colours = NDArray[np.float32]
type Mask = NDArray[np.bool_]
type Shares = NDArray[np.uint8]

#: The long side of the picture on which shifts are measured, at least, where the photo has as
#: many pixels. Colours are compared at half of it: see :func:`halve`.
FINE_SIDE = 1920
#: The share of the long side left out along each border: the two programs crop differently, and
#: a lens correction pulls other pixels in.
FRAME = 0.01

#: The largest shift, and the largest difference in size, as a share of the long side.
_MOST_SHIFT = 0.015
#: A value this close to black or white, of 65,535, counts as clipped.
_CLIP = 128

_WHITE = 65535
_BAND_PIXELS = 1 << 20
_BAND_ROWS = 128

_PATCH = 128
#: The window over which a picture's own contrast is evened out before it is compared.
_EVEN = 17
#: The contrast, from 0 to 1, below which a patch shows noise and no picture.
_PLAIN = 0.006
#: How alike two patches must be to count as the same piece of the photo, and the share of the
#: patches that must be.
_ALIKE = 0.5
_MOST_ODD = 0.35
_FEWEST_PATCHES = 8
#: The median distance the patches may still be off after the movement, in fine pixels.
_MOST_LEFT = 0.6
#: How far the photo as a whole may have moved, in fine pixels, for a lens bent about another
#: centre to be looked for. Turning the camera a little between two photos bends a picture in
#: nearly the same way, and moves all of it ten times as far as it bends.
_STILL = 2.0

_SAME_SETTINGS = (
    "Undo any crop, rotation or flip, turn off Resize to Fit, and export the photo again."
)


@dataclass(frozen=True, slots=True, eq=False)
class Picture:
    """A picture reduced by averaging ``step`` by ``step`` pixels: sRGB-encoded, 0 to 1."""

    colours: Colours
    step: int
    #: Width and height before it was reduced.
    size: tuple[int, int]
    #: The share of each average's pixels that were clipped, per channel: black, then white.
    #: 0 for none, 255 for all. Only for a picture read with ``clipping``.
    black: Shares | None = None
    white: Shares | None = None


def fine_step(size: tuple[int, int]) -> int:
    """How many pixels a side go into one fine pixel."""
    return max(1, max(size) // FINE_SIDE)


def reduce_picture(
    pixels: NDArray[np.uint16],
    *,
    luts: Sequence[Lut] = (),
    clipping: bool = False,
    step: int | None = None,
) -> Picture:
    """The picture with ``luts`` applied one after the other, reduced to the fine size.

    The LUTs are applied to every pixel and the result is averaged, as in a finished picture
    seen at that size. It is worked on in bands, so no second full picture is held.

    ``step`` is for the second picture of a pair: the first one's, for only pictures reduced
    alike can be laid on one another, and a few pixels more or less can change the step.
    """
    height, width = pixels.shape[:2]
    step = step or fine_step((width, height))
    rows, columns = height // step, width // step
    colours = np.empty((rows, columns, 3), dtype=np.float32)
    black = np.empty(colours.shape, dtype=np.uint8) if clipping else None
    white = np.empty(colours.shape, dtype=np.uint8) if clipping else None
    band = max(1, _BAND_PIXELS // (width * step))
    for top in range(0, rows, band):
        rows_here = slice(top * step, min(top + band, rows) * step)
        part: NDArray[np.uint16] = pixels[rows_here, : columns * step]
        for lut in luts:
            part = apply_lut(part, lut)
        place = slice(top, top + band)
        colours[place] = _averaged(part, step) / _WHITE
        if black is not None and white is not None:
            black[place] = _shares(np.less_equal(part, _CLIP), step)
            white[place] = _shares(np.greater_equal(part, _WHITE - _CLIP), step)
    return Picture(colours, step, (width, height), black, white)


def _averaged(part: NDArray[np.uint16] | Mask, step: int) -> Colours:
    height, width = part.shape[:2]
    blocks = part.reshape(height // step, step, width // step, step, 3)
    return np.asarray(blocks.mean(axis=(1, 3), dtype=np.float32), dtype=np.float32)


def _shares(part: Mask, step: int) -> Shares:
    """The share that is set, as a byte. Only none gives 0, and only all gives 255."""
    share = _averaged(part, step)
    return np.where(share == 1, 255, np.ceil(share * 254)).astype(np.uint8)


def halve(image: NDArray[np.float32]) -> NDArray[np.float32]:
    """The fine picture at the size colours are compared at: averages of 2 by 2."""
    rows, columns = image.shape[0] // 2 * 2, image.shape[1] // 2 * 2
    part = image[:rows, :columns]
    halved = (part[::2, ::2] + part[1::2, ::2] + part[::2, 1::2] + part[1::2, 1::2]) / 4
    return np.asarray(halved, dtype=np.float32)


@dataclass(frozen=True, slots=True, eq=False)
class Alignment:
    """Where the pixels of the second picture are, seen from the first."""

    #: For across and down, the weights of the eight :func:`_terms`, in fine pixels.
    movement: NDArray[np.float64]
    step: int
    #: The largest movement anywhere, and the median distance the patches are still off after
    #: it, both in pixels of the full picture.
    largest: float
    left: float
    #: How many patches of the photo were compared, and the share that showed the same thing.
    patches: int
    alike: float

    def bring(
        self, image: Colours | Shares, shape: tuple[int, ...]
    ) -> tuple[NDArray[np.float32], Mask]:
        """``image`` moved onto the first picture, which has ``shape``.

        Beside it, where it is to be used: inside the frame, and where ``image`` has pixels.
        """
        height, width = shape[:2]
        moved = np.empty((height, width, 3), dtype=np.float32)
        inside = np.empty((height, width), dtype=np.bool_)
        for top in range(0, height, _BAND_ROWS):
            place = slice(top, min(top + _BAND_ROWS, height))
            moved[place], inside[place] = self._rows(image, place, (width, height))
        frame = round(max(height, width) * FRAME)
        inside[:frame] = inside[height - frame :] = False
        inside[:, :frame] = inside[:, width - frame :] = False
        return moved, inside

    def _rows(
        self, image: Colours | Shares, place: slice, size: tuple[int, int]
    ) -> tuple[NDArray[np.float32], Mask]:
        rows, columns = np.mgrid[place, 0 : size[0]].astype(np.float64)
        across, down = np.tensordot(self.movement, _terms(columns, rows, size), axes=1)
        across, down = across + columns, down + rows
        last_column, last_row = image.shape[1] - 1, image.shape[0] - 1
        inside = (across >= 0) & (across <= last_column) & (down >= 0) & (down <= last_row)
        left = np.clip(across.astype(np.int32), 0, last_column - 1)
        top = np.clip(down.astype(np.int32), 0, last_row - 1)
        right = np.clip(across - left, 0, 1)[..., None].astype(np.float32)
        lower = np.clip(down - top, 0, 1)[..., None].astype(np.float32)
        above = image[top, left] * (1 - right) + image[top, left + 1] * right
        below = image[top + 1, left] * (1 - right) + image[top + 1, left + 1] * right
        return above * (1 - lower) + below * lower, inside


def align(first: Picture, second: Picture, name: str) -> Alignment:
    """Find how the second picture lies on the first. ``name`` is the photo's, for messages.

    Raises :class:`PairError` when the two are not the same photo, or when they differ by more
    than a small smooth movement. Both must have been reduced by one step.
    """
    if first.step != second.step:
        raise ValueError(f"reduced by {first.step} and by {second.step}: give both one step")
    _check_sizes(first, second, name)
    height = min(first.colours.shape[0], second.colours.shape[0])
    width = min(first.colours.shape[1], second.colours.shape[1])
    one, contrast = _evened(first.colours[:height, :width])
    other, _ = _evened(second.colours[:height, :width])
    most = max(4, round(max(height, width) * _MOST_SHIFT))
    across, down = _shift(one[None], other[None], most)[0][0]
    shift = (round(float(across)), round(float(down)))

    corners = [
        (top, left)
        for top in range(0, height - _PATCH + 1, _PATCH)
        for left in range(0, width - _PATCH + 1, _PATCH)
        if 0 <= top + shift[1] <= height - _PATCH and 0 <= left + shift[0] <= width - _PATCH
        if contrast[top : top + _PATCH, left : left + _PATCH].mean() > _PLAIN
    ]
    if len(corners) < _FEWEST_PATCHES:
        raise PairError(
            f"{name}: the two pictures cannot be laid on one another, for the photo shows too "
            "little detail to measure by.",
            hint="Leave this photo out, or use one with more in it than sky or a plain wall.",
        )
    here = np.stack([one[t : t + _PATCH, x : x + _PATCH] for t, x in corners])
    there = np.stack(
        [
            other[t + shift[1] : t + shift[1] + _PATCH, x + shift[0] : x + shift[0] + _PATCH]
            for t, x in corners
        ]
    )
    moved, likeness = _shift(here, there, _PATCH // 4)
    same = likeness >= _ALIKE
    alike = float(same.mean())
    if alike < 1 - _MOST_ODD or same.sum() < _FEWEST_PATCHES:
        raise PairError(
            f"{name}: the two pictures do not show the same photo, for only {alike:.0%} of "
            f"{len(corners)} places in it look alike.",
            hint="Check that both came from the same RAW file. " + _SAME_SETTINGS,
        )
    middles = np.array([(x + _PATCH / 2, t + _PATCH / 2) for t, x in corners])[same]
    movement, left = _smooth_movement(
        middles, moved[same] + np.array(shift), (first.colours.shape[1], first.colours.shape[0])
    )
    largest = _largest(movement, first.colours.shape)
    if left > _MOST_LEFT or largest > 2 * most:
        raise PairError(
            f"{name}: the two pictures show the same thing and do not line up: places in it are "
            f"off by {left * first.step:.1f} pixels after the best movement, which is "
            f"{largest * first.step:.0f} pixels at most.",
            hint="Check that both came from the same RAW file, and not from the next photo of "
            "a series. " + _SAME_SETTINGS,
        )
    return Alignment(
        movement, first.step, largest * first.step, left * first.step, len(corners), alike
    )


def _check_sizes(first: Picture, second: Picture, name: str) -> None:
    (width, height), (other_width, other_height) = first.size, second.size
    sizes = f"{width} by {height} pixels, and the export {other_width} by {other_height}"
    most = max(width, height) * _MOST_SHIFT
    if abs(width - other_width) <= most and abs(height - other_height) <= most:
        return
    if abs(width - other_height) <= most and abs(height - other_width) <= most:
        raise PairError(
            f"{name}: one picture is upright and the other on its side: the render is {sizes}.",
            hint="Turn the photo back and export it again.",
        )
    raise PairError(
        f"{name}: the two pictures are not the same size: the render is {sizes}.",
        hint=_SAME_SETTINGS,
    )


def _evened(colours: Colours) -> tuple[Colours, Colours]:
    """The picture's detail with its own contrast and tone taken out, and that contrast.

    Two developments differ in brightness and contrast everywhere. What is left after this is
    where things are, which both share.
    """
    light = colours @ np.array([0.3, 0.6, 0.1], dtype=np.float32)
    mean = box(light, _EVEN)
    contrast = np.sqrt(np.maximum(box(light * light, _EVEN) - mean * mean, 0))
    evened: Colours = ((light - mean) / (contrast + _PLAIN / 2)).astype(np.float32)
    return evened, contrast.astype(np.float32)


def box(image: NDArray[np.floating], side: int) -> NDArray[np.float64]:
    """The mean of the ``side`` by ``side`` pixels round each pixel."""
    result = np.asarray(image, dtype=np.float64)
    for axis in (0, 1):
        before = [(0, 0), (0, 0)]
        before[axis] = (side // 2 + 1, side // 2)
        total = np.cumsum(np.pad(result, before, mode="edge"), axis=axis)
        length = total.shape[axis]
        ends = np.take(total, np.arange(side, length), axis=axis)
        result = (ends - np.take(total, np.arange(length - side), axis=axis)) / side
    return result


def _shift(
    one: Colours, other: Colours, most: int
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """How far each picture of ``other`` lies from its partner in ``one``: across, then down.

    Beside it, how alike the two are there, 1 for the same. Both are stacks of pictures.
    """
    height, width = one.shape[1:]
    window = np.outer(np.hanning(height), np.hanning(width)).astype(np.float32)
    one, other = one * window, other * window
    together = np.fft.irfft2(
        np.conj(np.fft.rfft2(one)) * np.fft.rfft2(other), s=(height, width), axes=(1, 2)
    )
    strength = np.sqrt((one**2).sum(axis=(1, 2)) * (other**2).sum(axis=(1, 2))) + 1e-9
    near = np.roll(together, (most, most), axis=(1, 2))[:, : 2 * most + 1, : 2 * most + 1]
    flat = near.reshape(len(near), -1).argmax(axis=1)
    down, across = np.divmod(flat, 2 * most + 1)
    each = np.arange(len(near))
    peak = near[each, down, across]

    def between(before: NDArray[np.floating], after: NDArray[np.floating]) -> NDArray[np.floating]:
        """The top of the parabola through the peak and its two neighbours."""
        curve = 2 * peak - before - after
        return np.where(curve > 0, (after - before) / (2 * np.maximum(curve, 1e-12)), 0.0)

    last = 2 * most
    fine_across = between(
        near[each, down, np.maximum(across - 1, 0)], near[each, down, np.minimum(across + 1, last)]
    )
    fine_down = between(
        near[each, np.maximum(down - 1, 0), across], near[each, np.minimum(down + 1, last), across]
    )
    moved = np.stack([across - most + fine_across, down - most + fine_down], axis=-1)
    return np.asarray(moved, dtype=np.float64), np.asarray(peak / strength, dtype=np.float64)


def _terms(
    across: NDArray[np.floating], down: NDArray[np.floating], size: tuple[int, int]
) -> NDArray[np.float64]:
    """What a movement is mixed from: a shift, a stretch, a lens's bend, and three squares.

    The squares are mixed only as :data:`_MIXES` ties them.
    """
    half = max(size) / 2
    x = (np.asarray(across, dtype=np.float64) - size[0] / 2) / half
    y = (np.asarray(down, dtype=np.float64) - size[1] / 2) / half
    out = x * x + y * y
    return np.stack([np.ones_like(x), x, y, x * out, y * out, x * x, x * y, y * y])


def _mixes() -> NDArray[np.float64]:
    """The movements that are fitted, each as its weights of :func:`_terms` across and down.

    The first ten are the shift, the stretch and the bend, each across and down on its own.
    The last two are what is left of a bend when its centre lies aside of the middle or below
    it: across by 3x² + y² and down by 2xy, and the same with the axes exchanged.
    """
    mixes = np.zeros((12, 2, 8))
    for each in range(5):
        mixes[each, 0, each] = mixes[5 + each, 1, each] = 1
    mixes[10] = [[0, 0, 0, 0, 0, 3, 0, 1], [0, 0, 0, 0, 0, 0, 2, 0]]
    mixes[11] = [[0, 0, 0, 0, 0, 0, 2, 0], [0, 0, 0, 0, 0, 1, 0, 3]]
    return mixes


_MIXES = _mixes()
_ABOUT_THE_MIDDLE = 10
#: With few places a bend would be made up between them. A pull toward a plain shift leaves it
#: out unless the patches ask for it. Another centre is pulled hardest, about as hard as one
#: patch pulls the other way, because most lenses have none.
_PULL = np.array([0.0, 0.05, 0.05, 0.1, 0.1] * 2 + [1.0, 1.0])


def _smooth_movement(
    places: NDArray[np.float64], moved: NDArray[np.float64], size: tuple[int, int]
) -> tuple[NDArray[np.float64], float]:
    """The smooth movement nearest to what the patches measured, and what it leaves (median).

    A bend about another centre is looked for only in a photo that lies nearly still as a
    whole, and used only where it leaves less.
    """
    terms = _terms(places[:, 0], places[:, 1], size)
    movement, left = _fitted(terms, moved, _ABOUT_THE_MIDDLE)
    if np.linalg.norm(movement[:, 0]) > _STILL:
        return movement, left
    other_movement, other_left = _fitted(terms, moved, len(_MIXES))
    return (other_movement, other_left) if other_left < left else (movement, left)


def _fitted(
    terms: NDArray[np.float64], moved: NDArray[np.float64], count: int
) -> tuple[NDArray[np.float64], float]:
    """The best movement mixed from the first ``count`` of :data:`_MIXES`, and what it leaves.

    Patches that measured something else, such as a branch in the wind, are set aside.
    """
    mixes = _MIXES[:count]
    each = np.einsum("mat,tp->pam", mixes, terms)
    used = np.ones(len(moved), dtype=np.bool_)
    for _ in range(4):
        rows = np.vstack([each[used].reshape(-1, count), np.diag(_PULL[:count])])
        wanted = np.concatenate([moved[used].ravel(), np.zeros(count)])
        amounts = np.linalg.lstsq(rows, wanted, rcond=None)[0]
        left = np.linalg.norm(moved - each @ amounts, axis=1)
        used = left <= max(0.25, 3 * float(np.median(left)))
    return np.tensordot(amounts, mixes, axes=1), float(np.median(left))


def _largest(movement: NDArray[np.float64], shape: tuple[int, ...]) -> float:
    height, width = shape[:2]
    down, across = np.meshgrid(np.linspace(0, height, 9), np.linspace(0, width, 9), indexing="ij")
    moved = np.tensordot(movement, _terms(across, down, (width, height)), axes=1)
    return float(np.linalg.norm(moved, axis=0).max())
