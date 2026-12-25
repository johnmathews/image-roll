"""The presets that an edit can have, from what a real check leaves on the disk (docs/api.md §4.20).

``tests/web/test_edits.py`` writes the records by hand. This holds the two together.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from image_roll.catalogue.models import FileKind, FileMetadata, ScannedFile, ShotDraft, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.web.edits import edit_json
from tests.presets.support import Shoot


def presets(shoot: Shoot, model: str) -> object:
    name = f"{model}.RAF"
    raw = ScannedFile(
        PurePosixPath(name),
        1,
        model.encode().hex().ljust(64, "0"),
        FileKind.RAW,
        "raf",
        FileMetadata(make="ACME", model=model),
    )
    with Catalogue.open(shoot.settings.catalogue_db) as catalogue:
        draft = ShotDraft(name, ShotShape.RAW, (raw,))
        roll = catalogue.create_roll(f"2026-12-26_{model}", "test", [draft], actor="test")
        (shot,) = catalogue.list_shots(roll.id)
        edit = edit_json(shoot.settings, shot, catalogue.list_files(shot_id=shot.id), None)
    assert edit is not None
    return edit["presets"], edit["presets_off"]


def test_a_finished_check_gives_the_presets_of_its_camera(shoot: Shoot) -> None:
    # Green fails its check, and can be chosen all the same. No preset is not among them.
    assert presets(shoot, "One") == (["Green", "Warm"], None)
    assert presets(shoot, "Two") == ([], "no_preset_fits")
