"""``image-roll demo-raws``: the demo roll's RAW files prepared without darktable.

The demo's RAW files are stand-ins that no decoder reads, so ``image-roll render-queue`` prepares
none of them. This works off the same queue with a drawn picture in place of the render: the
photo without the look that its camera gave it. The rest is the real thing, from the reduced
picture to the place that is measured beside the camera's own. It serves development and the
end-to-end tests of the Edit view (docs/api.md §2.3).
"""

from __future__ import annotations

import json
import tempfile
from collections.abc import Callable
from pathlib import Path
from time import sleep

import numpy as np
from numpy.typing import NDArray
from PIL import Image

from image_roll.catalogue.models import FileRecord
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo.build import DEMO_SHOTS, DEMO_SOURCE, DemoError, draw_picture
from image_roll.lut.tiff import write_rgb16
from image_roll.render.camera import CameraPicture, camera_picture
from image_roll.render.errors import Why
from image_roll.render.queue import Queue, Request
from image_roll.render.reduced import Unplaced, measured_file, reduced_file, write_reduced

#: How each RAW file that is asked for ends.
HOW = ("ready", "unplaced", "failed")

#: How often a watch looks for a new request.
_LOOK_SECONDS = 0.2
_WHITE = 65535


def prepare_demo_raws(
    settings: Settings,
    how: str,
    *,
    seconds: float = 0.0,
    say: Callable[[str], None] = lambda line: None,
) -> int:
    """Answer every request in the queue, and return how many. ``seconds`` is how long each takes
    at least, so the app's wait can be seen."""
    _refuse_other_rolls(settings)
    queue = Queue(settings)
    answered = 0
    with queue.at_work():
        while (request := queue.take()) is not None:
            sleep(seconds)
            if how == "failed":
                queue.fail(request, Why.NO_PICTURE)
            else:
                _prepare(settings, request, placed=how == "ready")
                queue.done(request)
            answered += 1
            say(f"{request.sha256[:12]} of roll {request.roll}: {how}")
    return answered


def watch_demo_raws(
    settings: Settings, how: str, *, seconds: float, say: Callable[[str], None]
) -> None:
    """Answer the requests as they come, until Ctrl+C."""
    while True:
        prepare_demo_raws(settings, how, seconds=seconds, say=say)
        sleep(_LOOK_SECONDS)


def _refuse_other_rolls(settings: Settings) -> None:
    # A stand-in must never pass for the picture of a real RAW file.
    if settings.catalogue_db.is_file():
        with Catalogue.open(settings.catalogue_db) as catalogue:
            rolls = catalogue.list_rolls()
        if rolls and all(roll.source == DEMO_SOURCE for roll in rolls):
            return
    raise DemoError(
        f"Couldn't prepare the demo's RAW files: the dataset at {settings.photos_root} does not "
        "hold the demo roll alone. Nothing was changed.",
        hint="Build the demo roll in a local folder first: image-roll demo-roll",
    )


def _prepare(settings: Settings, request: Request, *, placed: bool) -> None:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.get_roll(request.roll)
        record = next(
            each for each in catalogue.list_files(roll_id=roll.id) if each.sha256 == request.sha256
        )
        shot = catalogue.get_shot(record.shot_id)
        beside = camera_picture(settings, roll.name, shot, catalogue.list_files(shot_id=shot.id))
    target = reduced_file(settings, request.roll, request.sha256)
    with tempfile.TemporaryDirectory(prefix="image-roll-demo-") as temporary:
        render = Path(temporary) / "render.tif"
        write_rgb16(render, _without_the_look(_photo(record, beside)))
        write_reduced(render, target, None if beside is None else beside.preview)
    if not placed and beside is not None:
        measured = measured_file(target)
        told = {"place": None, "unplaced": Unplaced.NO_MATCH, "detail": "The demo says so."}
        measured.write_text(json.dumps(json.loads(measured.read_bytes()) | told))


def _photo(record: FileRecord, beside: CameraPicture | None) -> Image.Image:
    if beside is not None:
        with Image.open(beside.preview) as preview:
            return preview.convert("RGB")
    shot = next(each for each in DEMO_SHOTS if each.stem == record.rel_path.stem)
    return draw_picture(shot, np.random.default_rng(0))


def _without_the_look(photo: Image.Image) -> NDArray[np.uint16]:
    """Flatter and paler, as a RAW file is beside its JPG."""
    colours = np.asarray(photo, dtype=np.float64) / 255
    grey = colours @ np.array([0.3, 0.59, 0.11])
    pale = 0.7 * colours + 0.3 * grey[..., None]
    whole: NDArray[np.uint16] = np.rint((0.05 + 0.8 * pale) * _WHITE).astype(np.uint16)
    return whole
