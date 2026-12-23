"""The chart: a picture of every node of a LUT, for an editor to develop with a preset.

It is a HALD of level 8: 512 by 512 pixels, one for each of the 64 x 64 x 64 nodes, red
moving fastest, then green, then blue. ``docs/presets.md`` §3 has the measurements behind
the size.

A chart exported with no preset must come back unchanged. When it does not, the editor
altered it on import or export, and it alters a photo the same way. :func:`change_from_chart`
says by how much. :func:`undo_change` finds the way back, and :meth:`Undo.correct` takes the
change out of a preset's LUT. Both check their own result and refuse rather than guess.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.apply import sample
from image_roll.lut.colour import delta_e
from image_roll.lut.cube import Lut
from image_roll.lut.errors import ExportError
from image_roll.lut.tiff import read_rgb16, write_rgb16

CHART_NODES = 64
CHART_SIDE = 512

_WHITE = 65535

#: The bend at which a chart is no look any more: the mean second difference along an axis, in
#: units of a full step. 225 real tables and the harshest made-up looks stay at 0.7 or less.
#: Grain and a quarter turn go above 1.2.
_MOST_BEND = 1.0

#: How much sharper the table may bend where the chart starts a new row of blocks than between
#: those places (:func:`_seam`). Real looks stay under 0.1 and the worst made-up one at 0.3.
#: Whatever moves or mixes pixels goes above it: a crop, a mirror image, blur, sharpening.
_MOST_SEAM = 0.4

#: The change, in CIEDE2000, from which an untouched chart counts as altered: about 1 is the
#: smallest difference seen side by side. An average is noticed sooner than one odd colour.
_VISIBLE_LARGEST = 1.0
_VISIBLE_MEAN = 0.2

_RESET = "Reset every setting of the chart without a preset, and export every chart again."

_UNDO_ROUNDS = 300
#: After this many rounds the search stops when most nodes still move. Under the steepest change
#: that can be undone a fifth of them do, and under one that swaps the channels nine in ten.
_UNDO_LOOK = 100
#: A node is settled when a further step would move it by less than this, 6 of 65,535.
_SETTLED = 1e-4
#: The share of nodes that may stay visibly off after the undo. One layer of nodes on one of the
#: table's six sides is 1.6%, so under this limit what is missed is a part of the rim, such as
#: the darkest colours under slightly lifted blacks.
_MOST_MISSED = 0.01
#: The share of the chart's colours the finished LUT may get visibly wrong. A sound correction
#: has none (its worst is about 0.7), so this only allows for a stray one.
_MOST_WRONG = 0.001


@dataclass(frozen=True, slots=True)
class Change:
    """How far an untouched export lies from the chart, in CIEDE2000."""

    mean: float
    largest: float

    @property
    def visible(self) -> bool:
        return self.largest > _VISIBLE_LARGEST or self.mean > _VISIBLE_MEAN


def chart_pixels() -> NDArray[np.uint16]:
    """The chart as 16-bit pixels."""
    nodes = Lut.identity(CHART_NODES).table.astype(np.float64)
    pixels: NDArray[np.uint16] = np.rint(nodes * _WHITE).astype(np.uint16)
    return pixels.reshape(CHART_SIDE, CHART_SIDE, 3)


def write_chart(path: Path) -> None:
    """Write the chart as an uncompressed 16-bit sRGB TIFF. A file already there is kept."""
    write_rgb16(path, chart_pixels())


def read_chart(path: Path, *, title: str = "") -> Lut:
    """The LUT an exported chart holds. A chart exported wrongly raises ``ExportError``."""
    pixels = read_rgb16(path, size=(CHART_SIDE, CHART_SIDE))
    # A node lies between two 16-bit values, so the chart holds it rounded. A value that came
    # back unchanged stands for the node itself, which makes an untouched chart the identity.
    exact = Lut.identity(CHART_NODES).table
    values = (pixels / _WHITE).astype(np.float32).reshape(exact.shape)
    table = np.where((pixels == chart_pixels()).reshape(exact.shape), exact, values)
    _check_places(path, table)
    return Lut(table, title)


def _check_places(path: Path, table: NDArray[np.float32]) -> None:
    """Refuse a chart whose pixels moved or mixed, which its form does not show."""
    bend = max(
        float(np.abs(np.diff(table, n=2, axis=axis)).mean()) * (CHART_NODES - 1)
        for axis in range(3)
    )
    if bend > _MOST_BEND or _seam(table) > _MOST_SEAM:
        raise ExportError(
            f"{path} is not the chart with only its colours changed: neighbouring pixels have "
            "moved or mixed.",
            hint="Undo any crop, rotation or flip, set sharpening, noise reduction, vignetting "
            "and grain to 0, and export the chart again.",
        )
    light = table.sum(axis=-1)
    if all(float((light.take(-1, axis) - light.take(0, axis)).mean()) < 0 for axis in range(3)):
        raise ExportError(
            f"{path} gets darker where the chart gets lighter: it was turned by half a turn, or "
            "its preset makes a negative.",
            hint="Turn the chart back and export it again. A preset that makes a true negative "
            "cannot be told from that, and cannot be converted.",
        )


def _seam(table: NDArray[np.float32]) -> float:
    """How much the table bends along green at the chart's own seams, and only there.

    In the chart, eight steps of green lie side by side and the ninth starts a new row. A look
    knows nothing of that. A distortion of the picture does, so its trace is a bend at every
    eighth step. A look that bends there by chance, such as a clip at the middle, bends along
    blue at the same steps, where the chart has no seam, and that much is taken off.
    """

    def excess(axis: int) -> float:
        others = tuple(other for other in range(4) if other != axis)
        bends = np.abs(np.diff(table, n=2, axis=axis)).mean(axis=others)
        at_seam = np.arange(len(bends)) % 8 >= 6
        slope = float(np.abs(np.diff(table, axis=axis)).mean())
        return float(bends[at_seam].mean() - bends[~at_seam].mean()) / (slope + 1e-6)

    blue, green = 0, 1
    return excess(green) - max(0.0, excess(blue))


def change_from_chart(untouched: Lut) -> Change:
    """How much the editor changed a chart that was exported with no preset."""
    difference = delta_e(Lut.identity(untouched.size).table, untouched.table)
    return Change(mean=float(difference.mean()), largest=float(difference.max()))


@dataclass(frozen=True, slots=True, eq=False)
class Undo:
    """The way back from what the editor makes of the chart to the chart itself."""

    untouched: Lut
    #: For each node, the chart colour that the editor turned into it.
    source: NDArray[np.float32]
    #: The share of nodes that no chart colour comes visibly close to, and the worst distance.
    missed: float
    worst: float

    def correct(self, preset: Lut) -> tuple[Lut, float]:
        """The preset's LUT without the editor's own change, and its largest error (CIEDE2000).

        The preset's chart went through both. The result turns a picture the editor exported
        without the preset into the one it exports with it. That is checked on every colour of
        the chart, and a LUT that does not do it raises ``ExportError``.
        """
        lut = Lut(sample(preset, self.source), preset.title)
        error = delta_e(sample(lut, self.untouched.table), preset.table)
        wrong, worst = float((error > _VISIBLE_LARGEST).mean()), float(error.max())
        if wrong > _MOST_WRONG:
            raise ExportError(
                f"The change to the untouched chart cannot be taken out of {preset.title}: the "
                f"LUT would be wrong for {wrong:.1%} of the colours, by up to {worst:.1f} (dE00). "
                "The change made different colours the same, and the preset still tells them "
                "apart.",
                hint=_RESET,
            )
        return lut, worst


def undo_change(untouched: Lut) -> Undo:
    """Find, for each node, the chart colour that the untouched export turned into it.

    The extragradient method: each node looks one step ahead, and moves by what it finds there.
    A node halves its own step when the change is too steep for it and lengthens it when not.
    So it arrives for any change that never turns a colour back on its way, however steep. The
    result is then sent forward through the change. ``ExportError`` says when too much is off,
    and whether those colours were lost or only not found.
    """
    wanted = Lut.identity(untouched.size).table.reshape(-1, 3)
    source = wanted.copy()
    step = np.ones((len(wanted), 1), dtype=np.float32)
    moving = np.arange(len(wanted))
    for done in range(_UNDO_ROUNDS):
        here, target, length = source[moving], wanted[moving], step[moving]
        short = target - sample(untouched, here)
        active = np.abs(np.clip(here + short, 0, 1) - here).max(axis=1) >= _SETTLED
        moving = moving[active]
        if not len(moving) or (done == _UNDO_LOOK and len(moving) > len(wanted) / 2):
            break
        here, target, length, short = here[active], target[active], length[active], short[active]
        ahead = np.clip(here + length * short, 0, 1)
        short_ahead = target - sample(untouched, ahead)
        turned = length * np.linalg.norm(short_ahead - short, axis=1, keepdims=True)
        safe = turned <= 0.9 * np.linalg.norm(ahead - here, axis=1, keepdims=True)
        source[moving] = np.where(safe, np.clip(here + length * short_ahead, 0, 1), here)
        step[moving] = np.where(safe, np.minimum(length * 1.5, 64), length / 2)

    reached = sample(untouched, source)
    error = delta_e(reached, wanted)
    missed, worst = error > _VISIBLE_LARGEST, float(error.max())
    share = float(missed.mean())
    if share > _MOST_MISSED:
        raise ExportError(
            "The change to the chart exported without a preset cannot be undone. "
            + _why_missed(untouched, missed, np.abs(reached - wanted).max(axis=1)),
            hint=_RESET,
        )
    return Undo(untouched, source.reshape(untouched.table.shape), share, worst)


def _why_missed(untouched: Lut, missed: NDArray[np.bool_], gap: NDArray[np.float32]) -> str:
    """Tell nodes the change never produces, which are lost, from nodes it does produce.

    A node counts as produced when a colour of the untouched export rounds to it. One missed by
    less than a step may still lie just outside what the change produces, so it counts as lost.
    """
    size = untouched.size
    places = np.rint(np.clip(untouched.table.reshape(-1, 3), 0, 1) * (size - 1)).astype(np.int64)
    produced = np.zeros(size**3, dtype=np.bool_)
    produced[places @ np.array([1, size, size**2])] = True
    findable = produced & (gap > 1 / (size - 1))
    lost = float((missed & ~findable).mean())
    not_found = float((missed & findable).mean())
    reasons = []
    if lost >= 0.0005:
        reasons.append(f"It never gives {lost:.1%} of the colours: they were clipped or faded away")
    if not_found >= 0.0005:
        reasons.append(f"For {not_found:.1%} of the colours no way back was found")
    return ". ".join(reasons) + "."
