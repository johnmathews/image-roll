"""Creative profiles made for the tests.

The writer follows ``dng_rgb_table::PutStream`` and ``dng_big_table::EncodeAsString`` of
Adobe's DNG SDK, the way out that the reader under test has to undo. No Adobe file is here.
"""

from __future__ import annotations

import hashlib
import struct
import zlib
from pathlib import Path
from xml.sax.saxutils import quoteattr

import numpy as np

from image_roll.lut.cube import Lut

ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ.-:+=^!/*?`'|()[]{}@%$#"
SRGB, ADOBE_RGB, PROPHOTO, P3 = 0, 1, 2, 3
CURVE_SRGB, CURVE_1_8, CURVE_2_2 = 1, 2, 3


def binary(
    lut: Lut, *, primaries: int = SRGB, curve: int = CURVE_SRGB, dimensions: int = 3, flags: int = 0
) -> bytes:
    """The table as the SDK streams it: differences from the identity, red slowest."""
    size = lut.size
    steps = (np.arange(size) * 65535 + size // 2) // (size - 1)
    identity = np.stack(np.meshgrid(steps, steps, steps, indexing="ij"), axis=-1)
    values = np.rint(np.clip(np.transpose(lut.table, (2, 1, 0, 3)), 0, 1) * 65535).astype(np.int64)
    body = ((values - identity) % 65536).astype("<u2").tobytes()
    head = struct.pack("<4I", 1, 1, dimensions, size)
    tail = struct.pack("<3I2d", primaries, curve, 0, 0.0, 2.0)
    return head + body + tail + (struct.pack("<I", flags) if flags else b"")


def as_text(data: bytes, *, claimed_size: int | None = None) -> str:
    packed = struct.pack("<I", claimed_size or len(data)) + zlib.compress(data)
    text = ""
    for at in range(0, len(packed), 4):
        group = packed[at : at + 4]
        value = int.from_bytes(group, "little")
        for _ in range(len(group) + 1):
            value, digit = divmod(value, 85)
            text += ALPHABET[digit]
    return text


def xmp(settings: dict[str, str], *, name: str = "Quiet film", inside: str = "") -> str:
    attributes = "\n   ".join(f"crs:{key}={quoteattr(value)}" for key, value in settings.items())
    return f"""<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about="" xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/"
   {attributes}>
   <crs:Name><rdf:Alt><rdf:li xml:lang="x-default">{name}</rdf:li></rdf:Alt></crs:Name>
   {inside}
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
"""


def settings_for(data: bytes, **more: str) -> dict[str, str]:
    fingerprint = hashlib.md5(data).hexdigest().upper()
    return {
        "PresetType": "Look",
        "Version": "14.0",
        "ConvertToGrayscale": "False",
        "RGBTable": fingerprint,
        f"Table_{fingerprint}": as_text(data),
        **more,
    }


def write_profile(path: Path, data: bytes, **more: str) -> Path:
    path.write_text(xmp(settings_for(data, **more)), encoding="utf-8")
    return path
