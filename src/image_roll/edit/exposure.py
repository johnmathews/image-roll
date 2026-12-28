"""The exposure that brings an obviously dark or bright photo to a good one (ADR-0054).

It goes by the photo's light alone, and gives a number for a person's own Exposure slider. It is
worked out once, when a person asks for it, and nothing here looks at an edit.

The constants are those of one trial on 2026-12-28, on 892 photos of one roll. The owner picked the
rule from pictures of three. With 1.5% of the photo allowed to turn white in place of 8%, only 10 of
the 61 dark photos got lighter. The same with lifted shadows on top looked flat.
"""

from __future__ import annotations

from math import log2
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.colour import srgb_decode

type Photo = NDArray[np.uint8]

#: The rule goes by a photo of so many pixels on its long side.
LONG_SIDE = 512

#: The weight of each colour in the light it gives, from sRGB's own definition.
_LIGHT = np.array([0.2126, 0.7152, 0.0722])
#: Added to the light, so that black is a brightness too: 9 stops under white. From the trial.
_BLACK = 2.0**-9
#: The photo's brightness is the mean of its tones in stops. The darkest and the lightest 5 percent
#: count as the tones beside them, so that a lamp says little about the rest. From the trial.
_DARKEST, _LIGHTEST = 5, 95
#: Where that mean goes to: middle grey, which reflects 18% of the light.
_MIDDLE = log2(0.18)
#: How much of the way there, so that a dark scene stays darker than others. From the trial.
_SHARE = 0.75
#: A photo gets no lighter than until this share of it, in percent, is plain white: the owner's
#: choice among the three rules.
_MAY_TURN_WHITE = 8
#: The light that counts as plain white. From the trial.
_WHITE = 0.98
#: The furthest that a photo goes, in stops. From the trial.
_MOST_UP, _MOST_DOWN = 3.0, 2.0
#: Under this many stops either way the photo is fine, and is left alone. From the trial.
_FINE = 0.35


class Figure(NamedTuple):
    """What :func:`exposure_for` finds for a photo."""

    #: In tenths of a stop, as an edit has it. 0 leaves the photo alone.
    exposure: int
    #: Whether a dark photo is left alone because too much of it would turn white. Any other 0 is
    #: a photo that is fine.
    held_back: bool = False


def exposure_for(photo: Photo) -> Figure:
    """The exposure for a photo.

    ``photo`` has 8 bits a channel, sRGB-encoded, :data:`LONG_SIDE` on its long side and no edit.
    """
    if photo.dtype != np.uint8 or photo.ndim != 3 or photo.shape[2] != 3 or photo.size == 0:
        raise ValueError(
            "an exposure is worked out from an 8-bit RGB picture with pixels in it, not "
            f"{photo.dtype} of shape {photo.shape}"
        )
    colours = srgb_decode(np.arange(256) / 255)[photo]
    tones = np.log2(colours @ _LIGHT + _BLACK)
    middle = float(np.clip(tones, *np.percentile(tones, (_DARKEST, _LIGHTEST))).mean())
    stops = wanted = _SHARE * (_MIDDLE - middle)
    if stops > 0:
        # The lightest colour counts, for that is the first to lose its detail.
        bright = float(np.percentile(colours.max(axis=2), 100 - _MAY_TURN_WHITE))
        room = max(0.0, log2(_WHITE / bright)) if bright > 0 else _MOST_UP
        stops = min(stops, room, _MOST_UP)
    else:
        stops = max(stops, -_MOST_DOWN)
    if abs(stops) < _FINE:
        return Figure(0, held_back=wanted >= _FINE)
    return Figure(round(stops * 10))
