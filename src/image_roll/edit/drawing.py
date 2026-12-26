"""What the server gives a browser to draw an edit with (``docs/presets.md`` §7.6)."""

from __future__ import annotations

import struct

from image_roll.lut.cube import Lut

#: What a packed LUT starts with. Then its size, 4 bytes, and 8 zero bytes. Browsers keep the
#: bytes for good under the LUT's address (``image_roll.web.raws``), so another form needs
#: another address.
MAGIC = b"irl1"
_HEADER = struct.Struct("<4sI8x")


def packed(lut: Lut) -> bytes:
    """A LUT as a page takes it for a texture: a header of 16 bytes, then its numbers.

    Half floats, the low byte first, with red fastest, then green, then blue. Values outside 0 to
    1 stay in it: a drawing clamps once it has mixed, as :func:`~image_roll.lut.apply.apply_lut`
    does. A half float is up to 16 of 65,535 from the number of the LUT.
    """
    return _HEADER.pack(MAGIC, lut.size) + lut.table.astype("<f2").tobytes()
