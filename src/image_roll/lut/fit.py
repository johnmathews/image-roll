"""Fit a LUT that turns one program's rendering of a camera's photos into another's.

Every pair of pictures (``pair``) gives evidence: this colour became that colour. The LUT is the
table that follows the evidence and is otherwise as smooth and as near to doing nothing as it
can be. So it follows a photo where there are photos, carries on smoothly where they end, and
fades out to about no change over a third of the colour space or a little more.

This is regularised lattice regression. It is written from the idea, not from anyone's code.
``docs/matching.md`` §4 has the measurements behind the numbers here.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.apply import corners, sample
from image_roll.lut.cube import Lut
from image_roll.lut.errors import MatchError, PairError
from image_roll.lut.pair import Alignment, Colours, Mask, Picture, halve

#: The nodes along each side of the fitted table.
NODES = 33
#: How much the table resists bending, against the evidence of one well-shown colour.
SMOOTHNESS = 3.0
#: How much it is held to doing nothing. With the smoothness it sets how far from the last
#: evidence a change fades out: that distance grows with the fourth root of their ratio.
HOLD = 0.001

#: The largest difference between a colour and those beside it, 0 to 1 and per channel, at which
#: it still counts. Where the picture changes faster, a small shift would give wrong evidence.
MOST_CHANGE = 0.08
#: Colours are gathered in cells this wide, so that a large sky counts as a few colours and not
#: as a hundred thousand pixels.
_CELLS = 64
#: How many averages of one photo make a cell's evidence half as strong as it can get.
_ENOUGH = 6.0
#: The distance, 0 to 1, from which evidence that disagrees with the rest loses its pull.
_ODD = 0.02

#: The tables fitted one after another, each starting from the one before.
_SIZES = (9, 17, NODES)
_ROUNDS = 4
_STEPS = 1000
#: How exactly each round is solved. Ten times as exact takes twice as long, and moves the
#: photos' own colours by 0.004 on average and 0.2 at most (CIEDE2000).
_CLOSE = 1e-4
#: The evidence, summed over all photos, from which a cell counts as shown.
_SHOWN = 0.5
#: The fewest cells of evidence that make a fit.
_FEWEST = 50


@dataclass(frozen=True, slots=True, eq=False)
class Evidence:
    """What one pair shows: colours of the first picture and what the second makes of them."""

    colours: Colours
    wanted: Colours
    #: How strong each one is, 0 to 1.
    weight: NDArray[np.float32]
    #: Per channel, -1 where the second picture is clipped to black and 1 where to white.
    clipped: NDArray[np.int8]
    #: The share of the photo inside the frame that was left out, for a change of colour close
    #: by, and for clipping.
    left_out_edges: float
    left_out_clipped: float


def gather(
    first: Picture,
    second: Picture,
    alignment: Alignment,
    name: str,
    *,
    laid: tuple[Colours, Mask] | None = None,
) -> Evidence:
    """The evidence of one pair. Both pictures must have been read with ``clipping``.

    ``laid`` is what the alignment made of the second one's colours, when that is known already.
    """
    assert first.black is not None and first.white is not None
    assert second.black is not None and second.white is not None
    shape = first.colours.shape
    wanted, inside = laid or alignment.bring(second.colours, shape)
    # Most pictures have no clipped pixel at one end, and then there is nothing to move.
    black, white = (
        alignment.bring(shares, shape)[0] if shares.any() else np.zeros(shape, dtype=np.float32)
        for shares in (second.black, second.white)
    )
    inside = halve(inside[..., None].astype(np.float32))[..., 0] == 1
    colours, wanted = halve(first.colours), halve(wanted)

    calm = _calm(colours) & _calm(wanted)
    # A first picture that is clipped has lost the colour: many different ones look like it.
    lost = halve(np.maximum(first.black, first.white).astype(np.float32)).any(axis=-1)
    # In the second, clipped through and through says "at least this bright". In part, the
    # average is of nothing that is there.
    black, white = halve(black), halve(white)
    partly = (((black > 0) & (black < 255)) | ((white > 0) & (white < 255))).any(axis=-1)
    clipped = (white == 255).astype(np.int8) - (black == 255).astype(np.int8)
    good = inside & calm & ~lost & ~partly
    total = max(1, int(inside.sum()))
    evidence = _in_cells(colours[good], wanted[good], clipped[good])
    if len(evidence[0]) == 0:
        raise PairError(
            f"{name}: nothing in this photo can be used: every part of it is clipped or changes "
            "too quickly.",
            hint="Leave it out, and use a photo with calmer areas that are not clipped.",
        )
    return Evidence(
        *evidence,
        left_out_edges=float((inside & ~calm).sum()) / total,
        left_out_clipped=float((inside & calm & (lost | partly)).sum()) / total,
    )


def _calm(colours: Colours) -> Mask:
    """Where a colour and the eight round it are nearly the same."""
    high, low = colours.copy(), colours.copy()
    for axis in (0, 1):
        for target, pick in ((high, np.maximum), (low, np.minimum)):
            source = np.moveaxis(target.copy(), axis, 0)
            view = np.moveaxis(target, axis, 0)
            view[1:] = pick(view[1:], source[:-1])
            view[:-1] = pick(view[:-1], source[1:])
    return np.asarray((high - low).max(axis=-1) <= MOST_CHANGE, dtype=np.bool_)


def _in_cells(
    colours: Colours, wanted: Colours, clipped: NDArray[np.int8]
) -> tuple[Colours, Colours, NDArray[np.float32], NDArray[np.int8]]:
    """The averages of each cell of colours, with those clipped another way kept apart."""
    cell = np.minimum((colours * _CELLS).astype(np.int64), _CELLS - 1)
    key = cell @ np.array([1, _CELLS, _CELLS**2]) * 27 + (clipped + 1) @ np.array([1, 3, 9])
    keys, place, count = np.unique(key, return_inverse=True, return_counts=True)

    def averaged(values: Colours) -> Colours:
        sums = [np.bincount(place, values[:, channel], len(keys)) for channel in range(3)]
        return (np.stack(sums, axis=-1) / count[:, None]).astype(np.float32)

    ways = keys[:, None] % 27 // np.array([1, 3, 9]) % 3 - 1
    weight = (count / (count + _ENOUGH)).astype(np.float32)
    return averaged(colours), averaged(wanted), weight, ways.astype(np.int8)


@dataclass(frozen=True, slots=True, eq=False)
class Coverage:
    """Which colours the pairs showed. The colour space is cut into 32 cells a side."""

    #: By blue, green and red. A cell counts when it, or one that touches it, has evidence.
    cells: Mask

    @classmethod
    def of(cls, evidence: Sequence[Evidence]) -> Coverage:
        side = NODES - 1
        colours = np.concatenate([each.colours for each in evidence])
        cell = np.minimum((colours * side).astype(np.int64), side - 1)
        strength = np.concatenate([each.weight for each in evidence])
        shown = np.bincount(cell @ np.array([1, side, side**2]), strength, side**3) >= _SHOWN
        cells = shown.reshape(side, side, side)
        for axis in range(3):
            along = np.moveaxis(cells, axis, 0)
            wider = along.copy()
            wider[1:] |= along[:-1]
            wider[:-1] |= along[1:]
            cells = np.moveaxis(wider, 0, axis)
        return cls(cells)

    @classmethod
    def unpacked(cls, packed: bytes) -> Coverage:
        """The coverage that ``np.packbits(cells)`` gave these bytes."""
        side = NODES - 1
        bits = np.unpackbits(np.frombuffer(packed, dtype=np.uint8))
        return cls(bits.astype(np.bool_).reshape(side, side, side))

    @property
    def share(self) -> float:
        """The share of the whole colour space. Most of it holds colours no photo has."""
        return float(self.cells.mean())

    def covers(self, colours: Colours) -> Mask:
        """Which of these colours, an array of any shape ending in 3, the pairs showed."""
        side = NODES - 1
        cell = np.clip((colours * side).astype(np.int64), 0, side - 1)
        return np.asarray(self.cells[cell[..., 2], cell[..., 1], cell[..., 0]], dtype=np.bool_)


def fit_lut(evidence: Sequence[Evidence], *, title: str = "", nodes: int = NODES) -> Lut:
    """The LUT that follows the evidence of all pairs. ``MatchError`` when there is too little.

    ``nodes`` is one of 9, 17 and 33. The small tables are quick, and rougher.
    """
    if sum(len(each.colours) for each in evidence) < _FEWEST:
        raise MatchError(
            "The photos show too few colours to fit a LUT to.",
            hint="Use more photos, as different from one another as possible.",
        )
    colours = np.concatenate([each.colours for each in evidence])
    wanted = np.concatenate([each.wanted for each in evidence])
    strength = np.concatenate([each.weight for each in evidence]).astype(np.float64)
    clipped = np.concatenate([each.clipped for each in evidence])
    aim = (wanted - colours).astype(np.float64)
    # Coarse tables first: they find the wide, slow part of the change in a few steps, which a
    # fine table would need thousands for.
    grids = [_Grid.of(size, colours) for size in _SIZES if size <= nodes]

    change = np.empty((nodes**3, 3))
    for channel in range(3):
        column = np.zeros(_SIZES[0] ** 3)
        for grid, finer in zip(grids, [*grids[1:], None], strict=True):
            for _ in range(_ROUNDS):
                off = grid.seen(column) - aim[:, channel]
                # Evidence that disagrees counts less, in steps, so that a local change in one
                # photo does not bend the table for all.
                weight = strength / np.maximum(1, np.abs(off) / _ODD)
                # Clipped evidence says "at least white": a result beyond white agrees with it.
                weight[clipped[:, channel] * off > 0] = 0
                column = _solve(grid, weight, aim[:, channel], column)
            if finer is not None:
                column = _finer(column, grid.size)
        change[:, channel] = column
    table = Lut.identity(nodes).table + change.reshape(nodes, nodes, nodes, 3)
    return Lut(table.astype(np.float32), title)


def seen_through(evidence: Evidence, lut: Lut) -> Evidence:
    """The same evidence when ``lut`` has been applied to the first picture."""
    return replace(evidence, colours=np.clip(sample(lut, evidence.colours), 0, 1))


def followed_by(first: Lut, second: Lut, *, title: str = "") -> Lut:
    """One LUT that does what the two do one after the other, at the first one's nodes."""
    return Lut(sample(second, first.table), title)


@dataclass(frozen=True, slots=True, eq=False)
class _Grid:
    """A table's nodes, and how each piece of evidence is mixed from four of them."""

    size: int
    index: NDArray[np.int32]
    share: NDArray[np.float64]

    @classmethod
    def of(cls, size: int, colours: Colours) -> _Grid:
        mix = corners(size, np.clip(colours, 0, 1) * np.float32(size - 1))
        return cls(
            size,
            np.stack([where for where, _ in mix]),
            np.stack([part for _, part in mix]).astype(np.float64),
        )

    def seen(self, nodes: NDArray[np.float64]) -> NDArray[np.float64]:
        """What the table gives for each piece of evidence."""
        values: NDArray[np.float64] = (nodes[self.index] * self.share).sum(axis=0)
        return values

    def onto_nodes(self, values: NDArray[np.float64]) -> NDArray[np.float64]:
        """The other way: each piece's value spread over its four nodes."""
        spread = (self.share * values).ravel()
        return np.bincount(self.index.ravel(), spread, self.size**3)

    def pull(self, weight: NDArray[np.float64]) -> _Pull:
        """How the evidence, with these weights, ties the nodes to one another."""
        size, total = self.size, self.size**3
        # The four nodes of a colour lie on a path through its cell, so two of them are always
        # one of these seven steps apart in the table laid flat.
        steps = (1, size, size**2, 1 + size, size + size**2, 1 + size**2, 1 + size + size**2)
        kind = np.zeros(steps[-1] + 1, dtype=np.int64)
        kind[list(steps)] = np.arange(len(steps))
        ties = np.zeros(len(steps) * total)
        for one in range(4):
            for other in range(one + 1, 4):
                place = kind[self.index[other] - self.index[one]] * total + self.index[one]
                share = weight * self.share[one] * self.share[other]
                ties += np.bincount(place, share, len(ties))
        itself = np.bincount(self.index.ravel(), (self.share**2 * weight).ravel(), total)
        return _Pull(steps, itself, ties.reshape(len(steps), total))


@dataclass(frozen=True, slots=True, eq=False)
class _Pull:
    """The evidence gathered at the nodes. Its size does not grow with the number of photos."""

    steps: tuple[int, ...]
    #: What ties each node to itself, and to the node each step further on.
    itself: NDArray[np.float64]
    ties: NDArray[np.float64]

    def on(self, nodes: NDArray[np.float64]) -> NDArray[np.float64]:
        result: NDArray[np.float64] = self.itself * nodes
        for step, ties in zip(self.steps, self.ties, strict=True):
            result[:-step] += ties[:-step] * nodes[step:]
            result[step:] += ties[:-step] * nodes[:-step]
        return result


def _solve(
    grid: _Grid,
    weight: NDArray[np.float64],
    aim: NDArray[np.float64],
    start: NDArray[np.float64],
) -> NDArray[np.float64]:
    """The change at each node, for one channel: conjugate gradients on the normal equations."""
    # The same bend per colour, whatever the size of the table's steps.
    wider = (NODES - 1) / (grid.size - 1)
    smooth, hold = SMOOTHNESS / wider, HOLD * wider**3
    evidence, bend = grid.pull(weight), _Bend.of(grid.size)

    def pulled(nodes: NDArray[np.float64]) -> NDArray[np.float64]:
        return evidence.on(nodes) + smooth * bend.on(nodes) + hold * nodes

    scale = grid.onto_nodes(grid.share * weight) + smooth * _BEND_AT_NODE + hold
    wanted = grid.onto_nodes(weight * aim)
    nodes = start.copy()
    rest = wanted - pulled(nodes)
    ready = rest / scale
    way = ready.copy()
    size = float(rest @ ready)
    limit = _CLOSE**2 * float((wanted**2 / scale).sum())
    for _ in range(_STEPS):
        if size <= limit:
            break
        push = pulled(way)
        length = size / float(way @ push)
        nodes += length * way
        rest -= length * push
        ready = rest / scale
        size, before = float(rest @ ready), size
        way = ready + size / before * way
    return nodes


#: What :class:`_Bend` makes of a node by itself, away from the table's sides.
_BEND_AT_NODE = 42


@dataclass(frozen=True, slots=True, eq=False)
class _Bend:
    """How a table's bending changes with each node.

    The bending is the sum of the squared second differences, along and across the axes. A
    table that is a straight stretch of colours, whatever its slope, does not bend.
    """

    #: What the squared first and second differences along one axis make of its nodes.
    first: NDArray[np.float64]
    second: NDArray[np.float64]

    @classmethod
    def of(cls, size: int) -> _Bend:
        nodes = np.eye(size)
        once, twice = np.diff(nodes, axis=0), np.diff(nodes, 2, axis=0)
        return cls(once.T @ once, twice.T @ twice)

    def on(self, nodes: NDArray[np.float64]) -> NDArray[np.float64]:
        size = len(self.first)
        table = nodes.reshape(size, size, size)
        # Along the third axis and the second, and what the two make together with the first.
        third, middle = table @ self.first, self.first @ table
        across = self.first @ (third + middle).reshape(size, -1)
        result = (self.second @ table.reshape(size, -1) + 2 * across).reshape(table.shape)
        result += self.second @ table + table @ self.second + 2 * (self.first @ third)
        flat: NDArray[np.float64] = result.reshape(-1)
        return flat


def _finer(nodes: NDArray[np.float64], size: int) -> NDArray[np.float64]:
    """The same change on a table with a node more between every two."""
    table = nodes.reshape(size, size, size)
    for axis in range(3):
        view = np.moveaxis(table, axis, 0)
        wider = np.empty((2 * size - 1, *view.shape[1:]))
        wider[::2] = view
        wider[1::2] = (view[1:] + view[:-1]) / 2
        table = np.moveaxis(wider, 0, axis)
    return table.reshape(-1)
