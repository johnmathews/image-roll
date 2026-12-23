"""``image-roll lut fit`` and ``image-roll lut report``, from folders to a verdict."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.cli import main
from image_roll.config import ENV_PHOTOS_ROOT
from image_roll.lut.cube import Lut, write_cube
from image_roll.lut.matching import UNTOUCHED, read_matching, record_path
from image_roll.render.recipe import RECIPE
from tests.lut.colours import film_look
from tests.lut.scenes import Floats, Shoot, develop, scene

#: P2 and P5 are exported with a preset, so they are held out. No other photo is needed for a
#: third of five.
NAMES = ("P1", "P2", "P3", "P4", "P5")


#: What the preset does to red, green and blue, after the look.
WARM = np.array([1.1, 1.0, 0.85], dtype=np.float32)


def warm(colours: NDArray[np.floating]) -> Floats:
    result: Floats = np.clip(film_look(colours) * WARM, 0, 1)
    return result


@pytest.fixture(scope="module")
def shoot(tmp_path_factory: pytest.TempPathFactory) -> Shoot:
    """Five photos, developed twice, by programs that differ in noise, crop and lens."""
    shoot = Shoot(tmp_path_factory.mktemp("shoot"))
    for number, name in enumerate(NAMES):
        photo = scene(60 + number)
        shoot.add_raw(name, develop(photo, noise=0.006, seed=number))
        shoot.add_export(
            UNTOUCHED,
            name,
            develop(photo, film_look, shift=(1.5, -1), bend=0.001, noise=0.006, seed=90 + number),
        )
        if name in ("P2", "P5"):
            shoot.add_export("Warm", name, develop(photo, warm, shift=(1.5, -1), bend=0.001))
    return shoot


@pytest.fixture(scope="module")
def fitted(shoot: Shoot, tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("luts")
    assert main(["lut", "fit", *folders(shoot), "--out", str(out)]) == 0
    (cube,) = out.glob("*.cube")
    return cube


@pytest.fixture(autouse=True)
def no_dataset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_PHOTOS_ROOT, raising=False)


def folders(shoot: Shoot) -> list[str]:
    return [str(shoot.raws), str(shoot.renders), str(shoot.exports)]


def test_a_fit_and_a_report_from_folders_to_a_verdict(
    shoot: Shoot, fitted: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = {path: path.read_bytes() for path in shoot.exports.rglob("*.tif")}
    write_cube(tmp_path / "Warm.cube", Lut(Lut.identity(17).table * WARM))
    out = tmp_path / "deep" / "report.json"
    options = ["--match", str(fitted), "--presets", str(tmp_path), "--out", str(out)]

    assert main(["lut", "report", *folders(shoot), *options]) == 0

    match = read_matching(fitted)
    assert fitted.name == f"ACME-One.{RECIPE.identity}.cube"
    assert {each.name for each in match.held_out} == {"P2", "P5"}
    assert {each.name for each in match.fitted} == {"P1", "P3", "P4"}
    said = capsys.readouterr().out
    assert "No preset, the matching LUT alone: passes" in said
    assert "Warm: passes" in said
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["pass_mark"] == {"median": 2.0, "p95": 5.0}
    assert report["camera"] == {"make": "ACME", "model": "One"}
    assert (report["recipe"], report["engine_version"]) == (
        RECIPE.identity,
        RECIPE.engine_version,
    )
    assert [preset["preset"] for preset in report["presets"]] == [None, "Warm"]
    photo = report["presets"][1]["photos"][0]
    assert photo["score"]["median"] < photo["without_matching"]["median"]
    assert set(photo["worst_spot"]) == {"across", "down", "side", "mean"}
    assert photo["covered"] > 0.8
    assert {path: path.read_bytes() for path in shoot.exports.rglob("*.tif")} == before


def test_a_lut_already_there_is_kept_unless_told(
    shoot: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    there = tmp_path / f"ACME-One.{RECIPE.identity}.cube"
    there.write_text("mine")

    assert main(["lut", "fit", *folders(shoot), "--out", str(tmp_path)]) == 1

    assert "--replace" in capsys.readouterr().err
    assert there.read_text() == "mine"
    assert not record_path(there).exists()


def test_a_pair_that_cannot_be_used_is_named_and_the_rest_still_fit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shoot = Shoot(tmp_path)
    shas = {}
    for number in range(4):
        name, photo = f"P{number}", scene(70 + number)
        shas[name] = shoot.add_raw(name, develop(photo))
        shoot.add_export(UNTOUCHED, name, develop(photo, film_look))
    wrong = max(shas, key=lambda name: shas[name])
    shoot.add_export(UNTOUCHED, wrong, develop(scene(99), film_look))

    assert main(["lut", "fit", *folders(shoot), "--out", str(tmp_path / "luts")]) == 1

    said = capsys.readouterr()
    assert f"left out of the fit: {wrong}" in said.err
    (cube,) = (tmp_path / "luts").glob("*.cube")
    assert wrong not in {each.name for each in read_matching(cube).fitted}


@pytest.mark.parametrize("name", ["report.txt", "folder.json"])
def test_a_report_needs_a_name_for_a_json_file(
    shoot: Shoot, tmp_path: Path, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "folder.json").mkdir()
    options = ["--match", str(tmp_path / "none.cube"), "--out", str(tmp_path / name)]

    assert main(["lut", "report", *folders(shoot), *options]) == 1

    assert "name of a .json file" in capsys.readouterr().err


def test_a_report_on_photos_it_cannot_judge_exits_1(
    shoot: Shoot, fitted: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "report.json"

    assert main(["lut", "report", *folders(shoot), "--match", str(fitted), "--out", str(out)]) == 1

    assert "not judged: Warm" in capsys.readouterr().err
    assert json.loads(out.read_text())["presets"][0]["verdict"] == "passes"
