"""The whole way from a render to a finished picture (``docs/presets.md`` §7.6)."""

from __future__ import annotations

import numpy as np

from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.edit.tones import Ends, Pixels, changes, check_picture, ends_of, look_table, strips
from image_roll.lut.apply import TILE_PIXELS, apply_lut
from image_roll.lut.cube import Lut
from image_roll.lut.own_change import NO_CHANGE, Change, Rule, tones_of

#: A person's exposure and contrast at most. They only keep out what makes no picture: over 20
#: stops up every value but black is white, and 20 down every value is black.
FURTHEST_STOPS = 20
HIGHEST_CONTRAST = 100


def finished(
    render: Pixels,
    *,
    rule: Rule | None = None,
    stops: float = 0.0,
    contrast: float = 1.0,
    lut: Lut | None = None,
    look: Look = NO_LOOK,
    ends: Ends | None = None,
    strip_pixels: int = TILE_PIXELS,
) -> Pixels:
    """A render of 16 bits a channel, sRGB-encoded, made into a finished picture: a new array.

    The steps, in their order. Each is left out where it has nothing to do.

    1. The photo's own change by ``rule``, with a person's own exposure and contrast. A person's
       ``stops`` are added to the rule's, and their ``contrast`` multiplies the rule's. The bounds
       of the rule (ADR-0038) hold for the rule alone: the two together may go past them. Both are
       made in one step, for what a first step puts over white is lost to a second one.
    2. ``lut``.
    3. ``look``. Its black and white points start from ``ends``, or from the ends of the picture
       as it is after the LUT. To get what a browser showed, give the ends that it had: it reads
       them from a reduced picture, and they can differ by some tones.

    The working memory does not grow with the picture, but for the two figures that a rule goes
    by. They are read from the reduced picture, at 28 bytes for each of its pixels. That is most,
    410 MB, for a square picture just under 3,840 pixels a side, which is not reduced yet.
    """
    check_picture(render)
    if not abs(stops) <= FURTHEST_STOPS:
        raise ValueError(
            f"an exposure of {stops:g} stops makes no picture: it goes from "
            f"-{FURTHEST_STOPS} to {FURTHEST_STOPS}"
        )
    if not 0 < contrast <= HIGHEST_CONTRAST:
        raise ValueError(
            f"a contrast of {contrast:g} makes no picture: it is over 0, "
            f"and {HIGHEST_CONTRAST} at most"
        )
    own = NO_CHANGE if rule is None else rule.change_for(tones_of(render))
    change = Change(own.stops + stops, own.contrast * contrast).table()

    result = np.empty_like(render)
    for strip in strips(render, strip_pixels):
        changed = change[render[strip]]
        result[strip] = changed if lut is None else apply_lut(changed, lut)

    if ends is None and look.end_points != NO_LOOK.end_points:
        ends = ends_of(result, strip_pixels=strip_pixels)
    if changes(look, ends):
        table = look_table(look, ends)
        for strip in strips(result, strip_pixels):
            result[strip] = table[result[strip]]
    return result
