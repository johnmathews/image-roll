"""The presets that an edit can have, from what a real check leaves on the disk (docs/api.md §4.20).

``tests/web/test_edits.py`` writes the records by hand. This holds the two together.
"""

from __future__ import annotations

import json
from pathlib import PurePosixPath

import pytest

from image_roll.catalogue.models import FileKind, FileMetadata, ScannedFile, ShotDraft, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.lut.errors import LutError
from image_roll.lut.matching import read_fitted, record_path
from image_roll.presets.files import luts_folder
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
        edit = edit_json(
            shoot.settings, "a roll", shot, catalogue.list_files(shot_id=shot.id), None
        )
    assert edit is not None
    return edit["presets"], edit["presets_off"]


def test_a_finished_check_gives_the_presets_of_its_camera(shoot: Shoot) -> None:
    # Green fails its check, and can be chosen all the same. No preset is not among them.
    assert presets(shoot, "One") == (["Green", "Warm"], None)
    assert presets(shoot, "Two") == ([], "no_preset_fits")


@pytest.mark.parametrize("damage", ["format", "own_change", "another LUT", "no LUT", "no record"])
def test_a_lut_that_the_check_refuses_gives_no_preset(shoot: Shoot, damage: str) -> None:
    """The fields are checked without the table, so this holds them to ``read_fitted``."""
    for cube in luts_folder(shoot.settings).glob("*/preset.cube"):
        record = record_path(cube)
        data = json.loads(record.read_text(encoding="utf-8"))
        if data["preset"] != "Warm":
            continue
        match damage:
            case "format":
                record.write_text(json.dumps({**data, "format": data["format"] - 1}))
            case "own_change":
                del data["own_change"]
                record.write_text(json.dumps(data))
            case "another LUT":
                cube.write_text(cube.read_text(encoding="utf-8") + "\n")
            case "no LUT":
                cube.unlink()
            case _:
                record.unlink()
        with pytest.raises(LutError):
            read_fitted(cube)
    assert presets(shoot, "One") == (["Green"], None)
