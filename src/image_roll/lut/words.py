"""Colours and differences in the words a person would use for them."""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

#: Below this chroma (CIE Lab) a colour looks grey, and is named by how light it is.
_GREY = 7.0
_GREYS = ((25.0, "blacks and dark greys"), (80.0, "greys"), (101.0, "whites and light greys"))
#: Where each kind of colour begins on the hue circle of CIE Lab, in degrees.
_HUES = (
    (0.0, "reds"),
    (45.0, "oranges, browns and skin"),
    (80.0, "yellows"),
    (112.0, "greens"),
    (170.0, "teals"),
    (225.0, "blues"),
    (308.0, "purples and pinks"),
    (350.0, "reds"),
)
#: Every kind, in the order a report names them when nothing else decides.
KINDS = tuple(dict.fromkeys([name for _, name in _GREYS] + [name for _, name in _HUES]))

#: The least difference in lightness, chroma or hue (CIE Lab) that is worth a word.
_WORTH_A_WORD = 0.8


def kinds(lab: NDArray[np.floating]) -> NDArray[np.int64]:
    """For each CIE Lab colour, the place in :data:`KINDS` of the kind it belongs to."""
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    hue = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360
    by_light = np.searchsorted([top for top, _ in _GREYS[:-1]], lab[..., 0], side="right")
    names = np.array([KINDS.index(name) for _, name in _HUES])
    by_hue = names[np.searchsorted([start for start, _ in _HUES], hue, side="right") - 1]
    return np.asarray(np.where(chroma < _GREY, by_light, by_hue), dtype=np.int64)


#: What :func:`direction` says of a difference with no word worth its size.
NO_DIRECTION = "off in no one direction"


def direction(off: NDArray[np.floating], colour: NDArray[np.floating]) -> str:
    """Which way a difference goes, in words: ``off`` is ours minus theirs, in CIE Lab.

    ``colour`` is theirs. For a colour that is not grey, being more or less colourful is told
    apart from having another hue.
    """
    words = []
    lightness, across = float(off[0]), np.asarray(off[1:], dtype=np.float64)
    if abs(lightness) >= _WORTH_A_WORD:
        words.append((abs(lightness), "lighter" if lightness > 0 else "darker"))
    chroma = float(np.hypot(colour[1], colour[2]))
    if chroma >= _GREY:
        outward = np.asarray(colour[1:], dtype=np.float64) / chroma
        richer = float(across @ outward)
        if abs(richer) >= _WORTH_A_WORD:
            words.append((abs(richer), "more colourful" if richer > 0 else "paler"))
        across = across - richer * outward
    for size, more, less in (
        (float(across[0]), "redder", "greener"),
        (float(across[1]), "yellower", "bluer"),
    ):
        if abs(size) >= _WORTH_A_WORD and abs(size) >= np.abs(across).max() / 2:
            words.append((abs(size), more if size > 0 else less))
    if not words:
        return NO_DIRECTION
    chosen = [word for _, word in sorted(words, key=lambda each: -each[0])[:2]]
    return " and ".join(chosen)
