"""The develop settings an editor writes into its files, and what they do to the chart.

An export names the settings it was made with, in the XMP metadata, unless the person exports
without them. That tells a crop from a preset that treats a colour by what lies round it, which
the pixels of a chart cannot always do. ``docs/presets.md`` §3.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.parsers import expat

from image_roll.lut.tiff import read_xmp

_NAMESPACE = "http://ns.adobe.com/camera-raw-settings/1.0/"

#: By the name in the file, the name the editor shows.
_MOVE = {
    "HasCrop": "a crop",
    "CropAngle": "a crop",
    "PerspectiveUpright": "Transform",
    "PerspectiveVertical": "Transform",
    "PerspectiveHorizontal": "Transform",
    "PerspectiveRotate": "Transform",
    "PerspectiveAspect": "Transform",
    "PerspectiveScale": "Transform",
    "PerspectiveX": "Transform",
    "PerspectiveY": "Transform",
    "LensManualDistortionAmount": "Distortion",
}
_MIX = {
    "Texture": "Texture",
    "Clarity2012": "Clarity",
    "Dehaze": "Dehaze",
    "Sharpness": "Sharpening",
    "LuminanceSmoothing": "Noise Reduction",
    "ColorNoiseReduction": "Noise Reduction",
    "PostCropVignetteAmount": "Vignetting",
    "VignetteAmount": "Vignetting",
    "GrainAmount": "Grain",
}
_FRINGES = "Remove Chromatic Aberration"
_TONES = {
    "Highlights2012": "Highlights",
    "Shadows2012": "Shadows",
    "Whites2012": "Whites",
    "Blacks2012": "Blacks",
    "AutoLateralCA": _FRINGES,
}
#: Where doing nothing is not 0.
_NEUTRAL = {"PerspectiveScale": 100.0}


@dataclass(frozen=True, slots=True)
class ChartSettings:
    """The settings of an exported chart that matter for its pixels, as the editor names them."""

    #: They put a colour in another place. No preset needs one.
    moved: tuple[str, ...]
    #: They mix neighbouring pixels, or change them by where they lie. No LUT holds them.
    mixed: tuple[str, ...]
    #: They are part of a preset's look, and treat a colour by what lies round it.
    tones: tuple[str, ...]

    @property
    def strengths(self) -> tuple[str, ...]:
        """Those of the tones that can be set strong: not the removal of colour fringes."""
        return tuple(each for each in self.tones if each != _FRINGES)

    @property
    def explain_the_rows(self) -> bool:
        """Whether the preset's look alone can pull the chart's rows apart as a distortion does.

        Highlights, Shadows, Whites and Blacks can. The removal of colour fringes alone cannot.
        """
        return not self.moved and not self.mixed and bool(self.strengths)


def settings_of(path: Path) -> ChartSettings | None:
    """What an exported chart says of its settings. ``None`` when it does not say.

    Settings the editor only saved beside the pixels, without applying them, say nothing.
    """
    try:
        settings = parse_settings(read_xmp(path))
    except ValueError:
        return None
    if settings.get("AlreadyApplied", "").casefold() != "true":
        return None
    return ChartSettings(_used(settings, _MOVE), _used(settings, _MIX), _used(settings, _TONES))


def parse_settings(content: bytes) -> dict[str, str]:
    """Every develop setting in an XMP document, held as an attribute or as an element.

    ``ValueError`` says why it cannot be read. The content is not trusted: a document type, and
    so an entity, is refused.
    """
    settings: dict[str, str] = {}
    texts: list[tuple[str, list[str]]] = []

    def refuse_document_type(*_: object) -> None:
        raise ValueError("it declares a document type")

    def start(element: str, attributes: dict[str, str]) -> None:
        for key, value in attributes.items():
            namespace, _, setting = key.rpartition(" ")
            if namespace == _NAMESPACE:
                settings.setdefault(setting, value)
        namespace, _, setting = element.rpartition(" ")
        if namespace == _NAMESPACE:
            texts.append((setting, []))

    def text(data: str) -> None:
        if texts:
            texts[-1][1].append(data)

    def end(element: str) -> None:
        if element.startswith(_NAMESPACE + " "):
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
    except (expat.ExpatError, LookupError) as error:
        # LookupError is for an encoding Python does not know.
        raise ValueError(str(error)) from error
    return settings


def listed(names: Sequence[str]) -> str:
    """The names as they stand in a sentence."""
    return " and ".join(part for part in (", ".join(names[:-1]), names[-1]) if part)


def _used(settings: Mapping[str, str], names: Mapping[str, str]) -> tuple[str, ...]:
    """The names of those that do something, each once."""
    used = (
        shown
        for setting, shown in names.items()
        if setting in settings and _does(settings[setting], _NEUTRAL.get(setting, 0.0))
    )
    return tuple(dict.fromkeys(used))


def _does(value: str, neutral: float) -> bool:
    try:
        return float(value) != neutral
    except ValueError:
        return value.casefold() == "true"
