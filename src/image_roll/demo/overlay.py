"""Made-up composition overlays for the demo roll, from the shapes its pictures are drawn with.

The demo is analysed without the model passes (``docs/analysis.md`` §4.1), so nothing measures
a subject, an object or a depth band in it. The demo knows what it drew, though: each scene's
subject, the things round it and where its ground lies. :func:`write_demo_overlays` writes
those as the overlay the shot view draws, through the analysis's own writer, into the preview
cache beside each photo's previews, so the app, its end-to-end tests and a person trying it see
every layer.

The mountain is left with none, like a shot analysed before the overlay was kept, so the app's
"no overlay" state is on the roll too. Nothing here reads a model, and the readings, the scores
and the reasons stay those of the cheap pass.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from image_roll.analysis.depth import DEPTH_BANDS, band_map
from image_roll.analysis.detection import COCO_NAMES, DETECTIONS, Box, Detected, Role, pack
from image_roll.analysis.preview import write_overlay
from image_roll.analysis.subject import SUBJECT_MASK, shared_mask
from image_roll.catalogue.models import FileKind
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo.scenes import FRAME, Pen

#: Scenes whose shots get no overlay: the roll's example of a shot analysed before it existed.
NO_OVERLAY = frozenset({"mountain"})

_WHITE = (255, 255, 255)
_BLACK = (0, 0, 0)

type Corners = tuple[float, float, float, float]


class PlannedShot(Protocol):
    """What :func:`write_demo_overlays` reads of a shot of the plan (``build.DemoShot``)."""

    @property
    def stem(self) -> str: ...
    @property
    def scene(self) -> str: ...
    @property
    def shift(self) -> int: ...
    @property
    def portrait(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class Thing:
    """An object round the subject: its corners in the drawing's pixels, class and role."""

    corners: Corners
    name: str
    role: Role


@dataclass(frozen=True, slots=True)
class Plan:
    """What one scene's overlay holds, for one shift of its subject."""

    #: Draws the subject in white on the black pen.
    subject: Callable[[Pen], None]
    things: tuple[Thing, ...]
    #: Where the background meets the middle and the middle the foreground, in pixels down
    #: the drawing. ``None`` for a scene split by its subject alone: the subject near, the
    #: rest far.
    levels: tuple[float, float] | None


def _plan(scene: str, shift: int) -> Plan | None:
    """The scene's subject, things and bands, moved by the shot's shift, or none."""
    s = shift
    if scene == "hills":

        def tree(pen: Pen) -> None:
            pen.box(236 + s, 388, 246 + s, 470, _WHITE)
            pen.disc(241 + s, 372, 40, _WHITE)

        return Plan(tree, (), (330, 500))
    if scene == "lighthouse":
        x = 250 + s

        def tower(pen: Pen) -> None:
            pen.shape([(x - 20, 380), (x - 12, 232), (x + 12, 232), (x + 20, 380)], _WHITE)
            pen.box(x - 16, 210, x + 16, 232, _WHITE)

        return Plan(tower, (), (380, 440))
    if scene == "street":
        x = 420 + s

        def walker(pen: Pen) -> None:
            pen.person(x, 522, 190, _WHITE)
            pen.box(x + 22, 420, x + 44, 450, _WHITE)

        return Plan(
            walker,
            (
                Thing((x - 26, 332, x + 26, 524), "person", Role.SUBJECT),
                Thing((x + 22, 420, x + 44, 450), "handbag", Role.SUPPORTING),
            ),
            (200, 520),
        )
    if scene == "portrait":
        x = 480 + s

        def sitter(pen: Pen) -> None:
            pen.shape([(x - 250, 640), (x - 150, 470), (x + 150, 470), (x + 250, 640)], _WHITE)
            pen.box(x - 34, 400, x + 34, 480, _WHITE)
            pen.disc(x, 300, 130, _WHITE)

        return Plan(sitter, (Thing((x - 250, 170, x + 250, 640), "person", Role.SUBJECT),), None)
    if scene == "beach":
        x = 620 + s

        def bather(pen: Pen) -> None:
            pen.person(x, 560, 150, _WHITE)

        return Plan(
            bather,
            (
                Thing((x - 20, 410, x + 20, 562), "person", Role.SUBJECT),
                Thing((x + 88, 518, x + 132, 562), "sports ball", Role.SUPPORTING),
                Thing((110, 270, 370, 560), "umbrella", Role.COMPETING),
            ),
            (250, 430),
        )
    if scene == "forest":
        x = 330 + s

        def trunk(pen: Pen) -> None:
            pen.box(x, 0, x + 86, 960, _WHITE)

        return Plan(trunk, (), (300, 860))
    if scene == "lake":
        x = 660 + s

        def boat(pen: Pen) -> None:
            pen.shape([(x - 70, 470), (x + 70, 470), (x + 46, 500), (x - 46, 500)], _WHITE)
            pen.stroke([(x, 470), (x, 350)], _WHITE, 4)
            pen.shape([(x + 4, 360), (x + 4, 460), (x + 66, 460)], _WHITE)

        return Plan(boat, (Thing((x - 70, 350, x + 70, 500), "boat", Role.SUBJECT),), (330, 500))
    if scene == "city":
        x = 480 + s

        def car(pen: Pen) -> None:
            pen.box(x, 588, x + 90, 606, _WHITE)
            pen.disc(x + 18, 608, 9, _WHITE)
            pen.disc(x + 72, 608, 9, _WHITE)

        return Plan(car, (Thing((x, 588, x + 90, 617), "car", Role.SUBJECT),), (330, 588))
    if scene == "garden":
        x = 470 + s

        def flower(pen: Pen) -> None:
            for step in range(6):
                angle = step * math.tau / 6
                pen.disc(x + 34 * math.cos(angle), 400 + 34 * math.sin(angle), 22, _WHITE)
            pen.disc(x, 400, 18, _WHITE)

        return Plan(flower, (), (300, 470))
    if scene == "cafe":
        left, right = 250 + s, 720 - s

        def diner(pen: Pen) -> None:
            pen.person(left, 560, 210, _WHITE)

        return Plan(
            diner,
            (
                Thing((left - 28, 350, left + 28, 562), "person", Role.SUBJECT),
                Thing((330, 430, 630, 560), "diningtable", Role.SUPPORTING),
                Thing((130, 60, 830, 230), "umbrella", Role.COMPETING),
                Thing((right - 26, 360, right + 26, 562), "person", Role.COMPETING),
                # Small and away from the subject: the overlay leaves a minor box out.
                Thing((400, 404, 430, 430), "cup", Role.MINOR),
            ),
            (230, 470),
        )
    if scene == "bridge":
        x = 330 + s

        def walker(pen: Pen) -> None:
            pen.person(x, 562, 70, _WHITE)

        return Plan(
            walker,
            (
                Thing((x - 10, 492, x + 10, 563), "person", Role.SUBJECT),
                Thing((x - 60, 560, x + 60, 584), "boat", Role.SUPPORTING),
            ),
            (250, 470),
        )
    return None


def demo_overlay(
    scene: str, shift: int, *, portrait: bool = False
) -> dict[str, NDArray[np.generic]]:
    """The overlay's parts for a shot of ``scene``, as the analysis would hand them on.

    Empty for a scene with no plan. The drawing is the scene's own size: 960 by 640, or 640 by
    960 for an upright scene.
    """
    plan = None if scene in NO_OVERLAY else _plan(scene, shift)
    if plan is None:
        return {}
    width, height = (FRAME[1], FRAME[0]) if portrait else FRAME
    pen = Pen((width, height), _BLACK, _BLACK)
    plan.subject(pen)
    subject = np.asarray(pen.finish().convert("L"), dtype=np.uint8) >= 128
    labels = _bands(plan.levels, subject, (width, height))
    return {
        SUBJECT_MASK: shared_mask(subject),
        DETECTIONS: pack([_detected(thing, (width, height)) for thing in plan.things]),
        DEPTH_BANDS: band_map(labels),
    }


def _bands(
    levels: tuple[float, float] | None, subject: NDArray[np.bool_], size: tuple[int, int]
) -> NDArray[np.uint8]:
    """The drawing's depth labels: 0 foreground, 1 middle, 2 background."""
    width, height = size
    if levels is None:
        return np.where(subject, 0, 2).astype(np.uint8)
    far, near = levels
    rows = np.arange(height, dtype=np.float64)[:, None]
    columns = np.arange(width, dtype=np.float64)[None, :]
    # A gentle wave, so the lines between the bands are not ruled.
    wave = 6.0 * np.sin(columns / 120.0)
    labels = np.full((height, width), 1, dtype=np.uint8)
    labels[rows < far + wave] = 2
    labels[rows >= near - wave] = 0
    return labels


def _detected(thing: Thing, size: tuple[int, int]) -> Detected:
    width, height = size
    left, top, right, bottom = thing.corners
    return Detected(
        Box(
            left=_clip(left / width),
            top=_clip(top / height),
            right=_clip(right / width),
            bottom=_clip(bottom / height),
            score=0.9,
            label=COCO_NAMES.index(thing.name),
        ),
        thing.role,
    )


def _clip(value: float) -> float:
    return min(1.0, max(0.0, value))


def write_demo_overlays(
    settings: Settings, catalogue: Catalogue, roll_name: str, shots: Sequence[PlannedShot]
) -> int:
    """Write each analysed photo's made-up overlay beside its previews. Returns how many."""
    roll = catalogue.get_roll(roll_name)
    by_stem = {shot.stem: shot for shot in shots}
    records = {record.id: record for record in catalogue.list_files(roll_id=roll.id)}
    written = 0
    for shot in catalogue.list_shots(roll.id):
        result = catalogue.get_shot_analysis(shot.id)
        if result is None or result.source_file_id is None or result.source_sha256 is None:
            continue
        record = records.get(result.source_file_id)
        planned = None if record is None else by_stem.get(record.rel_path.stem)
        if planned is None or record is None or record.kind is FileKind.VIDEO:
            continue
        parts = demo_overlay(planned.scene, planned.shift, portrait=planned.portrait)
        if write_overlay(settings, roll.name, result.source_sha256, parts) is not None:
            written += 1
    return written
