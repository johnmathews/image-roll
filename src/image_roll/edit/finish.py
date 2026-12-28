"""The whole way from a render to a finished picture (``docs/presets.md`` §7.6)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from image_roll.catalogue.edit import Crop, Edit
from image_roll.catalogue.look import FURTHEST, NO_LOOK, Look
from image_roll.edit.shape import (
    RATIOS,
    WHOLE,
    Cut,
    Frame,
    Rect,
    Shape,
    cut,
    frame_of,
    turned,
)
from image_roll.edit.tones import (
    Curve,
    Ends,
    Pixels,
    changes,
    check_picture,
    ends_of,
    look_table,
    strips,
)
from image_roll.lut.apply import TILE_PIXELS, apply_lut
from image_roll.lut.cube import Lut
from image_roll.lut.own_change import NO_CHANGE, Change, Rule, Tones, tones_of

#: A width and a height.
type Size = tuple[int, int]

#: A person's exposure and contrast at most. They only keep out what makes no picture: over 20
#: stops up every value but black is white, and 20 down every value is black.
FURTHEST_STOPS = 20
HIGHEST_CONTRAST = 100


def edited(
    render: Pixels,
    edit: Edit,
    *,
    look: Look | None = None,
    rule: Rule | None = None,
    lut: Lut | None = None,
    tones: Tones | None = None,
    ends: Ends | None = None,
) -> Pixels:
    """The finished picture of an edit, before its shape: a new array of 16 bits a channel.

    ``look``, ``rule`` and ``lut`` are those of the edit's preset. For a RAW without a preset the
    rule and the LUT are those of ``no-preset``, where one fits. A JPG or HEIC has none of the
    three. An edit with a preset is refused with ``ValueError`` without its LUT and its look, so
    that no photo is finished without the preset it was given. For a preset that has no look of
    its own, give :data:`~image_roll.catalogue.look.NO_LOOK`. No rule is right for a preset
    whose photos go to the LUT as they are. The browser draws the same steps, and
    ``tests/fixtures/edit-drawing-cases.json`` holds the two together (``docs/presets.md`` §7.6).

    ``tones`` and ``ends`` are as :func:`finished` has them.
    """
    if edit.preset is not None and (look is None or lut is None):
        given = {"its LUT": lut, "its look": look}
        missing = " and ".join(name for name, value in given.items() if value is None)
        raise ValueError(f"the edit with the preset {edit.preset!r} came without {missing}")
    return finished(
        render,
        rule=rule,
        tones=tones,
        stops=edit.exposure / 10,
        contrast=contrast_factor(edit.contrast),
        lut=lut,
        look=look_with(look or NO_LOOK, edit),
        ends=ends,
        curve=(edit.darkest, edit.lightest, edit.points),
    )


def contrast_factor(contrast: int) -> float:
    """What an edit's contrast, -100 to 100, multiplies the rule's by: a half to twice."""
    return float(2 ** (contrast / FURTHEST))


def look_with(look: Look, edit: Edit) -> Look:
    """A preset's look with the photo's shadows, highlights and black and white points in it.

    The photo's curve is not in it: it comes on top of the preset's.
    """

    def added(preset: int, photo: int) -> int:
        return min(max(preset + photo, -FURTHEST), FURTHEST)

    return replace(
        look,
        shadows=added(look.shadows, edit.shadows),
        highlights=added(look.highlights, edit.highlights),
        black_point=look.black_point if edit.black_point is None else edit.black_point,
        white_point=look.white_point if edit.white_point is None else edit.white_point,
    )


def shape_of(edit: Edit) -> Shape:
    """The part of an edit that :mod:`image_roll.edit.shape` works on."""
    crop = edit.crop
    ratio = next(each for each in RATIOS if each == edit.ratio)
    return Shape(
        straighten=edit.straighten,
        vertical=edit.vertical,
        horizontal=edit.horizontal,
        crop=None if crop is None else Rect(crop.left, crop.top, crop.width, crop.height),
        ratio=ratio,
        ratio_turned=edit.ratio_turned,
        beyond_camera=edit.beyond_camera,
        turn=edit.turn,
    )


def turned_edit(edit: Edit) -> Edit:
    """The edit whose picture is that of ``edit``, turned a quarter clockwise (ADR-0053)."""
    shape = turned(shape_of(edit))
    crop = shape.crop
    return replace(
        edit,
        turn=shape.turn,
        vertical=shape.vertical,
        horizontal=shape.horizontal,
        crop=None if crop is None else Crop(crop.left, crop.top, crop.width, crop.height),
    )


def cut_of_raw(shape: Shape, size: Size, camera: Size | None, place: Rect | None) -> Cut:
    """What a shape makes of a RAW's picture of this size. All sizes, and the place, are those
    before the shape's quarter turns.

    ``camera`` is the size of the JPG or HEIC beside it, and ``place`` where the RAW was found to
    lie. **Where that can't be told the whole RAW is the frame,** and the Edit view asks to check
    the crop (``docs/brand-design.md`` call 146). This is the one place on the server that says so.
    """
    if camera is None or place is None:
        return cut(shape, size, Frame(*size), WHOLE)
    return cut(shape, size, frame_of(size, camera), place)


def cut_of_camera(shape: Shape, size: Size, raw_size: Size | None) -> Cut:
    """What a shape makes of the JPG or HEIC, which lies in the frame of the RAW beside it."""
    if raw_size is None:
        return cut(shape, size)
    frame = frame_of(raw_size, size)
    return cut(shape, size, frame, frame.camera)


def finished(
    render: Pixels,
    *,
    rule: Rule | None = None,
    tones: Tones | None = None,
    stops: float = 0.0,
    contrast: float = 1.0,
    lut: Lut | None = None,
    look: Look = NO_LOOK,
    ends: Ends | None = None,
    curve: Curve = NO_LOOK.curve,
    strip_pixels: int = TILE_PIXELS,
) -> Pixels:
    """A render of 16 bits a channel, sRGB-encoded, made into a finished picture: a new array.

    The steps, in their order. Each is left out where it has nothing to do.

    1. The photo's own change by ``rule``, with a person's own exposure and contrast. A person's
       ``stops`` are added to the rule's, and their ``contrast`` multiplies the rule's. The bounds
       of the rule (ADR-0038) hold for the rule alone: the two together may go past them. Both are
       made in one step, for what a first step puts over white is lost to a second one. The rule
       goes by ``tones``, or by those of ``render``. Give a reduced picture the full one's.
    2. ``lut``.
    3. ``look``. Its black and white points start from ``ends``, or from the ends of the picture
       as it is after the LUT. To get what a browser showed, give the ends that it had: it reads
       them from a reduced picture, and they can differ by some tones.
    4. ``curve``, a person's own, laid on what the sliders and the curve of the look give.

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
    own = NO_CHANGE if rule is None else rule.change_for(tones or tones_of(render))
    change = Change(own.stops + stops, own.contrast * contrast).table()

    result = np.empty_like(render)
    for strip in strips(render, strip_pixels):
        changed = change[render[strip]]
        result[strip] = changed if lut is None else apply_lut(changed, lut)

    if ends is None and look.end_points != NO_LOOK.end_points:
        ends = ends_of(result, strip_pixels=strip_pixels)
    if changes(look, ends) or curve != NO_LOOK.curve:
        table = look_table(look, ends, curve)
        for strip in strips(result, strip_pixels):
            result[strip] = table[result[strip]]
    return result
