"""``image-roll lut fit``: from three folders to a LUT and a verdict for every preset."""

from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from numpy.typing import NDArray

from image_roll.cli import main
from image_roll.config import ENV_PHOTOS_ROOT
from image_roll.lut import cli
from image_roll.lut import folder as folder_module
from image_roll.lut.exports import Exports, read_all_exports
from image_roll.lut.folder import judge_folder
from image_roll.lut.matching import CHART_NAME, UNTOUCHED, read_fitted, record_path
from image_roll.lut.own_change import Change
from image_roll.render.recipe import RECIPE
from tests.lut.colours import film_look
from tests.lut.scenes import RULE, Floats, Shoot, develop, scene, write_tiff
from tests.presets.support import tree

NAMES = ("P1", "P2", "P3", "P4", "P5", "P6")
#: What the preset does to red, green and blue, after the editor's own look.
WARM = np.array([1.1, 1.0, 0.85])


def warm(colours: NDArray[np.floating]) -> Floats:
    result: Floats = np.clip(film_look(colours) * WARM, 0, 1)
    return result


def cube_of(preset: str) -> str:
    return f"{preset}.ACME-One.{RECIPE.identity}.cube"


@pytest.fixture(scope="module")
def shoot(tmp_path_factory: pytest.TempPathFactory) -> Shoot:
    """Six photos, developed twice, by programs that differ in noise, crop and lens."""
    shoot = Shoot(tmp_path_factory.mktemp("shoot"))
    for number, name in enumerate(NAMES):
        photo = scene(60 + number)
        shoot.add_raw(name, develop(photo, noise=0.006, seed=number))
        for folder, look in ((UNTOUCHED, film_look), ("Warm", warm)):
            pixels = develop(
                photo, look, shift=(1.5, -1), bend=0.001, noise=0.006, seed=90 + number
            )
            shoot.add_export(folder, name, pixels)
    shoot.add_chart(UNTOUCHED)
    shoot.add_chart("Warm", lambda colours: colours * WARM)
    return shoot


@pytest.fixture(autouse=True)
def on_any_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    """None of this needs the dataset. The tables are small, which is quicker."""
    monkeypatch.delenv(ENV_PHOTOS_ROOT, raising=False)
    monkeypatch.setattr(cli, "judge_folder", partial(judge_folder, nodes=9))


@pytest.fixture
def mine(shoot: Shoot, tmp_path: Path) -> Shoot:
    """A copy that a test may change."""
    root = tmp_path / "mine"
    shutil.copytree(shoot.raws.parent, root)
    copy = Shoot.__new__(Shoot)
    copy.raws, copy.renders, copy.exports = root / "raws", root / "renders", root / "exports"
    copy._taken = dict(shoot._taken)
    return copy


def fit(shoot: Shoot, out: Path, *options: str) -> int:
    folders = [str(shoot.raws), str(shoot.renders), str(shoot.exports)]
    return main(["lut", "fit", *folders, "--out", str(out), *options])


def verdicts(out: Path) -> dict[str | None, dict[str, Any]]:
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    return {preset["preset"]: preset for preset in report["presets"]}


def test_every_folder_gets_a_lut_and_a_verdict_in_one_go(
    shoot: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: Any
) -> None:
    monkeypatch.setattr(cli, "judge_folder", judge_folder)  # At the size that is for use.
    before = tree(shoot.raws.parent)
    out = tmp_path / "deep" / "luts"

    assert fit(shoot, out) == 0

    assert tree(shoot.raws.parent) == before
    names = {cube_of(UNTOUCHED), cube_of("Warm")}
    assert {path.name for path in out.iterdir()} == {
        "report.json",
        *names,
        *(f"{name}.json" for name in names),
    }
    kept = read_fitted(out / cube_of("Warm"))
    assert (kept.preset, kept.lut.size, kept.lut.title) == ("Warm", 64, "Warm")
    assert sorted(each.name for group in kept.groups for each in group) == sorted(NAMES)
    assert read_fitted(out / cube_of(UNTOUCHED)).preset is None

    said = capsys.readouterr().out
    assert "No preset: passes. 0 of 6 photos do not pass, and 1 may." in said
    assert "Warm: passes. 0 of 6 photos do not pass, and 1 may." in said
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["format"] == 3
    assert report["limits"] == {
        "typical": 3.0,
        "worst": 8.0,
        "badly": {"typical": 6.0, "worst": 16.0},
        "one_in": 5,
    }
    assert report["camera"] == {"make": "ACME", "model": "One"}
    assert (report["recipe"], report["engine_version"]) == (
        RECIPE.identity,
        RECIPE.engine_version,
    )
    assert sorted(name for group in report["groups"] for name in group) == sorted(NAMES)
    assert report["not_judged"] == []
    judged = verdicts(out)["Warm"]
    assert (judged["verdict"], judged["count"], judged["not_passing"], judged["may_fail"]) == (
        "passes",
        6,
        0,
        1,
    )
    photo = judged["photos"][0]
    assert photo["score"]["median"] < photo["chart_alone"]["median"]
    assert photo["badly"] is False
    assert set(photo["worst_spot"]) == {"across", "down", "side", "mean"}
    assert photo["change"] == {"stops": 0.0, "contrast": 1.0}, "six photos are too few for a rule"


def test_each_photos_own_change_is_in_the_record_the_report_and_the_output(
    shoot: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: Any
) -> None:
    monkeypatch.setattr(folder_module, "FEWEST_SCENES", 4)
    monkeypatch.setattr(folder_module, "learn_rule", lambda lessons, fit: RULE)
    out = tmp_path / "luts"

    assert fit(shoot, out) == 0

    assert read_fitted(out / cube_of("Warm")).rule == RULE
    changes = {each["name"]: each["change"] for each in verdicts(out)["Warm"]["photos"]}
    assert set(changes) == set(NAMES)
    assert len({tuple(change.values()) for change in changes.values()}) > 1
    said = capsys.readouterr().out
    change = Change(**changes["P1"])
    assert f"Its own change first: {change}." in said
    assert "holds only a part of the preset" in said
    assert "its own exposure" not in said, "that is said where there is no rule"


def test_a_folder_without_a_rule_says_so_once(
    shoot: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert fit(shoot, tmp_path / "luts") == 0

    said = capsys.readouterr().out
    assert said.count("No photo gets its own exposure and contrast before the LUT.") == 2
    assert "That takes 6 scenes in every fit, and here one has 4." in said


def test_what_cannot_be_judged_is_named_and_counts_against_its_preset(
    mine: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """One of six is missing. That is allowed, and the command still says that work is left."""
    (mine.exports / "Warm" / "P2.tif").unlink()

    assert fit(mine, tmp_path / "luts") == 1

    found = verdicts(tmp_path / "luts")["Warm"]
    assert (found["verdict"], found["not_passing"], found["may_fail"]) == ("passes", 1, 1)
    assert [each["name"] for each in found["unjudged"]] == ["P2"]
    assert "P2: not judged. P2 was not exported with this preset." in capsys.readouterr().out
    assert (tmp_path / "luts" / cube_of("Warm")).is_file()

    mine.add_export("Warm", "P5", develop(scene(99), warm))
    assert fit(mine, tmp_path / "luts", "--replace") == 1
    found = verdicts(tmp_path / "luts")["Warm"]
    assert found["verdict"] is None, "four scenes are too few, so nothing of it was judged"
    assert not (tmp_path / "luts" / cube_of("Warm")).exists(), "the old LUT is of other files"
    assert not record_path(tmp_path / "luts" / cube_of("Warm")).exists()


def test_a_preset_that_fails_is_a_result(mine: Shoot, tmp_path: Path, capsys: Any) -> None:
    def dark(colours: NDArray[np.floating]) -> Floats:
        return film_look(np.asarray(colours) * 0.5)

    mine.add_export("Warm", "P3", develop(scene(62), dark))

    assert fit(mine, tmp_path / "luts") == 0

    found = verdicts(tmp_path / "luts")["Warm"]
    assert (found["verdict"], found["not_passing"], found["may_fail"]) == ("fails", 1, 1)
    assert [photo["name"] for photo in found["photos"] if photo["badly"]] == ["P3"]
    assert "P3: fails badly" in capsys.readouterr().out


def test_a_chart_that_cannot_be_used_leaves_its_preset_without_a_verdict(
    mine: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (mine.exports / "Warm" / CHART_NAME).unlink()

    assert fit(mine, tmp_path / "luts") == 1

    found = verdicts(tmp_path / "luts")
    assert (found["Warm"]["verdict"], found[None]["verdict"]) == (None, "passes")
    said = capsys.readouterr().out
    assert "Warm: not judged. 6 of 6 photos do not pass, and 1 may." in said
    assert "The chart was not exported with this preset." in said


def test_a_changed_untouched_chart_needs_a_decision_for_the_presets_alone(
    mine: Shoot, tmp_path: Path
) -> None:
    def lighter(colours: NDArray[np.floating]) -> Floats:
        return np.asarray(colours, dtype=np.float64) ** 0.9

    mine.add_chart(UNTOUCHED, lighter)
    mine.add_chart("Warm", lambda colours: lighter(colours) * WARM)

    assert fit(mine, tmp_path / "luts") == 1
    found = verdicts(tmp_path / "luts")
    assert (found["Warm"]["verdict"], found[None]["verdict"]) == (None, "passes")
    assert "--correct" in found["Warm"]["unjudged"][0]["reason"]

    assert fit(mine, tmp_path / "corrected", "--correct") == 0
    found = verdicts(tmp_path / "corrected")
    assert found["Warm"]["verdict"] == "passes"
    assert "taken out of" in found["Warm"]["remarks"][0]
    assert found[None]["remarks"] == []


def test_a_file_that_is_no_photos_export_is_named(
    mine: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = mine.exports / "Warm"
    (folder / "P2.tif").rename(folder / "P2-Edit.tif")
    write_tiff(mine.exports / "P4.tif", develop(scene(9)))

    assert fit(mine, tmp_path / "luts") == 1

    unjudged = {
        each["name"]: each["reason"] for each in verdicts(tmp_path / "luts")["Warm"]["unjudged"]
    }
    assert unjudged["P2-Edit.tif"] == "No RAW file has its name."
    assert "was not exported" in unjudged["P2"]
    assert "P4.tif: it is in no preset's folder" in capsys.readouterr().err


#: A folder named with the byte 0xFF, as Python reads it. Linux allows such a name.
NO_TEXT = "Bad\udcff"


def test_a_folder_name_that_is_no_text_stops_nothing(
    mine: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: Any
) -> None:
    """macOS refuses such a file name, so there the name is put on what was read, and the LUT is
    not written. ``capsys`` encodes strictly, as a UTF-8 terminal does."""
    write_tiff(mine.exports / "P4.tif", develop(scene(9)))
    (mine.exports / "Warm" / "P2.tif").unlink()
    try:
        (mine.exports / "Warm").rename(mine.exports / NO_TEXT)
    except OSError:

        def renamed(exports: Path, photos: Sequence[str]) -> list[Exports]:
            found = read_all_exports(exports, photos)
            for each in found:
                each.name = each.name and NO_TEXT
            return found

        monkeypatch.setattr(cli, "read_all_exports", renamed)
        monkeypatch.setattr(cli, "write_fitted", lambda path, fitted: None)
    monkeypatch.setattr(cli, "find_strays", lambda folder, names: [folder / f"{NO_TEXT}.tif"])

    assert fit(mine, tmp_path / "luts") == 1

    said = capsys.readouterr()
    assert "\nBad\ufffd\n" in said.out
    assert "Bad\ufffd: passes. 1 of 6 photos do not pass, and 1 may." in said.out
    assert f"{cube_of('Bad\ufffd')}, from 5 photos." in said.out
    assert "Bad\ufffd.tif: it is in no preset's folder." in said.err
    # The report keeps the name itself, as JSON can.
    assert verdicts(tmp_path / "luts")[NO_TEXT]["verdict"] == "passes"


def test_files_already_there_are_kept_unless_told(
    shoot: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in (cube_of("Warm"), "report.json"):
        out = tmp_path / name.split(".")[0]
        out.mkdir()
        (out / name).write_text("mine")

        assert fit(shoot, out) == 1

        assert "--replace" in capsys.readouterr().err
        assert [path.name for path in out.iterdir()] == [name]
        assert (out / name).read_text() == "mine"


def test_nothing_is_written_into_a_folder_that_is_only_read(
    shoot: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    link = tmp_path / "link"
    link.symlink_to(shoot.exports)
    before = sorted(shoot.raws.parent.rglob("*"))

    for out in (shoot.raws, shoot.renders / "new", link, link / UNTOUCHED):
        assert fit(shoot, out) == 1
        assert "only reads" in capsys.readouterr().err

    assert sorted(shoot.raws.parent.rglob("*")) == before


def test_too_few_scenes_stop_it_before_anything_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shoot = Shoot(tmp_path)
    small = np.zeros((4, 6, 3), dtype=np.uint16)
    for number in range(8):
        shoot.add_raw(f"P{number}", small, taken=f"2026:12:01 {number // 2 + 9:02}:00:00")
    (shoot.exports / UNTOUCHED).mkdir(parents=True)

    assert fit(shoot, tmp_path / "luts") == 1

    said = capsys.readouterr().err
    assert "show 4 scenes, and at least 5 are needed" in said
    assert "Each of 5 groups of photos is judged by a LUT fitted to the others" in said
    assert not (tmp_path / "luts").exists()


def test_exports_that_are_no_folder_are_refused(
    shoot: Shoot, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folders = [str(shoot.raws), str(shoot.renders), str(tmp_path / "none")]

    assert main(["lut", "fit", *folders, "--out", str(tmp_path / "luts")]) == 1

    assert "is not a folder" in capsys.readouterr().err


@pytest.mark.parametrize("gone", ["convert", "report"])
def test_the_commands_of_the_first_attempt_are_gone(gone: str) -> None:
    with pytest.raises(SystemExit):
        main(["lut", gone, "somewhere"])
