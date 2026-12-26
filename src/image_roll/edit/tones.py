"""What a preset's look makes of each value of a picture, by the formula the browser has.

The black and white points come first (ADR-0042), then the three sliders (ADR-0039), then the
curve (ADR-0041). Each colour channel has them alone. ``frontend/src/lib/tone.ts`` is the same
formula, and one file of cases holds the two together (``docs/presets.md`` §7.6): change both or
neither.

The browser paints the 256 tones of a JPEG. A render has 65,536, so here a value between two
entries of the look's table lies on the straight line between them. The points are no table: they
cut at their own place, also between two whole tones.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

import numpy as np
from numpy.typing import NDArray

from image_roll.catalogue.look import NO_LOOK, WHITE, Look, Point
from image_roll.lut.apply import TILE_PIXELS

type Values = NDArray[np.float64]
type Pixels = NDArray[np.uint16]
#: The levels of the darkest and the lightest tone, and the points between: ``Look.curve``.
type Curve = tuple[int | None, int | None, tuple[Point, ...]]

#: The lightest value of a picture of 16 bits, and how many of its values make one tone of 255.
_LIGHTEST = 65535
_PER_TONE = _LIGHTEST // WHITE

#: A photo's darkest and lightest tones are this share of its pixels (ADR-0042).
_SHARE = 0.001
#: How much of the brightness each colour has, in ten thousandths.
_BRIGHTNESS = np.array([2126, 7152, 722], dtype=np.uint32)
_WHOLE = 10_000 * _PER_TONE

#: The sliders' table has this many pieces, and the one the curve is laid on four for each.
_PIECES = 64
_STEPS = 4 * _PIECES
_EVENLY = np.arange(_STEPS + 1) / _STEPS
#: Where the shadows and the highlights are lifted or lowered, how widely, and by how much.
_DARK, _LIGHT = 0.24, 0.78
_WIDTH = 0.12
_LIFT = 0.09
#: The middle greys that contrast spreads, and by how much.
_FROM, _TO = 0.2, 0.76
_SPREAD = 0.035
#: A point this near an end of what the sliders leave has no room on the curve.
_EDGE = 0.004


@dataclass(frozen=True, slots=True)
class Ends:
    """Where a photo's own tones end: the levels of its darkest and lightest 0.1%, 0 to 255."""

    dark: int
    light: int

    def __post_init__(self) -> None:
        if not 0 <= self.dark <= self.light <= WHITE:
            raise ValueError(
                f"the tones of a photo cannot go from {self.dark} to {self.light}: "
                f"they rise, from 0 to {WHITE}"
            )


def ends_of(picture: Pixels, *, strip_pixels: int = TILE_PIXELS) -> Ends:
    """Where the tones of a picture of 16 bits end (ADR-0042 §2 item 2).

    The lowest whole tone of brightness with 0.1% of the pixels at it or under it, and the highest
    with 0.1% at it or over it. The browser reads them from the reduced picture, whose darkest
    0.1% can lie up to 9 tones from the full one's.
    """
    check_picture(picture)
    count = np.zeros(WHITE + 1, dtype=np.int64)
    for strip in strips(picture, strip_pixels):
        # Whole numbers, so that a brightness half way between two tones always goes up.
        bright = (picture[strip] @ _BRIGHTNESS + _WHOLE // 2) // _WHOLE
        count += np.bincount(bright.reshape(-1), minlength=WHITE + 1)
    least = int(count.sum()) * _SHARE
    dark = int(np.argmax(np.cumsum(count) >= least))
    light = WHITE - int(np.argmax(np.cumsum(count[::-1]) >= least))
    return Ends(dark, light)


def check_picture(picture: Pixels) -> None:
    """Refuse what is no picture of 16 bits a channel, or has no pixels."""
    if (
        picture.dtype != np.uint16
        or picture.ndim != 3
        or picture.shape[2] != 3
        or picture.size == 0
    ):
        raise ValueError(
            "a finished picture is made from a 16-bit RGB image with pixels in it, not "
            f"{picture.dtype} of shape {picture.shape}"
        )


def strips(picture: Pixels, pixels: int) -> list[slice]:
    """The rows of a picture in strips of about so many pixels, and one row at least."""
    height, width = picture.shape[:2]
    rows = max(1, pixels // width)
    return [slice(top, top + rows) for top in range(0, height, rows)]


def changes(look: Look, ends: Ends | None) -> bool:
    """Whether a look changes a photo with these ends. A photo without them gets no point."""
    if ends is None:
        return (look.sliders, look.curve) != (NO_LOOK.sliders, NO_LOOK.curve)
    return look != NO_LOOK


def look_table(look: Look, ends: Ends | None, curve: Curve = NO_LOOK.curve) -> Pixels:
    """What each of the 65,536 values of a picture becomes under a look, and a curve on it."""
    after = looked(look, ends, np.arange(_LIGHTEST + 1) / _LIGHTEST, curve)
    return np.rint(after * _LIGHTEST).astype(np.uint16)


def looked(look: Look, ends: Ends | None, values: Values, curve: Curve = NO_LOOK.curve) -> Values:
    """What a look makes of values from 0 to 1, on a photo with these ends.

    ``ends`` is None for a photo whose ends are not known. It gets no black or white point.
    ``curve`` is the photo's own. It is laid on what the look's sliders and curve give, so where
    it has no level the photo keeps the look's darkest and lightest tone.
    """
    if ends is not None:
        values = _stretched(look, ends, values)
    return np.interp(values, _EVENLY, _on_curve(curve, _on_curve(look.curve, _slid(look))))


def _stretched(look: Look, ends: Ends, values: Values) -> Values:
    """The black and the white point: the photo's own ends move so far to black and white."""
    # In whole numbers, hundredths of a tone, so that "nothing between them" is exact.
    start = ends.dark * look.black_point
    stop = WHITE * 100 - (WHITE - ends.light) * look.white_point
    if stop <= start:
        # A photo of one single tone, with both points all the way, has nothing to spread.
        return values
    return np.clip((values * WHITE * 100 - start) / (stop - start), 0, 1)


def _slid(look: Look) -> Values:
    """What the three sliders do, at 257 evenly spaced tones."""
    at = np.arange(_PIECES + 1) / _PIECES

    def around(middle: float) -> Values:
        return _LIFT * np.exp(-(((at - middle) / _WIDTH) ** 2) / 2)

    after = at + (look.shadows * around(_DARK) + look.highlights * around(_LIGHT)) / 100
    middle = (at > _FROM) & (at < _TO)
    wave = _SPREAD * np.sin(2 * np.pi * (at - _FROM) / (_TO - _FROM))
    after -= np.where(middle, look.midtone_contrast * wave, 0) / 100
    after = np.maximum.accumulate(np.clip(after, 0, 1))
    rounded = [_four_places(value) for value in after.tolist()]
    return np.interp(_EVENLY, at, rounded)


def _four_places(value: float) -> float:
    """Rounded as JavaScript's ``toFixed(4)`` does: 1/32 lies half way, and goes up.

    Python's own ``round`` takes it down, to the even digit.
    """
    return float(Decimal(value).quantize(Decimal("0.0001"), ROUND_HALF_UP))


def _on_curve(curve: Curve, under: Values) -> Values:
    """A curve on top of a table, whose ends are the darkest and lightest tone it gives."""
    darkest, lightest, points = curve
    if curve == NO_LOOK.curve:
        return under
    start, end = float(under[0]), float(under[-1])
    outs = [tone_out / WHITE for _, tone_out in points]
    # With no level of its own an end stays as it comes, unless a tone beside it goes past it.
    top = 1.0 if lightest is None else lightest / WHITE
    low = min(start, *outs, top) if darkest is None else darkest / WHITE
    high = max(end, *outs, low) if lightest is None else top
    if start == end:
        # One single tone, as from a preset whose two levels are alike. It is the first knot.
        return np.full_like(under, low)
    inner = [(tone_in / WHITE, tone_out / WHITE) for tone_in, tone_out in points]
    knots = [
        (start, low),
        *((x, y) for x, y in inner if start + _EDGE < x < end - _EDGE),
        (end, high),
    ]
    return np.clip(_through(knots, under), 0, 1)


def _through(knots: list[tuple[float, float]], values: Values) -> Values:
    """A monotone cubic through knots that rise and never fall (Fritsch and Butland).

    It never overshoots, so tones never change places. ``values`` lie between the outer knots.
    """
    across, up = np.array(knots).T
    wide = np.diff(across)
    steep = np.diff(up) / wide
    slopes = _slopes(wide.tolist(), steep.tolist())
    piece = np.clip(np.searchsorted(across, values) - 1, 0, len(wide) - 1)
    width = wide[piece]
    t = (values - across[piece]) / width
    back = 1 - t
    result: Values = (
        (1 + 2 * t) * back**2 * up[piece]
        + t * back**2 * width * slopes[piece]
        + t * t * (3 - 2 * t) * up[piece + 1]
        - t * t * back * width * slopes[piece + 1]
    )
    return result


def _slopes(wide: list[float], steep: list[float]) -> Values:
    """How steep the curve is at each knot, from the width and the slope of each piece."""
    if len(wide) == 1:
        return np.array(steep * 2)

    def end(w0: float, w1: float, d0: float, d1: float) -> float:
        """At an end, the outer piece first."""
        return max(0.0, ((2 * w0 + w1) * d0 - w0 * d1) / (w0 + w1))

    def inner(w0: float, w1: float, d0: float, d1: float) -> float:
        if d0 == 0 or d1 == 0:
            return 0.0
        return 3 * (w0 + w1) / ((2 * w1 + w0) / d0 + (w1 + 2 * w0) / d1)

    return np.array(
        [
            end(wide[0], wide[1], steep[0], steep[1]),
            *map(inner, wide, wide[1:], steep, steep[1:]),
            end(wide[-1], wide[-2], steep[-1], steep[-2]),
        ]
    )
