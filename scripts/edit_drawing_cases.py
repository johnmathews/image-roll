"""Write the cases that hold the browser's drawing of an edit to the server's picture.

``uv run python -m scripts.edit_drawing_cases`` writes ``tests/fixtures/edit-drawing-cases.json``
again, after a wanted change of ``image_roll.edit``. ``tests/edit/test_drawing_cases.py`` fails
while the file is not what this makes, and the front end reads it too (``docs/presets.md`` §7.6).

Everything in it is made up from formulas. No photo and no real preset is involved.
"""

from __future__ import annotations

import base64
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.catalogue.edit import NO_EDIT, Crop, Edit, as_json
from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.catalogue.look import as_json as look_json
from image_roll.edit.drawing import packed
from image_roll.edit.finish import contrast_factor, edited, finished
from image_roll.edit.tones import ends_of
from image_roll.lut.cube import Lut
from image_roll.lut.own_change import Part, Rule, Tones

type Pixels = NDArray[np.uint16]
type Json = dict[str, Any]

FILE = Path(__file__).parents[1] / "tests" / "fixtures" / "edit-drawing-cases.json"
_WIDTH, _HEIGHT = 12, 6


# --- pictures -----------------------------------------------------------------------------------


def _scattered(count: int, step: int) -> NDArray[np.int64]:
    """Numbers from 0 to 65,535 that lie about anyhow, the same on every machine."""
    return (np.arange(1, count + 1) * step) % 65536


def _picture(pixels: NDArray[np.int64]) -> Pixels:
    return pixels.reshape(_HEIGHT, _WIDTH, 3).astype(np.uint16)


def _colours() -> Pixels:
    """Greys to both ends, the corners of the cube, colours with two channels alike, the nodes of
    a table of 3 and of 5 and the values beside them, and others."""
    greys = [0, 1, 200, 2570, 9000, 20000, 32767, 32768, 45000, 60000, 65534, 65535]
    corners = [[r, g, b] for r in (0, 65535) for g in (0, 65535) for b in (0, 65535)][1:-1]
    alike = [
        [a if place == odd else b for place in range(3)]
        for a, b in ((12000, 40000), (50000, 21000))
        for odd in range(3)
    ]
    nodes = [[16383, 16384, 49151], [49152, 32767, 16384], [32768, 49151, 32767]]
    known = np.array([[grey] * 3 for grey in greys] + corners + alike + nodes)
    rest = _scattered((_WIDTH * _HEIGHT - len(known)) * 3, 40503).reshape(-1, 3)
    return _picture(np.concatenate([known, rest]))


def _fog() -> Pixels:
    """Nothing near black or white, so that the black and white points have much to do."""
    return _picture(21000 + _scattered(_WIDTH * _HEIGHT * 3, 25173) * 27000 // 65536)


def _jpg() -> Pixels:
    """As a JPG has them: 256 values a channel, each 257 times as large in 16 bits."""
    return _picture(_scattered(_WIDTH * _HEIGHT * 3, 31337) // 256 * 257)


PICTURES: dict[str, Pixels] = {
    "colours": _colours(),
    "fog": _fog(),
    "jpg": _jpg(),
    "grey card": np.full((1, 4, 3), 118 * 257, dtype=np.uint16),
}


# --- LUTs ---------------------------------------------------------------------------------------


def _lut(table: NDArray[np.floating]) -> Lut:
    """Of numbers that a half float holds, so that the packed bytes are the LUT itself."""
    return Lut(table.astype(np.float16).astype(np.float32))


def _film(size: int) -> Lut:
    """Smooth, and no two channels alike."""
    at = Lut.identity(size).table.astype(np.float64)
    bent = at + 0.35 * at * (1 - at) * (2 * at - 1)
    mixed = bent @ np.array([[0.86, 0.05, 0.02], [0.1, 0.9, 0.12], [0.04, 0.05, 0.86]])
    return _lut(0.03 + 0.94 * mixed)


LUTS: dict[str, Lut] = {
    "film": _film(5),
    # Every node on its own, so that a wrong corner or a wrong order of the axes shows.
    "rough": _lut(_scattered(81, 40503).reshape(3, 3, 3, 3) / 65535),
    # From -0.25 to 1.25: clamped before the mixing it gives other colours than after it.
    "past both ends": _lut(Lut.identity(4).table[..., [1, 2, 0]] * 1.5 - 0.25),
    "of two nodes": _lut(1 - Lut.identity(2).table[..., [2, 0, 1]]),
}


# --- looks and edits ----------------------------------------------------------------------------

SLID = Look(shadows=20, midtone_contrast=35, highlights=-25)
FULL_LOOK = Look(20, 35, -25, 10, 240, ((72, 74), (180, 190)), 40, 15)
CURVE = Edit(darkest=12, lightest=236, points=((60, 48), (128, 140), (200, 214)))
EVERYTHING = Edit(
    preset="Warm evening",
    exposure=-4,
    contrast=18,
    shadows=30,
    highlights=-40,
    darkest=6,
    lightest=250,
    points=((64, 58), (190, 200)),
    black_point=70,
    white_point=55,
)

#: The LUT, what the photo's own tones ask for in stops and contrast, and the preset's look.
type Entry = tuple[str | None, float, float, Look]

NOTHING: Entry = (None, 0.0, 1.0, NO_LOOK)
FILM: Entry = ("film", 0.12, 1.05, NO_LOOK)
WARM: Entry = ("film", -0.2, 0.97, FULL_LOOK)

CASES: list[tuple[str, str, Entry | None, Edit]] = [
    # A RAW with no LUT that fits.
    ("nothing at all", "colours", NOTHING, NO_EDIT),
    ("exposure up", "colours", NOTHING, Edit(exposure=7)),
    ("exposure down", "colours", NOTHING, Edit(exposure=-13)),
    ("exposure as far as it goes", "colours", NOTHING, Edit(exposure=50)),
    ("contrast up", "colours", NOTHING, Edit(contrast=100)),
    ("contrast down", "colours", NOTHING, Edit(contrast=-100)),
    # What the exposure puts over white comes back under it: nothing is clamped between the two.
    ("exposure up and contrast down", "colours", NOTHING, Edit(exposure=10, contrast=-60)),
    # The LUT.
    ("a LUT", "colours", ("film", 0.0, 1.0, NO_LOOK), NO_EDIT),
    ("a LUT with every node on its own", "colours", ("rough", 0.0, 1.0, NO_LOOK), NO_EDIT),
    ("a LUT past both ends", "colours", ("past both ends", 0.0, 1.0, NO_LOOK), NO_EDIT),
    ("a LUT of two nodes", "colours", ("of two nodes", 0.0, 1.0, NO_LOOK), NO_EDIT),
    ("the photo's own change", "colours", FILM, NO_EDIT),
    ("a person's on the photo's own", "colours", FILM, Edit(exposure=-9, contrast=35)),
    # The look.
    ("a preset", "colours", WARM, Edit(preset="Warm evening")),
    (
        "sliders that add up past the end",
        "colours",
        ("film", 0.1, 1.0, Look(shadows=70, midtone_contrast=35, highlights=-80)),
        Edit(preset="Warm evening", shadows=60, highlights=-50),
    ),
    (
        "sliders that take back the preset's",
        "colours",
        ("film", 0.1, 1.0, SLID),
        Edit(preset="Warm evening", shadows=-20, highlights=25),
    ),
    ("the preset's points", "fog", WARM, Edit(preset="Warm evening")),
    ("the photo's points", "fog", FILM, Edit(black_point=100, white_point=80)),
    (
        "points in place of the preset's",
        "fog",
        WARM,
        Edit(preset="Warm evening", black_point=90, white_point=60),
    ),
    (
        "points that switch off the preset's",
        "fog",
        WARM,
        Edit(preset="Warm evening", black_point=0, white_point=0),
    ),
    ("a grey card with both points", "grey card", FILM, Edit(black_point=100, white_point=100)),
    # The photo's curve.
    ("a curve", "colours", NOTHING, CURVE),
    ("a curve on the preset's", "colours", WARM, Edit(preset="Warm evening", points=((96, 140),))),
    # The photo's curve has no level, so its ends are the preset's faded black and white, as they
    # come. With the curve run on its own after the look, the black would move.
    (
        "a point and no level on a faded black",
        "colours",
        ("film", 0.0, 1.0, Look(shadows=30, darkest=60, lightest=225)),
        Edit(preset="Warm evening", points=((110, 150),)),
    ),
    (
        "a curve on a preset of one tone",
        "colours",
        ("film", 0.0, 1.0, Look(darkest=90, lightest=90)),
        Edit(preset="Warm evening", points=((96, 140),)),
    ),
    ("everything", "colours", WARM, EVERYTHING),
    ("everything, fog", "fog", WARM, EVERYTHING),
    (
        "everything, with a shape that comes after",
        "fog",
        FILM,
        Edit(
            exposure=5,
            contrast=-12,
            shadows=-35,
            highlights=20,
            points=((100, 120),),
            black_point=30,
            straighten=-23,
            vertical=10,
            horizontal=-5,
            crop=Crop(0.1, 0.05, 0.6, 0.6),
            ratio="3:2",
        ),
    ),
    (
        "tones, on a photo that is turned and cropped",
        "colours",
        FILM,
        Edit(exposure=3, turn=3, crop=Crop(0.1, 0.25, 0.8, 0.5), ratio="free"),
    ),
    # A JPG or a HEIC has no LUT, no change of its own and no preset.
    ("a JPG", "jpg", None, NO_EDIT),
    (
        "a JPG with all tones",
        "jpg",
        None,
        Edit(
            exposure=6,
            contrast=22,
            shadows=-30,
            highlights=45,
            darkest=0,
            lightest=248,
            points=((70, 60), (170, 188)),
            black_point=60,
            white_point=100,
        ),
    ),
]


def _always(stops: float, contrast: float) -> tuple[Rule, Tones]:
    """A rule that asks for this change, and the tones of a photo for which it does."""
    return Rule(Part(0, 1, stops, contrast - 1), Part(0, 1, 0, 0)), Tones(1, 0)


def _case(name: str, picture: str, entry: Entry | None, edit: Edit) -> Json:
    render = PICTURES[picture]
    lut_name, stops, contrast, look = entry or NOTHING
    rule, tones = _always(stops, contrast)
    own = rule.change_for(tones)
    lut = None if lut_name is None else LUTS[lut_name]
    before_look = finished(
        render,
        rule=rule,
        tones=tones,
        stops=edit.exposure / 10,
        contrast=contrast_factor(edit.contrast),
        lut=lut,
    )
    drawn_with = {
        "preset": edit.preset,
        "lut": lut_name,
        "stops": own.stops,
        "contrast": own.contrast,
        "look": look_json(look),
    }
    return {
        "name": name,
        "picture": picture,
        "drawn_with": None if entry is None else drawn_with,
        "document": as_json(edit),
        "ends": asdict(ends_of(before_look)),
        "out": edited(render, edit, look=look, rule=rule, lut=lut, tones=tones).ravel().tolist(),
    }


def cases() -> Json:
    """Everything in the file."""
    return {
        "made_by": "python -m scripts.edit_drawing_cases (docs/presets.md, section 7.6)",
        "pictures": {
            name: {
                "width": pixels.shape[1],
                "height": pixels.shape[0],
                "values": pixels.ravel().tolist(),
            }
            for name, pixels in PICTURES.items()
        },
        "luts": {
            name: {
                "size": lut.size,
                "values": lut.table.ravel().tolist(),
                "packed": base64.b64encode(packed(lut)).decode(),
            }
            for name, lut in LUTS.items()
        },
        "cases": [_case(*each) for each in CASES],
    }


def as_text(everything: Json) -> str:
    """One line for each picture, LUT and case, so that a change can be read."""

    def line(value: object) -> str:
        return json.dumps(value, separators=(",", ":"))

    def named(part: Json) -> str:
        return ",\n".join(f"    {line(name)}: {line(each)}" for name, each in part.items())

    listed = ",\n".join(f"    {line(case)}" for case in everything["cases"])
    return (
        f'{{\n  "made_by": {line(everything["made_by"])},\n'
        f'  "pictures": {{\n{named(everything["pictures"])}\n  }},\n'
        f'  "luts": {{\n{named(everything["luts"])}\n  }},\n'
        f'  "cases": [\n{listed}\n  ]\n}}\n'
    )


if __name__ == "__main__":
    FILE.write_text(as_text(cases()), encoding="utf-8")
