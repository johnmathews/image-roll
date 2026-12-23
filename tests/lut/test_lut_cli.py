"""``image-roll lut``: the chart out, the exports in, and what is said when they are wrong."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

import image_roll.lut
from image_roll.cli import main
from image_roll.config import ENV_PHOTOS_ROOT
from image_roll.lut.chart import chart_pixels
from image_roll.lut.cli import CHART_NAME
from image_roll.lut.cube import read_cube
from image_roll.lut.matching import UNTOUCHED
from tests.lut.colours import film_look, lut_of
from tests.lut.profiles import binary, write_profile
from tests.lut.test_chart import developed, export, slight_change

type Look = Callable[[NDArray[np.floating]], NDArray[np.float64]]


def unchanged(colours: NDArray[np.floating]) -> NDArray[np.float64]:
    return np.asarray(colours, dtype=np.float64)


@pytest.fixture(autouse=True)
def no_dataset(monkeypatch: pytest.MonkeyPatch) -> None:
    """These commands run on any computer, not only the one that holds the photos."""
    monkeypatch.delenv(ENV_PHOTOS_ROOT, raising=False)


@pytest.fixture
def exports(tmp_path: Path) -> Path:
    return tmp_path / "exports"


@pytest.fixture
def out(tmp_path: Path) -> Path:
    return tmp_path / "luts"


def add(exports: Path, folder: str, look: Look) -> Path:
    (exports / folder).mkdir(parents=True)
    return export(exports / folder / CHART_NAME, developed(look))


def convert(exports: Path, out: Path, *options: str) -> int:
    return main(["lut", "convert", str(exports), "--out", str(out), *options])


def test_the_chart_is_written_under_the_name_convert_looks_for(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["lut", "chart", str(tmp_path)]) == 0

    assert (tmp_path / CHART_NAME).is_file()
    assert str(tmp_path / CHART_NAME) in capsys.readouterr().out


def test_each_preset_folder_becomes_a_cube_file(
    exports: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add(exports, UNTOUCHED, unchanged)
    add(exports, "Warm film", film_look)
    (exports / "notes").mkdir()

    assert convert(exports, out) == 0

    lut = read_cube(out / "Warm film.cube")
    assert [path.name for path in out.iterdir()] == ["Warm film.cube"]
    assert lut.title == "Warm film"
    np.testing.assert_allclose(lut.table, lut_of(64).table, atol=2 / 65535)
    said = capsys.readouterr().out
    assert "came back unchanged" in said
    assert str(out / "Warm film.cube") in said
    assert "notes: skipped" in said


def test_the_folder_with_no_preset_is_no_preset_in_any_letter_case(
    exports: Path, out: Path
) -> None:
    add(exports, "No-Preset", unchanged)
    add(exports, "Warm film", film_look)

    assert convert(exports, out) == 0

    assert [path.name for path in out.iterdir()] == ["Warm film.cube"]


def test_an_altered_chart_stops_the_run_and_offers_the_correction(
    exports: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add(exports, UNTOUCHED, slight_change)
    add(exports, "Warm film", lambda rgb: film_look(slight_change(rgb)))

    assert convert(exports, out) == 1

    said = capsys.readouterr().err
    assert re.search(r"changed .* by \d+\.\d+ on average and \d+\.\d+ at most", said)
    assert "--correct" in said
    assert "--as-is" in said
    assert not out.exists()


def test_the_correction_and_the_plain_conversion_differ(exports: Path, out: Path) -> None:
    add(exports, UNTOUCHED, slight_change)
    add(exports, "Warm film", lambda rgb: film_look(slight_change(rgb)))

    assert convert(exports, out / "corrected", "--correct") == 0
    assert convert(exports, out / "plain", "--as-is") == 0

    grey = (32, 32, 32)
    corrected = read_cube(out / "corrected" / "Warm film.cube").table[grey]
    plain = read_cube(out / "plain" / "Warm film.cube").table[grey]
    level = np.full(3, 32 / 63)
    np.testing.assert_allclose(corrected, film_look(level), atol=0.002)
    np.testing.assert_allclose(plain, film_look(slight_change(level)), atol=0.0001)


def test_a_wrong_export_is_named_and_the_others_are_converted(
    exports: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add(exports, UNTOUCHED, unchanged)
    add(exports, "Good", film_look)
    (exports / "Bad").mkdir()
    export(exports / "Bad" / CHART_NAME, (chart_pixels() >> 8).astype(np.uint8))

    assert convert(exports, out) == 1

    said = capsys.readouterr()
    assert "8 bits" in said.err
    assert [path.name for path in out.iterdir()] == ["Good.cube"]


def test_a_preset_that_did_nothing_is_pointed_out(
    exports: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add(exports, UNTOUCHED, unchanged)
    add(exports, "Forgotten", unchanged)

    assert convert(exports, out) == 0

    assert "changes no colour" in capsys.readouterr().out


@pytest.mark.parametrize("folders", [[], ["Warm film"], [UNTOUCHED]])
def test_missing_exports_are_named(
    exports: Path, out: Path, folders: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    exports.mkdir()
    for folder in folders:
        add(exports, folder, unchanged)

    assert convert(exports, out) == 1

    said = capsys.readouterr().err
    assert ("no preset's chart" if folders == [UNTOUCHED] else UNTOUCHED) in said
    assert not out.exists()


def test_exports_that_are_no_folder_are_refused(
    exports: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert convert(exports, out) == 1
    assert "is not a folder" in capsys.readouterr().err


def test_a_lut_already_there_is_kept_unless_told(
    exports: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add(exports, UNTOUCHED, unchanged)
    add(exports, "Warm film", film_look)
    out.mkdir()
    (out / "Warm film.cube").write_text("mine")

    assert convert(exports, out) == 1
    assert "--replace" in capsys.readouterr().err
    assert (out / "Warm film.cube").read_text() == "mine"

    assert convert(exports, out, "--replace") == 0
    assert read_cube(out / "Warm film.cube").size == 64


def test_converting_leaves_the_exports_as_they_were(exports: Path, out: Path) -> None:
    add(exports, UNTOUCHED, unchanged)
    add(exports, "Warm film", film_look)
    before = {path: path.read_bytes() for path in exports.rglob("*") if path.is_file()}

    convert(exports, out)

    assert {path: path.read_bytes() for path in exports.rglob("*") if path.is_file()} == before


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


def test_a_numbered_chart_beside_the_chart_is_pointed_out(
    exports: Path, out: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    add(exports, UNTOUCHED, unchanged)
    chart = add(exports, "Warm film", film_look)
    newer = chart.with_name("image-roll-chart-2.tif")
    newer.write_bytes(chart.read_bytes())

    assert convert(exports, out) == 1

    said = capsys.readouterr().err
    assert str(newer) in said
    assert "newer" in said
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
