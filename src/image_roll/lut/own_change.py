"""Each photo's own change of exposure and contrast, made before a preset's LUT.

A LUT does the same to every photo. Settings such as Highlights and Shadows do not: how much they
do to a colour depends on the photo it is in. Most of that is a change of the whole photo's
exposure and contrast, and how large it is can be told from the photo's own tones.

So a rule turns two figures of a render into its change. It is learned with the LUT, from the
same photos: the LUT is fitted with the rule's changes made, then the change that would suit each
photo best is looked up, then the rule is fitted to those, and so on. For a photo to come only
its render is needed. ``docs/matching.md`` §4.3 has the measurements.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray

from image_roll.lut.apply import sample
from image_roll.lut.colour import delta_e_lab, srgb_decode, srgb_encode, srgb_to_lab
from image_roll.lut.cube import Lut
from image_roll.lut.fit import Evidence
from image_roll.lut.pair import Colours, halve, reduce_picture

#: The change a rule may make. The best changes for 75 real pairs went from -0.40 to +0.56 stops
#: and from 0.83 to 1.38 in contrast. The bounds hold these, and are as wide both ways.
MOST_STOPS = 0.6
LEAST_CONTRAST, MOST_CONTRAST = 0.7, 1.4
#: Three numbers stand behind the exposure: what each of the two figures adds, and what all photos
#: need alike, which goes into the LUT. The same holds for the contrast. Every fit needs twice as
#: many scenes, or there is no rule.
FEWEST_SCENES = 6

#: The encoded value that contrast turns about. It stays where it is.
_PIVOT = 0.45
#: The weight of each colour in the light it gives, from sRGB's own definition.
_LIGHT = np.array([0.2126, 0.7152, 0.0722])
#: Added to the light, so that black is a brightness too: 8 stops under white.
_BLACK = 2.0**-8
_WHITE = 65535

#: How often the LUT and the rule are fitted in turn.
_ROUNDS = 4
#: How hard the rule is held to doing nothing, against the photos' figures.
_HOLD = 2.0
#: What a change of one stop, or of 1 in contrast, must gain at least (CIEDE2000), as a square.
_COST = 0.3
#: The changes that are tried, and then those round the best of them. They go well past the bounds
#: of a rule: a search that ends at its own edge would take that edge for what a photo needs.
_STOPS = np.linspace(-0.8, 0.8, 9)
_CONTRASTS = np.linspace(0.55, 1.6, 8)
_STOPS_NEAR = np.array([-0.1, 0.0, 0.1])
_CONTRASTS_NEAR = np.array([-0.07, 0.0, 0.07])
#: The places in a photo that a change is tried on.
_PLACES = 1000


@dataclass(frozen=True, slots=True)
class Tones:
    """The two figures of a render that a rule goes by."""

    #: How bright its light parts are, in stops under white: a quarter of the photo is brighter.
    light: float
    #: How far the photo's brightness spreads: the standard deviation, in stops.
    spread: float


def tones_of(render: NDArray[np.uint16]) -> Tones:
    """The figures of a render, 16 bits a channel, at its full size or reduced.

    It is first averaged to the size at which colours are compared, for noise and fine detail
    spread the tones of a full picture. So a picture and its own reduced form give one answer.
    """
    small = halve(reduce_picture(render).colours).reshape(-1, 3)
    if small.size == 0:  # a strip too thin to average
        small = np.asarray(render / _WHITE, dtype=np.float32).reshape(-1, 3)
    bright = np.log2(srgb_decode(small) @ _LIGHT + _BLACK)
    return Tones(float(np.percentile(bright, 75)), float(bright.std()))


@dataclass(frozen=True, slots=True)
class Change:
    """A change of exposure, in stops, and then of contrast, as a factor."""

    stops: float = 0.0
    contrast: float = 1.0

    def of(self, colours: NDArray[np.floating]) -> Colours:
        """Colours after the change, 0 to 1 and sRGB-encoded as before it."""
        return _changed(colours, self.stops, self.contrast)

    def on_pixels(self, image: NDArray[np.uint16]) -> NDArray[np.uint16]:
        """A picture of 16 bits a channel after the change, of any size."""
        return self.table()[image]

    def table(self) -> NDArray[np.uint16]:
        """What becomes of each of the 65,536 values. Every channel changes by itself."""
        after = self.of(np.arange(_WHITE + 1) / _WHITE).astype(np.float64)
        return np.rint(after * _WHITE).astype(np.uint16)

    def on_evidence(self, evidence: Evidence) -> Evidence:
        """What a pair shows when its render is changed first."""
        return replace(evidence, colours=self.of(evidence.colours))

    @property
    def shown(self) -> Change:
        """The change on the two decimals that a report has."""
        return Change(round(self.stops, 2), round(self.contrast, 2))

    def __str__(self) -> str:
        if self.shown == NO_CHANGE:
            return "none"
        return f"{self.stops:+.2f} stops, contrast {self.contrast:.2f}"


NO_CHANGE = Change()


@dataclass(frozen=True, slots=True)
class Part:
    """What one figure of a photo adds to its change."""

    #: The figure's mean over the photos of the fit, and its standard deviation.
    middle: float
    scale: float
    #: What is added to the exposure and to the contrast where the figure is one scale over the
    #: middle.
    stops: float
    contrast: float

    def steps(self, figure: float) -> float:
        return (figure - self.middle) / self.scale


@dataclass(frozen=True, slots=True)
class Rule:
    """Turns a photo's figures into its change."""

    light: Part
    spread: Part

    def change_for(self, tones: Tones) -> Change:
        """The change for a photo. It is bounded, however far its figures lie from the fit's."""
        light, spread = self.light.steps(tones.light), self.spread.steps(tones.spread)
        stops = light * self.light.stops + spread * self.spread.stops
        contrast = 1 + light * self.light.contrast + spread * self.spread.contrast
        return Change(
            min(max(stops, -MOST_STOPS), MOST_STOPS),
            min(max(contrast, LEAST_CONTRAST), MOST_CONTRAST),
        )

    def to_json(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Rule:
        """A rule as :meth:`to_json` gave it. ``ValueError`` or ``TypeError`` when it is none."""
        parts = {name: Part(**part) for name, part in data.items()}
        for part in parts.values():
            if not all(math.isfinite(each) for each in asdict(part).values()) or part.scale <= 0:
                raise ValueError("a rule holds a number that is none")
        return cls(**parts)


@dataclass(frozen=True, slots=True, eq=False)
class Places:
    """The colours at some places of a photo: in the render, and in the editor's export."""

    render: Colours
    export: Colours

    @classmethod
    def among(cls, render: Colours, export: Colours) -> Places:
        """Some of these places, spread evenly over them by chance. The same ones every time."""
        count = min(_PLACES, len(render))
        chosen = np.random.default_rng(1).choice(len(render), count, replace=False)
        return cls(render[chosen], export[chosen])


@dataclass(frozen=True, slots=True, eq=False)
class Lesson:
    """What a rule learns from one photo of its fit."""

    tones: Tones
    places: Places


def learn_rule(lessons: Sequence[Lesson], fit: Callable[[Sequence[Change]], Lut]) -> Rule:
    """The rule for these photos. ``fit`` gives the LUT for when each photo is changed so first."""
    figures = np.array([[each.tones.light, each.tones.spread] for each in lessons])
    middle, scale = figures.mean(axis=0), figures.std(axis=0) + 1e-6
    steps = (figures - middle) / scale

    def rule(slopes: NDArray[np.float64]) -> Rule:
        parts = zip(middle, scale, slopes, strict=True)
        return Rule(*(Part(float(m), float(s), float(e), float(c)) for m, s, (e, c) in parts))

    learned = rule(np.zeros((2, 2)))
    for _ in range(_ROUNDS):
        lut = fit([learned.change_for(each.tones) for each in lessons])
        best = np.array([_best_change(lut, each.places) for each in lessons])
        learned = rule(np.linalg.solve(steps.T @ steps + _HOLD * np.eye(2), steps.T @ best))
    return learned


def _best_change(lut: Lut, places: Places) -> tuple[float, float]:
    """The exposure and the contrast that bring the LUT's result closest to the export."""
    wanted = srgb_to_lab(places.export)

    def closest(
        stops: NDArray[np.floating], contrasts: NDArray[np.floating]
    ) -> tuple[float, float]:
        exposure, contrast = (
            each.reshape(-1, 1, 1) for each in np.meshgrid(stops, contrasts, indexing="ij")
        )
        ours = np.clip(sample(lut, _changed(places.render, exposure, contrast)), 0, 1)
        off = delta_e_lab(srgb_to_lab(ours), wanted[None]).mean(axis=-1)
        cost = off + _COST * (exposure**2 + (contrast - 1) ** 2).reshape(-1)
        place = int(cost.argmin())
        return float(exposure.flat[place]), float(contrast.flat[place])

    stops, contrast = closest(_STOPS, _CONTRASTS)
    return closest(_STOPS_NEAR + stops, _CONTRASTS_NEAR + contrast)


def _changed(
    colours: NDArray[np.floating],
    stops: float | NDArray[np.float64],
    contrast: float | NDArray[np.float64],
) -> Colours:
    brighter = srgb_encode(srgb_decode(colours) * 2.0**stops)
    return np.clip(_PIVOT + (brighter - _PIVOT) * contrast, 0, 1).astype(np.float32)
