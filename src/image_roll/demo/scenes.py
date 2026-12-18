"""The demo roll's pictures, drawn with Pillow.

Each scene is a simple drawing of a place: flat shapes over a graded sky. They
are told apart at a glance and by the analysis, whose difference hash sees their
large shapes. A scene takes a ``shift`` in pixels that moves its subject a
little, so the frames of one burst differ the way hand-held frames do.

Nothing here is a photograph, and nothing is read from disk or the network.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

import numpy as np
from PIL import Image, ImageDraw

#: Width and height of a landscape frame, in pixels.
FRAME = (960, 640)
#: Shapes are drawn at this multiple of the frame and reduced, which smooths their edges.
_SCALE = 2

type Colour = tuple[int, int, int]
type Point = tuple[float, float]


class _Pen:
    """A canvas in frame coordinates, with the few shapes the scenes share."""

    def __init__(self, size: tuple[int, int], top: Colour, bottom: Colour) -> None:
        self.width, self.height = size
        rows = np.linspace(np.array(top, float), np.array(bottom, float), self.height * _SCALE)
        pixels = np.repeat(rows[:, None, :], self.width * _SCALE, axis=1)
        self._image = Image.fromarray(pixels.astype(np.uint8), "RGB")
        self._draw = ImageDraw.Draw(self._image)

    def shape(self, points: Sequence[Point], fill: Colour) -> None:
        self._draw.polygon([(x * _SCALE, y * _SCALE) for x, y in points], fill=fill)

    def box(self, left: float, top: float, right: float, bottom: float, fill: Colour) -> None:
        self._draw.rectangle(
            (left * _SCALE, top * _SCALE, right * _SCALE, bottom * _SCALE), fill=fill
        )

    def disc(self, x: float, y: float, radius: float, fill: Colour) -> None:
        self._draw.ellipse(
            (
                (x - radius) * _SCALE,
                (y - radius) * _SCALE,
                (x + radius) * _SCALE,
                (y + radius) * _SCALE,
            ),
            fill=fill,
        )

    def stroke(self, points: Sequence[Point], fill: Colour, width: float = 2) -> None:
        self._draw.line(
            [(x * _SCALE, y * _SCALE) for x, y in points], fill=fill, width=round(width * _SCALE)
        )

    def ridge(self, level: float, rise: float, waves: float, phase: float, fill: Colour) -> None:
        """Ground from a wavy line at ``level`` down to the bottom edge."""
        points: list[Point] = [
            (x, level - rise * math.sin(phase + waves * math.tau * x / self.width))
            for x in range(0, self.width + 16, 16)
        ]
        self.shape([*points, (self.width, self.height), (0, self.height)], fill)

    def person(self, x: float, feet: float, height: float, fill: Colour) -> None:
        """A standing figure: head, coat and legs."""
        head = height * 0.09
        self.disc(x, feet - height + head, head, fill)
        self.shape(
            [
                (x - height * 0.13, feet - height * 0.42),
                (x - height * 0.09, feet - height * 0.8),
                (x + height * 0.09, feet - height * 0.8),
                (x + height * 0.13, feet - height * 0.42),
            ],
            fill,
        )
        self.stroke([(x - height * 0.05, feet - height * 0.44), (x - height * 0.09, feet)], fill, 5)
        self.stroke([(x + height * 0.05, feet - height * 0.44), (x + height * 0.1, feet)], fill, 5)

    def finish(self) -> Image.Image:
        return self._image.resize((self.width, self.height), Image.Resampling.LANCZOS)


def _hills(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (112, 164, 214), (226, 222, 196))
    pen.disc(760 + shift, 130, 44, (232, 226, 190))
    pen.ridge(330, 46, 1.0, 0.6, (124, 156, 150))
    pen.ridge(410, 38, 1.5, 2.4, (92, 128, 104))
    pen.ridge(500, 30, 0.8, 4.4, (64, 98, 70))
    pen.shape([(430, 640), (520, 500), (548, 500), (560, 640)], (196, 178, 132))
    pen.box(236 + shift, 388, 246 + shift, 470, (58, 44, 34))
    pen.disc(241 + shift, 372, 40, (38, 74, 48))
    return pen.finish()


def _lighthouse(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (70, 62, 112), (228, 144, 92))
    pen.disc(640, 372, 30, (232, 214, 170))
    pen.box(0, 380, 960, 640, (52, 66, 104))
    for row in range(8):
        y = 396 + row * 26
        pen.stroke([(560 - row * 12, y), (720 + row * 12, y)], (206, 150, 116), 3)
    pen.ridge(430, 58, 0.5, 1.2, (34, 36, 54))
    x = 250 + shift
    pen.shape([(x - 20, 380), (x - 12, 232), (x + 12, 232), (x + 20, 380)], (222, 216, 204))
    pen.box(x - 16, 286, x + 16, 312, (170, 52, 44))
    pen.box(x - 14, 336, x + 14, 358, (170, 52, 44))
    pen.box(x - 16, 210, x + 16, 232, (40, 40, 52))
    pen.disc(x, 220, 8, (232, 220, 160))
    return pen.finish()


def _street(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (206, 186, 150), (188, 164, 128))
    pen.box(0, 520, 960, 640, (128, 122, 114))
    pen.box(80, 180, 330, 420, (52, 74, 86))
    pen.stroke([(205, 180), (205, 420)], (206, 186, 150), 6)
    pen.stroke([(80, 300), (330, 300)], (206, 186, 150), 6)
    pen.box(560, 200, 700, 520, (40, 58, 60))
    pen.box(574, 216, 686, 380, (86, 112, 116))
    for stripe in range(8):
        left = 520 + stripe * 30
        fill = (176, 58, 48) if stripe % 2 == 0 else (224, 214, 198)
        pen.shape([(left, 150), (left + 30, 150), (left + 24, 196), (left - 6, 196)], fill)
    pen.box(796, 300, 806, 520, (60, 62, 70))
    pen.box(776, 262, 826, 304, (56, 92, 150))
    x = 420 + shift
    pen.shape([(x + 10, 520), (x + 150, 560), (x + 150, 572), (x, 528)], (108, 100, 92))
    pen.person(x, 522, 190, (34, 34, 42))
    pen.box(x + 22, 420, x + 44, 450, (34, 34, 42))
    return pen.finish()


def _portrait(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (74, 58, 50), (48, 40, 40))
    for column in range(2):
        for row in range(2):
            left, top = 660 + column * 130, 90 + row * 150
            pen.box(left, top, left + 112, top + 132, (214, 186, 128))
    pen.box(80, 110, 250, 330, (96, 78, 62))
    pen.box(96, 126, 234, 314, (128, 110, 84))
    x = 480 + shift
    pen.shape([(x - 250, 640), (x - 150, 470), (x + 150, 470), (x + 250, 640)], (46, 70, 98))
    pen.shape([(x - 50, 470), (x, 560), (x + 50, 470)], (206, 196, 184))
    pen.box(x - 34, 400, x + 34, 480, (196, 148, 118))
    pen.disc(x, 300, 130, (62, 40, 32))
    pen.disc(x, 320, 108, (208, 160, 128))
    pen.shape([(x - 130, 300), (x - 110, 210), (x + 110, 210), (x + 130, 300)], (62, 40, 32))
    pen.disc(x - 40, 318, 9, (40, 30, 28))
    pen.disc(x + 40, 318, 9, (40, 30, 28))
    pen.stroke([(x - 26, 372), (x, 380), (x + 26, 372)], (150, 84, 74), 4)
    return pen.finish()


def _beach(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (128, 186, 220), (196, 220, 224))
    pen.box(0, 250, 960, 420, (58, 128, 160))
    for row in range(5):
        y = 276 + row * 30
        pen.stroke([(0, y), (240, y + 8), (480, y), (720, y + 8), (960, y)], (150, 196, 204), 3)
    pen.ridge(430, 14, 1.0, 0.4, (214, 196, 150))
    pen.stroke([(220, 560), (240, 330)], (92, 80, 70), 6)
    pen.shape([(110, 350), (240, 270), (370, 350)], (188, 70, 56))
    pen.shape([(196, 350), (240, 270), (284, 350)], (222, 210, 190))
    x = 620 + shift
    pen.person(x, 560, 150, (60, 52, 58))
    pen.disc(x + 110, 540, 22, (204, 92, 60))
    pen.shape([(700, 600), (900, 560), (930, 600)], (186, 168, 126))
    return pen.finish()


def _forest(shift: int) -> Image.Image:
    """An upright frame: taller than it is wide."""
    pen = _Pen((FRAME[1], FRAME[0]), (150, 188, 128), (58, 84, 56))
    pen.shape([(250, 0), (420, 0), (560, 960), (300, 960)], (176, 204, 140))
    for index, (left, width) in enumerate(((40, 70), (190, 44), (330, 86), (520, 60))):
        x = left + (shift if index == 2 else 0)
        pen.box(x, 0, x + width, 960, (44, 38, 34))
        pen.stroke([(x + width * 0.3, 0), (x + width * 0.3, 960)], (70, 60, 50), 4)
    pen.ridge(860, 22, 1.5, 0.3, (38, 60, 40))
    for x, y, radius in ((120, 120, 90), (470, 80, 110), (290, 200, 70), (600, 260, 80)):
        pen.disc(x, y, radius, (52, 96, 60))
    return pen.finish()


def _lake(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (176, 200, 220), (220, 226, 226))
    pen.shape([(120, 330), (400, 110), (640, 330)], (96, 112, 136))
    pen.shape([(330, 166), (400, 110), (462, 166), (420, 190), (384, 174)], (232, 234, 236))
    pen.shape([(520, 330), (760, 190), (960, 330)], (120, 134, 152))
    pen.box(0, 330, 960, 640, (92, 128, 156))
    pen.shape([(120, 330), (400, 520), (640, 330)], (80, 106, 134))
    pen.shape([(520, 330), (760, 450), (960, 330)], (104, 132, 154))
    for row in range(6):
        y = 360 + row * 44
        pen.stroke([(0, y), (960, y)], (120, 154, 178), 2)
    x = 660 + shift
    pen.shape([(x - 70, 470), (x + 70, 470), (x + 46, 500), (x - 46, 500)], (70, 44, 36))
    pen.stroke([(x, 470), (x, 350)], (60, 50, 46), 4)
    pen.shape([(x + 4, 360), (x + 4, 460), (x + 66, 460)], (228, 222, 208))
    return pen.finish()


def _city(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (28, 32, 62), (70, 60, 92))
    pen.disc(160, 120, 38, (220, 214, 190))
    blocks = ((0, 150, 330), (140, 110, 420), (260, 170, 250), (420, 120, 380), (550, 190, 300))
    for index, (left, width, top) in enumerate((*blocks, (740, 100, 440), (830, 130, 280))):
        pen.box(left, top, left + width, 640, (22, 24, 40) if index % 2 else (34, 36, 56))
        for row in range((640 - top) // 46):
            for column in range(width // 34):
                lit = (index * 7 + row * 3 + column * 5) % 4 == 0
                pen.box(
                    left + 10 + column * 34,
                    top + 16 + row * 46,
                    left + 28 + column * 34,
                    top + 42 + row * 46,
                    (224, 190, 110) if lit else (52, 56, 84),
                )
    pen.box(0, 600, 960, 640, (18, 18, 28))
    x = 480 + shift
    pen.box(x, 588, x + 90, 606, (190, 60, 50))
    pen.disc(x + 18, 608, 9, (12, 12, 16))
    pen.disc(x + 72, 608, 9, (12, 12, 16))
    return pen.finish()


def _garden(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (150, 196, 226), (184, 214, 200))
    pen.ridge(300, 18, 2.0, 0.9, (88, 140, 84))
    pen.box(0, 150, 960, 170, (150, 120, 92))
    for post in range(0, 960, 96):
        pen.box(post, 120, post + 16, 310, (168, 136, 104))
    flowers = ((130, 420, 0), (300, 520, 1), (470, 400, 2), (640, 540, 0), (800, 430, 1))
    for x, y, kind in flowers:
        x += shift
        pen.stroke([(x, y), (x - 6, 640)], (52, 104, 56), 5)
        petal = ((226, 96, 110), (236, 198, 78), (150, 116, 204))[kind]
        for step in range(6):
            angle = step * math.tau / 6
            pen.disc(x + 34 * math.cos(angle), y + 34 * math.sin(angle), 22, petal)
        pen.disc(x, y, 18, (92, 62, 40))
    return pen.finish()


def _mountain(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (54, 104, 176), (158, 196, 226))
    pen.shape([(0, 640), (0, 470), (250, 330), (470, 640)], (70, 92, 116))
    pen.shape([(170, 640), (560 + shift, 90), (960, 600), (960, 640)], (96, 108, 128))
    pen.shape(
        [
            (560 + shift, 90),
            (440 + shift, 260),
            (510 + shift, 232),
            (566 + shift, 290),
            (620 + shift, 236),
            (706 + shift, 276),
        ],
        (228, 232, 236),
    )
    pen.ridge(590, 16, 1.5, 1.9, (46, 78, 62))
    pen.disc(150, 130, 30, (226, 226, 220))
    pen.disc(190, 142, 36, (226, 226, 220))
    pen.disc(232, 134, 26, (226, 226, 220))
    return pen.finish()


def _cafe(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (220, 198, 160), (204, 176, 140))
    pen.box(0, 470, 960, 640, (150, 110, 84))
    for stripe in range(10):
        left = 130 + stripe * 70
        fill = (48, 112, 104) if stripe % 2 == 0 else (226, 218, 200)
        pen.shape([(480, 60), (left, 230), (left + 70, 230)], fill)
    pen.stroke([(480, 60), (480, 500)], (70, 60, 54), 6)
    pen.box(330, 430, 630, 448, (88, 62, 48))
    pen.stroke([(480, 448), (480, 560)], (88, 62, 48), 8)
    pen.box(400, 404, 430, 430, (232, 228, 220))
    pen.box(520, 398, 544, 430, (176, 70, 56))
    pen.person(250 + shift, 560, 210, (52, 60, 92))
    pen.person(720 - shift, 560, 200, (116, 62, 58))
    return pen.finish()


def _bridge(shift: int) -> Image.Image:
    pen = _Pen(FRAME, (198, 208, 214), (224, 218, 204))
    pen.box(0, 420, 960, 640, (84, 116, 124))
    pen.shape([(0, 250), (960, 190), (960, 232), (0, 292)], (120, 96, 84))
    for index in range(4):
        left = 60 + index * 230
        top = 290 - index * 14
        pen.shape([(left, 480), (left, top), (left + 60, top - 4), (left + 60, 480)], (104, 82, 72))
    for index in range(3):
        centre = 205 + index * 230
        pen.disc(centre, 420 - index * 6, 84, (84, 116, 124))
    for row in range(5):
        y = 470 + row * 34
        pen.stroke([(0, y), (960, y + 10)], (120, 150, 156), 2)
    x = 330 + shift
    pen.shape([(x - 60, 560), (x + 60, 560), (x + 40, 584), (x - 40, 584)], (58, 60, 70))
    pen.person(x, 562, 70, (40, 40, 48))
    return pen.finish()


#: The pen the scenes draw with, for the demo's overlay, which draws their subjects again.
Pen = _Pen

#: Every scene by name. Each returns an RGB image: landscape, except ``forest``, which is upright.
SCENES: dict[str, Callable[[int], Image.Image]] = {
    "hills": _hills,
    "lighthouse": _lighthouse,
    "street": _street,
    "portrait": _portrait,
    "beach": _beach,
    "forest": _forest,
    "lake": _lake,
    "city": _city,
    "garden": _garden,
    "mountain": _mountain,
    "cafe": _cafe,
    "bridge": _bridge,
}
