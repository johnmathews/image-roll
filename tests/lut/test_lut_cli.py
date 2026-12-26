"""``image-roll lut``: the chart out, and the tables in profiles."""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

import image_roll.lut
import image_roll.lut.cli as cli
from image_roll.cli import main
from image_roll.config import ENV_PHOTOS_ROOT
from image_roll.lut.cube import read_cube
from image_roll.lut.matching import CHART_NAME
from image_roll.lut.profile import read_profile
from tests.lut.colours import lut_of
from tests.lut.profiles import binary, write_profile


@pytest.fixture(autouse=True)
def no_dataset(monkeypatch: pytest.MonkeyPatch) -> None:
    """These commands run on any computer, not only the one that holds the photos."""
    monkeypatch.delenv(ENV_PHOTOS_ROOT, raising=False)


@pytest.fixture
def out(tmp_path: Path) -> Path:
    return tmp_path / "luts"


def test_the_chart_is_written_under_the_name_a_fit_looks_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["lut", "chart", str(tmp_path)]) == 0

    assert (tmp_path / CHART_NAME).is_file()
    assert str(tmp_path / CHART_NAME) in capsys.readouterr().out


def test_a_profile_becomes_a_cube_file_and_what_it_lacks_is_said(
    tmp_path: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    profile = write_profile(tmp_path / "quiet.xmp", binary(lut_of(16)), Saturation="+12")

    assert main(["lut", "profile", str(profile), "--out", str(out)]) == 0

    np.testing.assert_allclose(
        read_cube(out / "quiet.cube").table, lut_of(16).table, atol=1 / 65535
    )
    said = capsys.readouterr().out
    assert "Saturation" in said
    assert "not been compared" in said


def test_a_name_that_is_no_text_is_printed_and_stops_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Linux allows such a name and macOS does not, so nothing is written under it here."""
    monkeypatch.setattr(cli, "write_chart", lambda path: None)
    monkeypatch.setattr(cli, "write_cube", lambda path, lut: None)
    profile = read_profile(write_profile(tmp_path / "x.xmp", binary(lut_of(4))))
    monkeypatch.setattr(cli, "read_profile", lambda path: profile)

    assert main(["lut", "chart", f"{tmp_path}/bad\udcff"]) == 0
    assert main(["lut", "profile", "bad\udcff.xmp", "--out", str(tmp_path)]) == 0

    said = capsys.readouterr().out
    assert f"bad\ufffd/{CHART_NAME}.\nNext: develop" in said
    assert "bad\ufffd.cube." in said


def test_a_preset_without_a_table_is_refused_by_name(
    tmp_path: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "sliders.xmp").write_text("<x/>")

    assert main(["lut", "profile", str(tmp_path / "sliders.xmp"), "--out", str(out)]) == 1

    assert "holds no colour table" in capsys.readouterr().err
    assert not out.exists()


def test_one_bad_profile_does_not_stop_the_others(
    tmp_path: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.xmp"
    bad.write_text('<?xml version="1.0" encoding="foo"?><x/>')
    good = write_profile(tmp_path / "good.xmp", binary(lut_of(4)))

    assert main(["lut", "profile", str(bad), str(good), "--out", str(out)]) == 1

    assert "bad.xmp" in capsys.readouterr().err
    assert (out / "good.cube").is_file()


def test_two_profiles_of_one_name_are_refused_before_any_is_written(
    tmp_path: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = []
    for folder, name in (("a", "x.xmp"), ("b", "X.xmp")):
        (tmp_path / folder).mkdir()
        paths.append(str(write_profile(tmp_path / folder / name, binary(lut_of(4)))))

    assert main(["lut", "profile", *paths, "--out", str(out), "--replace"]) == 1

    said = capsys.readouterr().err
    assert paths[0] in said
    assert paths[1] in said
    assert not out.exists()


#: No camera, maker or bought preset is named in the code (README, decision 10).
CAMERA_NAMES = re.compile(
    r"fuji|x100|x-trans|iphone|apple|canon|nikon|sony|leica|olympus|panasonic|pentax|ricoh|"
    r"sigma|hasselblad|samsung|gopro|kodak|portra|velvia|provia",
    re.IGNORECASE,
)


def test_no_camera_or_preset_is_named_in_the_code() -> None:
    sources = sorted(Path(image_roll.lut.__file__).parent.glob("*.py"))

    named = [
        f"{source.name}: {line.strip()}"
        for source in sources
        for line in source.read_text(encoding="utf-8").splitlines()
        if CAMERA_NAMES.search(line)
    ]

    assert len(sources) >= 8
    assert named == []
