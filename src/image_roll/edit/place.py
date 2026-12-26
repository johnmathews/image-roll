"""Where the camera's own JPG or HEIC lies in the picture of its RAW.

The camera can have cropped its picture or zoomed into it, and it corrects the lens with other
tables than the RAW developer does. So equal shares of the two are not always the same part of the
scene. This module lays the one on the other and measures. A camera crops and zooms about the
middle, so only the size is searched for. Two pictures that are not one photo are refused.
``docs/edit.md`` §1.7.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.edit.shape import Frame, Rect, frame_of
from image_roll.errors import ImageRollError
from image_roll.lut.pair import box

type Floats = NDArray[np.float64]
type Photo = NDArray[np.uint8] | NDArray[np.uint16]

#: The long side of the camera's picture in the search and the measuring. It is small, so that the
#: RAW's noise averages out and soft detail counts. A second measuring at twice the size gained less
#: than a pixel of 7,728 on real pairs.
_SIDE = 320
#: The long side that the RAW's picture is reduced to: a zoom of 2.4 still has all its pixels.
_GROUND = 1536
#: The sizes tried, as a share of the largest that fits the RAW: from a zoom of 5 in the camera to
#: a picture that shows more than the RAW. Each step is this much larger.
_LEAST, _MOST, _STEP = 0.2, 1.06, 1.01
#: How much the two have to be alike, as a correlation. Of made-up pairs, those of two photos came
#: to 0.41 at most, and those of one photo to 0.78 and more unless there was next to nothing to see.
_ALIKE = 0.5
#: The furthest that the middle of the camera's picture may lie off the RAW's, as a share of its
#: side. A RAW developer can keep a few more pixels on one side than the camera does.
_ASIDE = 0.008
#: The furthest that the camera's picture may reach past the RAW's edge, as a share of its side.
_PAST = 0.02
#: The furthest that a point may lie off the measured rectangle, as a share of the RAW's long side.
_BENT = 0.004
#: How far beyond its edges the RAW's picture is carried on, and how much of that is taken in round
#: a part of it, as shares of the long side. The first is the second, _PAST, _ASIDE and a little.
_ROOM = 0.1
_ROUND = 0.04
#: The window over which contrast is evened out, and the noise that 8 bits have by themselves.
_EVEN = 17
_NOISE = 0.0012
_HINT = (
    "Check that both files come from the same press of the shutter. The camera's picture can be "
    "edited without the RAW file."
)


class PlaceError(ImageRollError):
    """The camera's picture cannot be laid on the picture of its RAW."""


@dataclass(frozen=True, slots=True)
class Found:
    """Where the camera's picture lies in the RAW's, in shares of the RAW's.

    It can reach a little past the RAW's edges, where the lens correction cut more away.
    """

    camera: Rect
    #: The furthest that any point still lies off, as a share of the RAW's long side: what a
    #: rectangle cannot say, because the two bend the picture back differently.
    off: float

    def raw_in(self, frame: Frame) -> Rect:
        """Where the RAW lies in the shot's frame, given that the camera's picture stays put."""
        there, here = frame.camera, self.camera
        across, down = there.width / here.width, there.height / here.height
        return Rect(there.left - here.left * across, there.top - here.top * down, across, down)


def find_place(raw: Photo, camera: Photo, name: str) -> Found:
    """Measure where the camera's picture lies in the picture of its RAW.

    Both are upright, sRGB-encoded, of 8 or 16 bits a channel and of any size. Reduced pictures
    of about 2,000 pixels do. ``name`` is the photo's, for the message.

    Raises :class:`PlaceError` where no place can be trusted. The RAW must not be cut then: the
    sizes of the two files do not tell a zoom made in the camera.
    """
    ground, seen = _Ground(_light(raw, _GROUND)), _light(camera, _GROUND)
    whole = frame_of((raw.shape[1], raw.shape[0]), (camera.shape[1], camera.shape[0])).camera
    lies = _fitted(ground, seen, _rough(ground, seen, whole))
    if lies.alike < _ALIKE:
        raise PlaceError(
            f"{name}: the camera's picture could not be laid on the picture of its RAW file. "
            "Either the two do not show the same photo, or it has too little detail to tell.",
            hint=_HINT,
        )
    found = _found(lies, raw.shape[1] / raw.shape[0])
    at = found.camera
    aside = max(abs(at.left + at.width / 2 - 0.5), abs(at.top + at.height / 2 - 0.5))
    if aside > _ASIDE:
        raise PlaceError(
            f"{name}: the camera's picture lies {aside:.1%} aside of the middle of its RAW file. "
            "A camera crops about the middle, so these can be two photos of one scene.",
            hint=_HINT,
        )
    past = max(-at.left, -at.top, at.left + at.width - 1, at.top + at.height - 1)
    if past > _PAST:
        raise PlaceError(
            f"{name}: the camera's picture shows more than the picture of its RAW file: it "
            f"reaches {past:.1%} past an edge.",
            hint=_HINT,
        )
    if found.off > _BENT:
        raise PlaceError(
            f"{name}: the camera's picture and the picture of its RAW file bend differently: a "
            f"point lies up to {found.off:.1%} of the photo off. The two may have had different "
            "lens corrections.",
            hint=_HINT,
        )
    return found


@dataclass(frozen=True, slots=True)
class _Lies:
    """The camera's picture on the RAW's: a rectangle, and how much its corner is bent out."""

    at: Rect
    bend: float = 0.0
    #: The correlation of the two, up to 1.
    alike: float = -1.0


class _Ground:
    """The RAW's picture, carried on past its edges, to take parts from."""

    def __init__(self, light: Image.Image) -> None:
        self.width, self.height = light.size
        self.room = round(_ROOM * max(light.size)) + 1
        self.image = Image.fromarray(np.pad(np.asarray(light), self.room, mode="edge"))

    def part(self, at: Rect, size: tuple[int, int]) -> Image.Image:
        """A part, given in shares, at ``size``."""
        left, top = self.room + at.left * self.width, self.room + at.top * self.height
        right, bottom = left + at.width * self.width, top + at.height * self.height
        edges = (
            max(0.0, left),
            max(0.0, top),
            min(float(self.image.size[0]), right),
            min(float(self.image.size[1]), bottom),
        )
        return self.image.resize(size, Image.Resampling.BICUBIC, box=edges)


def _rough(ground: _Ground, seen: Image.Image, whole: Rect) -> _Lies:
    """Where the camera's picture lies best about the middle, to about a hundredth."""
    size = _reduced(seen.size, _SIDE)
    camera = _detail(np.asarray(seen.resize(size, Image.Resampling.BICUBIC), dtype=np.float64))
    camera_wave = np.conj(np.fft.rfft2(camera))
    best = _Lies(whole)
    for step in range(int(np.log(_MOST / _LEAST) / np.log(_STEP)) + 1):
        share = _MOST / _STEP**step
        width, height = whole.width * share, whole.height * share
        at = Rect((1 - width) / 2, (1 - height) / 2, width, height)
        raw = _detail(np.asarray(ground.part(at, size), dtype=np.float64))
        # Every shift at once, of which only those near the middle count.
        shifts = np.fft.irfft2(np.fft.rfft2(raw) * camera_wave, s=raw.shape)
        far_x = min(size[0] // 2, int(_ASIDE / width * size[0]) + 2)
        far_y = min(size[1] // 2, int(_ASIDE / height * size[1]) + 2)
        near = np.roll(shifts, (far_y, far_x), axis=(0, 1))[: 2 * far_y + 1, : 2 * far_x + 1]
        row, column = np.unravel_index(int(near.argmax()), near.shape)
        alike = float(near[row, column]) / _energy(raw, camera)
        if alike > best.alike:
            left = at.left + (int(column) - far_x) / size[0] * width
            top = at.top + (int(row) - far_y) / size[1] * height
            best = _Lies(Rect(left, top, width, height), 0.0, alike)
    return best


def _fitted(ground: _Ground, seen: Image.Image, lies: _Lies) -> _Lies:
    """The place measured by least squares over the whole picture: a shift, a size and a bend.

    One movement of the whole takes its say from all the detail there is, however little each part
    of a soft photo or of one with much sky has.
    """
    size = _reduced(seen.size, _SIDE)
    width, height = size
    camera = _detail(np.asarray(seen.resize(size, Image.Resampling.BICUBIC), dtype=np.float64))
    x, y = np.meshgrid(np.arange(width) - (width - 1) / 2, np.arange(height) - (height - 1) / 2)
    outward = (x * x + y * y) / _half(size) ** 2
    at, bend = lies.at, lies.bend
    for _ in range(12):
        raw = _detail(_bent(ground, at, size, bend))
        down, across = np.gradient(raw)
        larger = across * x + down * y
        terms = np.stack([across, down, larger, larger * outward])[:, 3:-3, 3:-3].reshape(4, -1)
        left = (camera - raw)[3:-3, 3:-3].ravel()
        system, answer = terms @ terms.T, terms @ left
        system[np.diag_indices(4)] += 1e-9
        shift_x, shift_y, more, bent = np.linalg.solve(system, answer)
        shift_x, shift_y = np.clip([shift_x, shift_y], -2, 2)
        more, bent = np.clip([more, bent], -0.01, 0.01)
        bend = min(_ROUND, max(-_ROUND, bend + float(bent)))
        at = Rect(
            float(at.left + at.width * (shift_x / width - more / 2)),
            float(at.top + at.height * (shift_y / height - more / 2)),
            float(at.width * (1 + more)),
            float(at.height * (1 + more)),
        )
        if max(abs(shift_x), abs(shift_y), (abs(more) + abs(bent)) * _half(size)) < 0.01:
            break
    raw = _detail(_bent(ground, at, size, bend))
    return _Lies(at, bend, float((raw * camera).sum()) / _energy(raw, camera))


def _found(lies: _Lies, raw_ratio: float) -> Found:
    """The rectangle nearest to a bent one, and how far its points lie off it at most."""
    at = lies.at
    # Points of the picture, with half its diagonal as 1.
    across, down = at.width * raw_ratio, at.height
    x, y = np.meshgrid(np.linspace(-1, 1, 65), np.linspace(-1, 1, 65) * down / across)
    far = np.hypot(x, y) / np.hypot(1, down / across)
    more = lies.bend * float((far**4).sum() / (far**2).sum())
    off = float(np.abs(lies.bend * far**3 - more * far).max())
    raw_long = max(raw_ratio, 1.0)
    return Found(
        Rect(
            at.left - at.width * more / 2,
            at.top - at.height * more / 2,
            at.width * (1 + more),
            at.height * (1 + more),
        ),
        off * float(np.hypot(across, down)) / 2 / raw_long,
    )


def _bent(ground: _Ground, at: Rect, size: tuple[int, int], bend: float) -> Floats:
    """A part of the RAW's picture with each point taken from ``bend`` times its distance from the
    middle, cubed, further out. The corner's distance is 1."""
    width, height = size
    # A wider part, so that there is something to take from past the edges.
    wide = high = round(max(size) * _ROUND)
    part = ground.part(
        Rect(
            at.left - at.width * wide / width,
            at.top - at.height * high / height,
            at.width * (1 + 2 * wide / width),
            at.height * (1 + 2 * high / height),
        ),
        (width + 2 * wide, height + 2 * high),
    )

    def source(x: int, y: int) -> tuple[float, float]:
        from_x, from_y = x - width / 2, y - height / 2
        more = 1 + bend * (from_x**2 + from_y**2) / _half(size) ** 2
        return wide + width / 2 + from_x * more, high + height / 2 + from_y * more

    columns = [round(width * step / 16) for step in range(17)]
    rows = [round(height * step / 16) for step in range(17)]
    mesh = [
        (
            (x, y, to_x, to_y),
            (*source(x, y), *source(x, to_y), *source(to_x, to_y), *source(to_x, y)),
        )
        for x, to_x in pairwise(columns)
        for y, to_y in pairwise(rows)
        if to_x > x and to_y > y
    ]
    return np.asarray(
        part.transform(size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC),
        dtype=np.float64,
    )


def _detail(light: Floats) -> Floats:
    """Where things are, without the brightness and contrast that two developments differ in.

    Contrast is evened out over a small window. A window with no more in it than noise counts for
    little, so an empty sky says nothing.
    """
    mean = box(light, _EVEN)
    contrast = np.maximum(box(light * light, _EVEN) - mean * mean, 0)
    quick = light - box(light, 3)
    # The calmest tenth of the photo tells its noise. An average over 9 pixels hides a part of it.
    noise = 1.06 * float(np.percentile(np.sqrt(np.maximum(box(quick * quick, _EVEN), 0)), 10))
    noise = max(noise, _NOISE)
    counts = contrast / (contrast + (2 * noise) ** 2)
    return np.asarray((light - mean) / np.sqrt(contrast + 1e-12) * counts, dtype=np.float64)


def _energy(one: Floats, other: Floats) -> float:
    return float(np.sqrt((one * one).sum() * (other * other).sum())) + 1e-9


def _half(size: tuple[int, int]) -> float:
    return float(np.hypot(*size)) / 2


def _reduced(size: tuple[int, int], side: int) -> tuple[int, int]:
    scale = side / max(size)
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))


def _light(photo: Photo, most: int) -> Image.Image:
    """How light each point is, 0 to 1, with ``most`` pixels on the long side at most."""
    if photo.ndim != 3 or photo.shape[2] != 3 or photo.dtype not in (np.uint8, np.uint16):
        raise ValueError(
            f"a photo has three colours of 8 or 16 bits, not {photo.dtype} of {photo.shape}"
        )
    white = np.float32(np.iinfo(photo.dtype).max)
    size = (photo.shape[1], photo.shape[0])
    if max(size) > most:
        size = _reduced(size, most)
    light = np.zeros((size[1], size[0]), np.float32)
    for band, share in enumerate((0.3, 0.6, 0.1)):
        colour = Image.fromarray(photo[..., band].astype(np.float32) / white)
        light += np.float32(share) * np.asarray(colour.resize(size, Image.Resampling.BICUBIC))
    return Image.fromarray(light)
