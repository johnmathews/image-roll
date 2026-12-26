"""The cases that the browser's drawing of an edit is held to, and the server with them."""

from __future__ import annotations

import base64
import json
import struct
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.catalogue.edit import NO_EDIT, Edit, as_json, checked
from image_roll.catalogue.look import NO_LOOK, Look
from image_roll.edit.drawing import packed
from image_roll.edit.tones import Ends, changes, looked
from image_roll.lut.cube import Lut
from scripts import edit_drawing_cases as script
from tests.lut.colours import lut_of, reference

FILE: dict[str, Any] = json.loads(script.FILE.read_text(encoding="utf-8"))
CASES: list[dict[str, Any]] = FILE["cases"]

type Values = NDArray[np.float64]


def unpacked(data: bytes) -> Lut:
    """A LUT from its bytes, read by what the contract says and by nothing of the server's."""
    magic, size, zero = struct.unpack("<4sIQ", data[:16])
    assert (magic, zero) == (b"irl1", 0)
    table = np.frombuffer(data[16:], dtype="<f2").astype(np.float32)
    return Lut(table.reshape(size, size, size, 3))


def drawn(case: dict[str, Any]) -> Values:
    """The picture of a case as a page can make it: from the file alone, in one go, with no
    rounding to 16 bits on the way. Values from 0 to 1."""
    edit = checked(case["document"])
    given = case["drawn_with"] or {"lut": None, "stops": 0, "contrast": 1, "look": None}
    at = np.array(FILE["pictures"][case["picture"]]["values"]) / 65535

    linear = np.where(at <= 0.04045, at / 12.92, ((at + 0.055) / 1.055) ** 2.4)
    linear = linear * 2 ** (given["stops"] + edit.exposure / 10)
    encoded = np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
    factor = given["contrast"] * 2 ** (edit.contrast / 100)
    values = np.clip(0.45 + (encoded - 0.45) * factor, 0, 1).reshape(-1, 3)

    if given["lut"] is not None:
        table = unpacked(base64.b64decode(FILE["luts"][given["lut"]]["packed"])).table
        values = reference.LUT3D(np.transpose(table, (2, 1, 0, 3)).astype(np.float64)).apply(
            values, interpolator=reference.algebra.table_interpolation_tetrahedral
        )
        values = np.clip(values, 0, 1)

    look, ends = look_on(given["look"], edit), Ends(**case["ends"])
    curve = (edit.darkest, edit.lightest, edit.points)
    if changes(look, ends) or curve != NO_LOOK.curve:
        values = looked(look, ends, values, curve)
    return np.asarray(values, dtype=np.float64).ravel()


def look_on(said: dict[str, Any] | None, edit: Edit) -> Look:
    parts = said or {name: getattr(NO_LOOK, name) for name in NO_LOOK.__slots__}

    def slider(name: str) -> int:
        return int(np.clip(parts[name] + getattr(edit, name), -100, 100))

    def point(name: str) -> int:
        own = getattr(edit, name)
        return int(parts[name] if own is None else own)

    return Look(
        shadows=slider("shadows"),
        midtone_contrast=parts["midtone_contrast"],
        highlights=slider("highlights"),
        darkest=parts["darkest"],
        lightest=parts["lightest"],
        points=tuple((x, y) for x, y in parts["points"]),
        black_point=point("black_point"),
        white_point=point("white_point"),
    )


def test_the_file_is_what_the_script_makes() -> None:
    now = script.cases()
    # The last bit of a power can differ between two machines. Everything else is exact.
    for case, ours in zip(CASES, now["cases"], strict=True):
        assert np.abs(np.subtract(ours["out"], case["out"])).max() <= 1, case["name"]
        ours["out"] = case["out"]
    assert script.as_text(now) == script.FILE.read_text(encoding="utf-8")


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_a_page_can_draw_the_picture_from_the_file_alone(case: dict[str, Any]) -> None:
    off = np.abs(drawn(case) * 65535 - case["out"]).max()
    # What the server's rounding to 16 bits after the exposure and after the LUT comes to, once
    # the points have spread it: 2.9 at most.
    assert off <= 3


def test_every_field_of_the_tones_is_in_a_case() -> None:
    nothing: dict[str, Any] = as_json(NO_EDIT)
    changed = {
        name for case in CASES for name, value in case["document"].items() if value != nothing[name]
    }
    # What makes an edit read the RAW is a preset or a tone (ADR-0043).
    other: Any = "another value"
    tones = {name for name in nothing if replace(NO_EDIT, **{name: other}).needs_raw}
    assert len(tones) == 10
    assert tones <= changed


def test_a_packed_lut_keeps_values_outside_0_to_1_and_the_order_of_its_axes() -> None:
    for name, said in FILE["luts"].items():
        lut = unpacked(base64.b64decode(said["packed"]))
        assert lut.size == said["size"]
        assert np.array_equal(lut.table.ravel(), said["values"]), name
        assert np.array_equal(lut.table, script.LUTS[name].table)
    past = FILE["luts"]["past both ends"]["values"]
    assert (min(past), max(past)) == (-0.25, 1.25)


def test_a_half_float_is_at_most_16_of_65535_from_the_lut() -> None:
    lut = lut_of(33)
    off = np.abs(unpacked(packed(lut)).table.astype(np.float64) - lut.table).max() * 65535
    assert 8 < off <= 16
