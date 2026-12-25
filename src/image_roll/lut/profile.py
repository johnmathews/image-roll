"""Read the colour table that a creative profile (``.xmp``) carries.

An ordinary preset holds slider values and needs the chart. A creative profile holds a table
of up to 32 steps a side, compressed and written as text, under a name that is the MD5 of its
content. So a table that decodes to its own name was decoded exactly.

The form is read from Adobe's DNG SDK (``dng_big_table.cpp`` and ``.h``: ``ASCIItoBinary``,
``DecodeFromBinary``, ``dng_rgb_table::GetStream``). This is an independent reading of the
format, not a copy of that code.

The file comes from outside, so its size is limited, a document type (and so every entity) is
refused, and the table is unpacked into no more than the largest table takes.
"""

from __future__ import annotations

import hashlib
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from xml.parsers import expat

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.apply import sample
from image_roll.lut.chart import CHART_NODES
from image_roll.lut.colour import srgb_decode, srgb_encode
from image_roll.lut.cube import Lut
from image_roll.lut.errors import ProfileError

_SETTINGS = "http://ns.adobe.com/camera-raw-settings/1.0/"

_LARGEST_FILE = 16 * 2**20
_LARGEST_SIDE = 32
_HEAD = struct.Struct("<4I")  # kind, version, dimensions, steps a side
_TAIL = struct.Struct("<3I2d")  # primaries, curve, gamut handling, least and most strength
_FLAGS = struct.Struct("<I")
_LARGEST_TABLE = _HEAD.size + _LARGEST_SIDE**3 * 6 + _TAIL.size + _FLAGS.size

_DIGITS = b"0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-:+=^!/*?`'|()[]{}@%$#"

#: Linear light in each space to XYZ against D50, by the number the file gives the space.
#: Only the spaces found in real profiles are here. The others are refused, not guessed.
_PRIMARIES: dict[int, tuple[str, NDArray[np.float64]]] = {
    0: (
        "sRGB",
        np.array([[0.4361, 0.3851, 0.1431], [0.2225, 0.7169, 0.0606], [0.0139, 0.0971, 0.7141]]),
    ),
    1: (
        "Adobe RGB",
        np.array([[0.6097, 0.2053, 0.1492], [0.3111, 0.6257, 0.0632], [0.0195, 0.0609, 0.7446]]),
    ),
    2: (
        "ProPhoto RGB",
        np.array([[0.7977, 0.1352, 0.0313], [0.2880, 0.7119, 0.0001], [0.0, 0.0, 0.8249]]),
    ),
}
_CURVES = {1: "sRGB", 2: "gamma 1.8", 3: "gamma 2.2"}
_GAMMAS = {"gamma 1.8": 1.8, "gamma 2.2": 2.2}

#: Settings that describe a profile, or that do nothing by themselves.
_NO_COLOUR = frozenset(
    [
        "PresetType",
        "Cluster",
        "UUID",
        "CameraModelRestriction",
        "Copyright",
        "ContactInfo",
        "Version",
        "ProcessVersion",
        "HasSettings",
        "Name",
        "ShortName",
        "SortName",
        "Group",
        "Description",
        "ShowInPresets",
        "ShowInQuickActions",
        "CameraProfile",
        "CameraProfileDigest",
        "RGBTable",
        "RGBTableAmount",
        "Amount",
        "Look",
        "Parameters",
        "RequiresRGBTables",
        "ToneCurveName",
        "ToneCurveName2012",
        "ParametricShadowSplit",
        "ParametricMidtoneSplit",
        "ParametricHighlightSplit",
        "SplitToningBalance",
        "ColorGradeBlending",
        "CurveRefineSaturation",
    ]
)
_STRAIGHT_CURVE = "0, 0 255, 255"

_USE_THE_CHART = "Export the chart with this preset or profile, and convert that."


@dataclass(frozen=True, slots=True)
class ProfileTable:
    """A profile's table in the colour space it was made in."""

    table: Lut
    primaries: str
    curve: str
    #: Settings of the profile that change colour and are not in the table.
    left_out: tuple[str, ...]

    def to_lut(self) -> Lut:
        """The table as a LUT from sRGB to sRGB. A result sRGB cannot hold is clipped."""
        if (self.primaries, self.curve) == ("sRGB", "sRGB"):
            return self.table
        matrices = dict(_PRIMARIES.values())
        to_table = _between(matrices["sRGB"], matrices[self.primaries])
        to_srgb = _between(matrices[self.primaries], matrices["sRGB"])
        light = srgb_decode(Lut.identity(CHART_NODES).table) @ to_table.T
        result = _decode(sample(self.table, _encode(light, self.curve)), self.curve)
        encoded = srgb_encode(np.clip(result @ to_srgb.T, 0.0, 1.0))
        return Lut(encoded.astype(np.float32), self.table.title)


def read_profile(path: Path) -> ProfileTable:
    """Read a profile's table. A file without one these tools can use raises ``ProfileError``."""
    settings = _read_settings(path)
    name = settings.get("RGBTable", "")
    if not name:
        raise ProfileError(
            f"{path} holds no colour table: it is a preset of slider settings.",
            hint=_USE_THE_CHART,
        )
    text = settings.get(f"Table_{name}")
    if text is None:
        raise ProfileError(
            f"{path} names a colour table and does not hold it: the table is in another file.",
            hint=f"Convert the profile this one builds on. Or: {_USE_THE_CHART}",
        )
    # The profile's own strength for its table, and the one a preset uses the profile at.
    for strength in (settings.get("RGBTableAmount", "1"), settings.get("Amount", "1")):
        if not _is_one(strength):
            raise ProfileError(
                f"{path} uses its colour table at a strength other than 1 ({strength[:20]}), "
                "and how the editor mixes it is not known.",
                hint=_USE_THE_CHART,
            )
    try:
        data = _unpack(text)
    except (ValueError, zlib.error) as error:
        raise _unknown_form(path) from error
    if hashlib.md5(data, usedforsecurity=False).hexdigest().upper() != name.upper():
        raise ProfileError(
            f"{path} is damaged: its colour table does not match the table's own checksum.",
            hint="Get the file again from where it came from.",
        )
    table, primaries, curve = _parse(path, data)
    left_out = sorted(key for key, value in settings.items() if _changes_colour(key, value))
    return ProfileTable(
        Lut(table, settings.get("Name", "") or path.stem), primaries, curve, tuple(left_out)
    )


# --- the XML -------------------------------------------------------------------------------


def _read_settings(path: Path) -> dict[str, str]:
    """Every camera-raw setting of the file, held as an attribute or as an element."""
    try:
        with path.open("rb") as file:
            content = file.read(_LARGEST_FILE + 1)
    except OSError as error:
        raise ProfileError(
            f"{path} cannot be read: {error.strerror}.", hint="Check the path and try again."
        ) from error
    if len(content) > _LARGEST_FILE:
        raise ProfileError(
            f"{path} is too large to be a preset or profile.", hint="Check that it is the file."
        )

    settings: dict[str, str] = {}
    texts: list[tuple[str, list[str]]] = []

    def refuse_document_type(*_: object) -> None:
        raise ValueError("it declares a document type")

    def start(element: str, attributes: dict[str, str]) -> None:
        for key, value in attributes.items():
            namespace, _, setting = key.rpartition(" ")
            if namespace == _SETTINGS:
                settings.setdefault(setting, value)
        namespace, _, setting = element.rpartition(" ")
        if namespace == _SETTINGS:
            texts.append((setting, []))

    def text(data: str) -> None:
        if texts:
            texts[-1][1].append(data)

    def end(element: str) -> None:
        if element.startswith(_SETTINGS + " "):
            setting, parts = texts.pop()
            settings.setdefault(setting, " ".join("".join(parts).split()))
        elif texts:
            texts[-1][1].append(" ")  # keeps two items of a list apart

    parser = expat.ParserCreate(namespace_separator=" ")
    parser.StartDoctypeDeclHandler = refuse_document_type
    parser.StartElementHandler = start
    parser.CharacterDataHandler = text
    parser.EndElementHandler = end
    try:
        parser.Parse(content, True)
    except (expat.ExpatError, ValueError, LookupError) as error:
        # LookupError and ValueError are for an encoding Python does not know or expat cannot use.
        raise ProfileError(
            f"{path} is not an .xmp file that can be read: {error}.",
            hint="Export the preset or profile from the editor again.",
        ) from error
    return settings


def _is_one(value: str) -> bool:
    try:
        return float(value) == 1
    except ValueError:
        return False


def _changes_colour(setting: str, value: str) -> bool:
    if setting in _NO_COLOUR or setting.startswith(("Table_", "Supports")):
        return False
    if value in ("", "False", _STRAIGHT_CURVE):
        return False
    try:
        return float(value) != 0
    except ValueError:
        return True


# --- the table -----------------------------------------------------------------------------


def _unpack(text: str) -> bytes:
    """Undo the text form (base 85, least digit first) and the compression."""
    values = np.full(256, 255, dtype=np.uint8)
    values[np.frombuffer(_DIGITS, dtype=np.uint8)] = np.arange(85)
    digits = values[np.frombuffer(text.encode("ascii", "replace"), dtype=np.uint8)]
    digits = digits[digits != 255]  # line breaks and the like, which the SDK skips too
    groups = np.zeros((-(-len(digits) // 5), 5), dtype=np.uint64)
    groups.reshape(-1)[: len(digits)] = digits
    numbers = groups @ (85 ** np.arange(5, dtype=np.uint64))
    spare = (5 - len(digits) % 5) % 5
    packed = (numbers & 0xFFFFFFFF).astype("<u4").tobytes()
    packed = packed[: len(packed) - spare]
    if len(packed) < 5:
        raise ValueError("there is no table")
    size = int.from_bytes(packed[:4], "little")
    data = zlib.decompressobj().decompress(packed[4:], _LARGEST_TABLE + 1)
    if len(data) != size:
        raise ValueError("the table is not the size it says")
    return data


def _parse(path: Path, data: bytes) -> tuple[NDArray[np.float32], str, str]:
    if len(data) < _HEAD.size:
        raise _unknown_form(path)
    kind, version, dimensions, side = _HEAD.unpack_from(data)
    body = side**3 * 6
    rest = len(data) - _HEAD.size - body - _TAIL.size
    known = (kind, version, dimensions) == (1, 1, 3) and 2 <= side <= _LARGEST_SIDE
    if not known or rest not in (0, _FLAGS.size):
        raise _unknown_form(path)
    primaries, curve, _, _, _ = _TAIL.unpack_from(data, _HEAD.size + body)
    if rest and _FLAGS.unpack_from(data, len(data) - _FLAGS.size)[0]:
        raise ProfileError(
            f"{path} marks its colour table as one that must not be copied into other files.",
            hint=_USE_THE_CHART,
        )
    if primaries not in _PRIMARIES or curve not in _CURVES:
        raise ProfileError(
            f"{path} has its colour table in a colour space these tools do not convert.",
            hint=_USE_THE_CHART,
        )
    # Each value is stored as its distance from the identity, wrapped to 16 bits.
    steps = ((np.arange(side) * 65535 + side // 2) // (side - 1)).astype(np.uint16)
    identity = np.stack(np.meshgrid(steps, steps, steps, indexing="ij"), axis=-1)
    stored = np.frombuffer(data, dtype="<u2", count=side**3 * 3, offset=_HEAD.size)
    values = stored.reshape(identity.shape) + identity
    # In the file red moves slowest. In a Lut it moves fastest.
    table = (np.transpose(values, (2, 1, 0, 3)) / 65535).astype(np.float32)
    return table, _PRIMARIES[primaries][0], _CURVES[curve]


def _unknown_form(path: Path) -> ProfileError:
    return ProfileError(
        f"{path} holds its colour table in a form these tools do not know.", hint=_USE_THE_CHART
    )


# --- colour spaces -------------------------------------------------------------------------


def _between(source: NDArray[np.float64], target: NDArray[np.float64]) -> NDArray[np.float64]:
    """The matrix from one space's linear light to another's, with white kept white."""
    matrix: NDArray[np.float64] = np.linalg.inv(target) @ source
    return matrix / matrix.sum(axis=1, keepdims=True)


def _encode(light: NDArray[np.float64], curve: str) -> NDArray[np.float64]:
    if curve == "sRGB":
        return srgb_encode(light)
    encoded: NDArray[np.float64] = np.maximum(light, 0.0) ** (1 / _GAMMAS[curve])
    return encoded


def _decode(encoded: NDArray[np.floating], curve: str) -> NDArray[np.float64]:
    if curve == "sRGB":
        return srgb_decode(encoded)
    light: NDArray[np.float64] = np.maximum(encoded, 0.0).astype(np.float64) ** _GAMMAS[curve]
    return light
