"""What kind of file this is, from its extension.

The registry maps a file extension to a :class:`FileKind` and a canonical
lower-case format name. It is keyed by format and knows nothing about which
device wrote a file (README rule 3). An extension it does not know is
``FileKind.OTHER``: the file is still catalogued and passed through, never
dropped and never an error. ``docs/shots.md`` §2 lists the table.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import PurePath
from types import MappingProxyType

from image_roll.catalogue.models import FileKind

#: The format name of a file with no extension.
UNKNOWN_FORMAT = "unknown"

# Viewable images. An extension maps to itself unless a canonical name is given.
_RENDERED: dict[str, str] = {
    "jpg": "jpeg",
    "jpeg": "jpeg",
    "jpe": "jpeg",
    "heic": "heic",
    "heif": "heic",
    "hif": "heic",
    "tif": "tiff",
    "tiff": "tiff",
    "png": "png",
    "webp": "webp",
    "avif": "avif",
    "jxl": "jxl",
    "gif": "gif",
    "bmp": "bmp",
}

# The RAW extensions LibRaw reads. Each is its own format name.
_RAW: tuple[str, ...] = (
    "3fr",
    "ari",
    "arw",
    "bay",
    "cap",
    "cr2",
    "cr3",
    "crw",
    "dcr",
    "dcs",
    "dng",
    "drf",
    "eip",
    "erf",
    "fff",
    "gpr",
    "iiq",
    "k25",
    "kdc",
    "mdc",
    "mef",
    "mos",
    "mrw",
    "nef",
    "nrw",
    "orf",
    "ori",
    "pef",
    "ptx",
    "pxn",
    "raf",
    "raw",
    "rw2",
    "rwl",
    "rwz",
    "sr2",
    "srf",
    "srw",
    "x3f",
)

# Common video containers.
_VIDEO: dict[str, str] = {
    "mov": "mov",
    "mp4": "mp4",
    "m4v": "m4v",
    "avi": "avi",
    "mkv": "mkv",
    "webm": "webm",
    "wmv": "wmv",
    "mxf": "mxf",
    "3gp": "3gp",
    "3g2": "3g2",
    "mts": "mts",
    "m2ts": "mts",
    "m2t": "mts",
    "mpg": "mpeg",
    "mpeg": "mpeg",
}

# Files that describe another file and travel with it.
_SIDECAR: tuple[str, ...] = ("xmp", "aae")

#: Lower-case extension (no dot) → kind and canonical format name.
FORMATS: Mapping[str, tuple[FileKind, str]] = MappingProxyType(
    {
        **{extension: (FileKind.RENDERED, name) for extension, name in _RENDERED.items()},
        **{extension: (FileKind.RAW, extension) for extension in _RAW},
        **{extension: (FileKind.VIDEO, name) for extension, name in _VIDEO.items()},
        **{extension: (FileKind.SIDECAR, extension) for extension in _SIDECAR},
    }
)


def classify(path: PurePath | str) -> tuple[FileKind, str]:
    """The kind and canonical format name of a file, from its last extension.

    The extension's case is ignored, and only the last one counts, so
    ``IMG.RAF.xmp`` is a sidecar. An unknown extension gives ``FileKind.OTHER``
    with the lower-cased extension as the name. A name with no extension, which
    includes a dot-file such as ``.DS_Store``, gives ``("other", "unknown")``.
    """
    name = PurePath(path).name
    head, dot, extension = name.rpartition(".")
    if not dot or not head or not extension:
        return (FileKind.OTHER, UNKNOWN_FORMAT)
    extension = extension.lower()
    return FORMATS.get(extension, (FileKind.OTHER, extension))
