"""How a RAW file is developed: darktable's version, its options and its full list of steps.

``recipe.xmp`` lists every step darktable takes, and ``auto_presets_applied="1"`` keeps it
from adding its own. A step whose right values depend on the file (black level, white
balance, the sensor's pattern, the lens) has empty ``params``: darktable then works them out
from that file. So nothing here belongs to one camera.

One thing darktable works out is not wanted: it undoes the exposure compensation set on the
camera, and Lightroom does not. The other exposure settings depend on the file too, so the
step stays empty, and ``zeroed_tags`` are set to 0 on the copy darktable gets.
``docs/render.md`` §3 and ADR-0036.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from importlib import resources

#: The only version of darktable that renders. Another one gives other colours (ADR-0032).
ENGINE_VERSION = "5.8.0"


@dataclass(frozen=True, slots=True)
class Recipe:
    """Everything that decides a render's pixels, the original aside."""

    engine_version: str
    #: The steps and their settings, as the XMP file darktable reads.
    xmp: bytes
    #: ``darktable-cli``'s own options.
    options: tuple[str, ...]
    #: darktable's settings, each given with ``--conf``.
    settings: tuple[str, ...]
    #: The tags set to 0 on the copy that is rendered, by exiftool's name for each.
    zeroed_tags: tuple[str, ...]

    @property
    def identity(self) -> str:
        """The recipe's name in the cache. Any change to the recipe gives another one."""
        digest = hashlib.sha256()
        for part in (*self.options, "--conf", *self.settings, "--zero", *self.zeroed_tags):
            digest.update(part.encode() + b"\0")
        digest.update(self.xmp)
        return f"darktable-{self.engine_version}-{digest.hexdigest()[:16]}"


RECIPE = Recipe(
    engine_version=ENGINE_VERSION,
    xmp=resources.files(__package__).joinpath("recipe.xmp").read_bytes(),
    options=(
        *("--icc-type", "SRGB"),
        *("--icc-intent", "RELATIVE_COLORIMETRIC"),
        *("--apply-custom-presets", "false"),
        *("--hq", "true"),
        *("--upscale", "false"),
    ),
    settings=(
        # What a step with empty params falls back to depends on the workflow.
        "plugins/darkroom/workflow=scene-referred (sigmoid)",
        # The one level that does not follow the machine's memory. The others cut the
        # picture into other tiles on another machine, which changes a few pixels, and the
        # lens step takes 200 MB more.
        "resourcelevel=mini",
        "plugins/imageio/format/tiff/bpp=16",
        "plugins/imageio/format/tiff/pixelformat=false",
        "plugins/imageio/format/tiff/compress=2",
        "plugins/imageio/format/tiff/compresslevel=6",
        "plugins/imageio/format/tiff/shortfile=false",
    ),
    # Where darktable 5.8.0 reads the compensation from: Exif.Photo.ExposureBiasValue, else
    # Exif.Image.ExposureBiasValue (src/common/exif.cc). An upgrade has to check that again.
    zeroed_tags=("ExifIFD:ExposureCompensation", "IFD0:ExposureCompensation"),
)
