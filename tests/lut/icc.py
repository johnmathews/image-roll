"""A small ICC profile of any primaries and curve, to stand in for other colour spaces."""

from __future__ import annotations

import struct


def _fixed(*values: float) -> bytes:
    return struct.pack(f">{len(values)}i", *(round(value * 65536) for value in values))


def matrix_profile(name: str, colourants: list[list[float]], curve: float | list[int]) -> bytes:
    """An ICC version 2 display profile: three colourants (XYZ, D50) and one curve for all.

    The curve is a gamma, or a table of 16-bit values."""
    white = [0.9642, 1.0, 0.8249]
    points = curve if isinstance(curve, list) else [round(curve * 256)]
    response = b"curv" + bytes(4) + struct.pack(f">I{len(points)}H", len(points), *points)
    response += bytes(-len(response) % 4)
    text = name.encode() + b"\0"
    description = b"desc" + bytes(4) + struct.pack(">I", len(text)) + text + bytes(78)
    tags = {
        b"desc": description + bytes(-len(description) % 4),
        b"wtpt": b"XYZ " + bytes(4) + _fixed(*white),
        **{
            tag: b"XYZ " + bytes(4) + _fixed(*xyz)
            for tag, xyz in zip((b"rXYZ", b"gXYZ", b"bXYZ"), colourants, strict=True)
        },
        b"rTRC": response,
        b"gTRC": response,
        b"bTRC": response,
    }
    table, body = struct.pack(">I", len(tags)), b""
    start = 128 + 4 + 12 * len(tags)
    for tag, data in tags.items():
        table += tag + struct.pack(">II", start + len(body), len(data))
        body += data
    header = struct.pack(">I4sI", start + len(body), b"none", 0x02400000) + b"mntrRGB XYZ "
    header += bytes(12) + b"acsp" + bytes(28) + _fixed(*white)
    return header.ljust(128, b"\0") + table + body


#: The published D50 colourants of three spaces an editor offers beside sRGB.
WIDE_GAMUTS = {
    "Adobe RGB (1998)": matrix_profile(
        "Adobe RGB (1998)",
        [[0.6097, 0.3111, 0.0195], [0.2053, 0.6257, 0.0609], [0.1492, 0.0632, 0.7446]],
        2.2,
    ),
    "ProPhoto RGB": matrix_profile(
        "ProPhoto RGB",
        [[0.7977, 0.2880, 0.0], [0.1352, 0.7119, 0.0], [0.0313, 0.0001, 0.8249]],
        1.8,
    ),
    "Linear sRGB": matrix_profile(
        "Linear sRGB",
        [[0.4361, 0.2225, 0.0139], [0.3851, 0.7169, 0.0971], [0.1431, 0.0606, 0.7141]],
        1.0,
    ),
}
