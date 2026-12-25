"""The recipe: every step on the list, nothing about one camera, and a name that follows it."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from dataclasses import replace
from pathlib import Path

import image_roll.render
from image_roll.render.recipe import ENGINE_VERSION, RECIPE
from tests.analysis.test_run import CAMERA_NAMES, EXTENSION_LITERALS

_DARKTABLE = "{http://darktable.sf.net/}"
_RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"

#: Every step, in darktable's order, and whether the recipe gives its settings itself.
STEPS = {
    "rawprepare": False,
    "temperature": False,
    "highlights": False,
    "demosaic": False,
    "flip": True,
    "lens": False,
    "exposure": False,
    "colorin": False,
    "channelmixerrgb": False,
    "sigmoid": True,
    "colorout": True,
    "gamma": True,
}


def test_the_recipe_lists_every_step_and_stops_darktable_from_adding_its_own() -> None:
    root = ElementTree.fromstring(RECIPE.xmp)
    [description] = root.iter(f"{_RDF}Description")
    steps = list(root.iter(f"{_RDF}li"))

    assert description.get(f"{_DARKTABLE}auto_presets_applied") == "1"
    assert description.get(f"{_DARKTABLE}history_end") == str(len(STEPS))
    assert {
        step.get(f"{_DARKTABLE}operation"): bool(step.get(f"{_DARKTABLE}params")) for step in steps
    } == STEPS
    assert [step.get(f"{_DARKTABLE}num") for step in steps] == [str(n) for n in range(len(STEPS))]
    assert {step.get(f"{_DARKTABLE}enabled") for step in steps} == {"1"}


def test_the_output_is_pinned() -> None:
    assert RECIPE.engine_version == ENGINE_VERSION == "5.8.0"
    assert RECIPE.options[:2] == ("--icc-type", "SRGB")
    assert "plugins/imageio/format/tiff/bpp=16" in RECIPE.settings
    assert "resourcelevel=mini" in RECIPE.settings


def test_the_exposure_step_is_left_to_darktable_and_the_compensation_taken_out_of_the_copy() -> (
    None
):
    """Fixed settings would be wrong for a DNG with a base exposure of its own (ADR-0036)."""
    assert STEPS["exposure"] is False
    # The two places darktable 5.8.0 reads it from: Exif.Photo and Exif.Image.
    assert RECIPE.zeroed_tags == ("ExifIFD:ExposureCompensation", "IFD0:ExposureCompensation")


def test_any_change_to_the_recipe_or_the_engine_gives_another_identity() -> None:
    others = [
        replace(RECIPE, engine_version="5.8.1"),
        replace(RECIPE, xmp=RECIPE.xmp + b" "),
        replace(RECIPE, options=(*RECIPE.options, "--verbose")),
        replace(RECIPE, settings=RECIPE.settings[1:]),
        replace(RECIPE, zeroed_tags=()),
        replace(RECIPE, zeroed_tags=RECIPE.zeroed_tags[:1]),
        # The same words, the last option now a setting.
        replace(
            RECIPE, options=RECIPE.options[:-1], settings=(RECIPE.options[-1], *RECIPE.settings)
        ),
    ]
    identities = {RECIPE.identity, *(other.identity for other in others)}

    assert len(identities) == len(others) + 1
    assert replace(RECIPE).identity == RECIPE.identity
    assert re.fullmatch(r"darktable-5\.8\.0-[0-9a-f]{16}", RECIPE.identity)


def test_the_render_code_and_the_recipe_name_no_camera_and_no_file_format() -> None:
    folder = Path(image_roll.render.__file__).parent
    sources = [*folder.glob("*.py"), folder / "recipe.xmp"]
    assert len(sources) >= 6
    for path in sources:
        text = path.read_text(encoding="utf-8")
        assert CAMERA_NAMES.search(text) is None, f"{path.name} names a camera"
        assert EXTENSION_LITERALS.search(text) is None, f"{path.name} lists a file extension"
