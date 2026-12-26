"""Which LUTs a photo can have. ``test_edit_presets.py`` has them from a real check."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np
import pytest

from image_roll.config import Settings
from image_roll.lut.errors import LutError
from image_roll.lut.matching import record_path
from image_roll.lut.own_change import NO_CHANGE, Change, Part, Rule, Tones
from image_roll.presets.files import drop_unused, luts_folder, results_folder
from image_roll.presets.fitted import camera_named, look_up
from tests.lut.colours import lut_of
from tests.presets.luts import leave_lut, sha256_of

CAMERA = camera_named("Demo", "Demo Camera")
RULE = Rule(Part(-1.0, 1.0, 0.2, 0.1), Part(2.0, 1.0, 0.0, 0.0))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(photos_root=tmp_path / "photos")


def test_each_lut_comes_with_its_rule_its_checksum_and_its_table(settings: Settings) -> None:
    warm = leave_lut(settings, "Warm", lut_of(5), RULE)
    leave_lut(settings, None, lut_of(3))

    found = look_up(settings, CAMERA).fitted

    assert set(found) == {"Warm", None}
    assert found["Warm"].sha256 == sha256_of(warm)
    assert found["Warm"].change_for(Tones(0.0, 2.0)) == Change(0.2, 1.1)
    assert found[None].change_for(Tones(0.0, 2.0)) == NO_CHANGE
    assert np.abs(found["Warm"].lut().table - lut_of(5).table).max() < 1e-7
    assert found[None].lut().size == 3


@pytest.mark.parametrize("newer", ["first", "last"])
def test_of_two_luts_of_a_preset_the_new_one_counts(settings: Settings, newer: str) -> None:
    """A check removes the old one once it has ended."""
    first = leave_lut(settings, "Warm", lut_of(5))
    last = leave_lut(settings, "Warm", lut_of(3))
    for cube, time in ((first, 2 if newer == "first" else 1), (last, 1 if newer == "first" else 2)):
        os.utime(record_path(cube), (time, time))
    assert look_up(settings, CAMERA).fitted["Warm"].lut().size == (5 if newer == "first" else 3)


def test_a_damaged_lut_is_told_by_its_preset_when_its_record_says_it(settings: Settings) -> None:
    whole = leave_lut(settings, "Warm", lut_of(3))
    leave_lut(settings, "Warm", lut_of(5)).write_bytes(b"another")
    leave_lut(settings, "Green", lut_of(3)).write_bytes(b"another")
    leave_lut(settings, "Phone", lut_of(3), model="Demo Phone").write_bytes(b"another")
    leave_lut(settings, "Old", lut_of(3), recipe="older").write_bytes(b"another")
    found = look_up(settings, CAMERA)
    # One that is whole is used, as everywhere.
    assert found.fitted["Warm"].sha256 == sha256_of(whole)
    assert found.problem("Warm") is None
    assert "not the one" in (found.problem("Green") or "")
    assert [found.problem(name) for name in ("Phone", "Old", None)] == [None] * 3

    # Nobody knows which preset this one was for, so no other can be called gone.
    record_path(leave_lut(settings, "Lost", lut_of(3))).write_text("[]")
    found = look_up(settings, CAMERA)
    assert "record" in (found.problem("Lost") or "") and "record" in (found.problem(None) or "")
    assert found.problem("Warm") is None


def test_a_check_that_clears_up_leaves_no_lut_without_its_record_behind(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The record goes first, so what is half gone counts as gone and not as damaged."""
    cube = leave_lut(settings, "Warm", lut_of(3))
    results_folder(settings).mkdir(parents=True)
    seen: list[bool] = []
    monkeypatch.setattr(shutil, "rmtree", lambda *_, **__: seen.append(record_path(cube).exists()))
    drop_unused(settings, [], [])
    assert seen == [False]


def test_a_rule_that_is_none_leaves_the_lut_out(settings: Settings) -> None:
    broken = {**RULE.to_json(), "light": {"middle": 0, "scale": 0, "stops": 0, "contrast": 0}}
    leave_lut(settings, "Warm", lut_of(3), own_change=broken)
    leave_lut(settings, "Green", lut_of(3), own_change=[1])
    assert look_up(settings, CAMERA).fitted == {}


def test_a_link_out_of_the_folder_is_not_followed(settings: Settings, tmp_path: Path) -> None:
    cube = leave_lut(settings, "Warm", lut_of(3))
    cube.parent.rename(tmp_path / "outside")
    cube.parent.symlink_to(tmp_path / "outside")
    assert look_up(settings, CAMERA).fitted == {}
    assert record_path(cube).is_file()


def test_a_lut_that_changed_since_it_was_chosen_is_not_read(settings: Settings) -> None:
    cube = leave_lut(settings, "Warm", lut_of(3))
    chosen = look_up(settings, CAMERA).fitted["Warm"]

    cube.write_bytes(cube.read_bytes() + b"\n")
    with pytest.raises(LutError, match="replaced"):
        chosen.lut()
    cube.unlink()
    with pytest.raises(LutError, match="cannot be read"):
        chosen.lut()


def test_without_a_check_there_are_none(settings: Settings) -> None:
    assert not luts_folder(settings).exists()
    assert look_up(settings, CAMERA).fitted == {}
