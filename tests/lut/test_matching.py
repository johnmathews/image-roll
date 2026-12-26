"""What a fitted LUT holds for, and how the photos, renders and exports are found."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from image_roll.lut.cube import Lut, write_cube
from image_roll.lut.errors import LutError, MatchError, PairError
from image_roll.lut.fit import NODES, Coverage
from image_roll.lut.matching import (
    Camera,
    FittedLut,
    Photo,
    Render,
    Seen,
    check_same_photo,
    find_exports,
    find_photos,
    find_strays,
    lut_name,
    one_kind,
    preset_folders,
    read_fitted,
    read_render,
    record_path,
    untouched_folder,
    write_fitted,
)
from image_roll.lut.own_change import Rule
from image_roll.render.recipe import RECIPE
from tests.lut.scenes import RULE, Shoot, write_tiff

SMALL = np.zeros((4, 6, 3), dtype=np.uint16)
OTHER_RECIPE = "darktable-5.8.0-0123456789abcdef"
NOON = datetime(2026, 12, 1, 12)


def photo(name: str, sha256: str) -> Photo:
    path = Path(f"{sha256}.{RECIPE.identity}.tif")
    render = Render(path, sha256, RECIPE.identity, "5.8.0", Camera("ACME", "One"), NOON)
    return Photo(name, render)


def fitted_for(
    model: str = "One", recipe: str = RECIPE.identity, rule: Rule | None = RULE
) -> FittedLut:
    cells = np.zeros((NODES - 1,) * 3, dtype=np.bool_)
    cells[3, 4, 5] = True
    return FittedLut(
        "Wärm",
        Lut.identity(5),
        Camera("ACME", model),
        recipe,
        "5.8.0",
        ((Seen("A", "a" * 64, NOON), Seen("C", "c" * 64, NOON)), (Seen("B", "b" * 64, None),)),
        ("D",),
        Coverage(cells),
        ("Something to know.",),
        rule,
    )


# --- what a LUT holds for ------------------------------------------------------------------


@pytest.mark.parametrize("rule", [RULE, None])
def test_a_lut_is_read_back_with_all_it_holds_for(tmp_path: Path, rule: Rule | None) -> None:
    fitted = fitted_for(rule=rule)

    write_fitted(tmp_path / "a.cube", fitted)
    again = read_fitted(tmp_path / "a.cube")

    for each in ("preset", "camera", "recipe", "engine_version", "groups", "left_out", "remarks"):
        assert getattr(again, each) == getattr(fitted, each), each
    assert again.rule == rule
    np.testing.assert_array_equal(again.lut.table, fitted.lut.table)
    np.testing.assert_array_equal(again.coverage.cells, fitted.coverage.cells)


def test_a_cube_file_says_when_it_is_not_the_whole_preset(tmp_path: Path) -> None:
    """Another program reads the table alone, and whoever opens the file should know."""
    for name, rule in (("with", RULE), ("without", None)):
        write_fitted(tmp_path / f"{name}.cube", fitted_for(rule=rule))

    said, plain = ((tmp_path / f"{name}.cube").read_text() for name in ("with", "without"))
    remarks = [line for line in said.splitlines() if line.startswith("#")]
    assert "not the whole preset" in " ".join(remarks)
    assert "with.cube.json" in " ".join(remarks)
    assert "#" not in plain


def test_a_luts_name_tells_its_preset_camera_and_recipe() -> None:
    render = photo("P1", "a" * 64).render

    assert lut_name("Warm film", render) == f"Warm film.ACME-One.{RECIPE.identity}.cube"
    assert lut_name(None, render) == f"no-preset.ACME-One.{RECIPE.identity}.cube"


def test_another_camera_or_recipe_is_refused(tmp_path: Path) -> None:
    render = read_render(write_tiff(tmp_path / f"{'a' * 64}.{RECIPE.identity}.tif", SMALL))

    fitted_for().check(render)
    with pytest.raises(MatchError, match="is from a ACME One, and this LUT is for a"):
        fitted_for(model="Two").check(render)
    with pytest.raises(MatchError, match="rendered by the recipe"):
        fitted_for(recipe=OTHER_RECIPE).check(render)


def without_record(cube: Path) -> None:
    record_path(cube).unlink()


def another_cube(cube: Path) -> None:
    write_cube(cube, Lut.identity(4))


def of_the_first_attempt(cube: Path) -> None:
    """Format 1 held one LUT for the camera, which a preset's own came after."""
    record = json.loads(record_path(cube).read_text())
    record_path(cube).write_text(json.dumps({**record, "format": 1}))


def of_a_lut_alone(cube: Path) -> None:
    """Format 2 knew of no change before the LUT."""
    record = json.loads(record_path(cube).read_text())
    del record["own_change"]
    record_path(cube).write_text(json.dumps({**record, "format": 2}))


def without_its_rule(cube: Path) -> None:
    """No rule and a rule that was lost are two things."""
    record = json.loads(record_path(cube).read_text())
    del record["own_change"]
    record_path(cube).write_text(json.dumps(record))


def with_half_a_rule(cube: Path) -> None:
    record = json.loads(record_path(cube).read_text())
    del record["own_change"]["spread"]
    record_path(cube).write_text(json.dumps(record))


def cut_short(cube: Path) -> None:
    record_path(cube).write_text(record_path(cube).read_text()[:200])


def without_camera(cube: Path) -> None:
    record = json.loads(record_path(cube).read_text())
    del record["camera"]
    record_path(cube).write_text(json.dumps(record))


@pytest.mark.parametrize(
    ("damage", "words"),
    [
        (without_record, "cannot be read"),
        (another_cube, "written for another file"),
        (of_the_first_attempt, "by another version of image-roll"),
        (of_a_lut_alone, "by another version of image-roll"),
        (without_its_rule, "does not say how each photo is changed before the LUT"),
        (with_half_a_rule, "is damaged"),
        (cut_short, "is damaged"),
        (without_camera, "is damaged"),
    ],
)
def test_a_lut_without_its_own_record_is_refused(
    tmp_path: Path, damage: Callable[[Path], None], words: str
) -> None:
    path = tmp_path / "a.cube"
    write_fitted(path, fitted_for())
    damage(path)

    with pytest.raises(MatchError, match=words):
        read_fitted(path)


@pytest.mark.parametrize("before", [True, False])
def test_a_lut_whose_writing_was_cut_short_is_the_old_the_new_or_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, before: bool
) -> None:
    """Wherever a kill comes, no LUT is left without a record that says what it is for."""
    path = tmp_path / "a.cube"
    steps, stop = 0, 1
    real = {name: getattr(os, name) for name in ("replace", "unlink", "fsync")}

    def counted(name: str) -> Callable[..., Any]:
        def step(*args: Any, **kwargs: Any) -> Any:
            nonlocal steps
            steps += 1
            if steps >= stop:  # Nothing cleans up behind a kill.
                raise KeyboardInterrupt
            return real[name](*args, **kwargs)

        return step

    left: list[str] = []
    while True:
        for each in tmp_path.iterdir():
            each.unlink()
        if before:
            write_fitted(path, fitted_for(model="Old"))
        steps = 0
        with monkeypatch.context() as patch:
            for name in real:
                patch.setattr(os, name, counted(name))
            try:
                write_fitted(path, fitted_for(model="New", rule=None))
                whole = True
            except KeyboardInterrupt:
                whole = False
        if record_path(path).exists():
            named = json.loads(record_path(path).read_text())["camera"]["model"]
            try:
                left.append(f"{read_fitted(path).camera.model}, whole")
            except LutError:
                left.append(f"{named}, damaged")
        else:
            left.append("a LUT alone" if path.exists() else "nothing")
        if whole:
            break
        stop += 1
    assert left[0] == ("Old, whole" if before else "nothing")
    assert left[-1] == "New, whole"
    assert set(left[1:-1]) <= {left[0], left[-1], "New, damaged"}
    assert len(left) > 4
    # The next one that is written whole leaves nothing else beside it.
    assert sorted(each.name for each in tmp_path.iterdir()) == ["a.cube", "a.cube.json"]


# --- finding the pairs ---------------------------------------------------------------------


def test_a_render_is_found_by_the_checksum_of_its_raw_file(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    sha256 = shoot.add_raw("P1", SMALL)
    (shoot.raws / "notes.txt").write_text("not a photo")

    (found,) = find_photos(shoot.raws, shoot.renders, RECIPE.identity)

    assert (found.name, found.render.sha256) == ("P1", sha256)
    assert found.render.camera == Camera("ACME", "One")
    assert found.render.engine_version == RECIPE.engine_version
    assert found.render.taken == datetime(2026, 12, 1)


def test_renders_that_are_missing_or_of_another_recipe_are_named(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    shoot.add_raw("P1", SMALL)
    (shoot.raws / "P2.RAF").write_bytes(b"never rendered")
    with pytest.raises(MatchError, match=r"holds no render of P2\.RAF"):
        find_photos(shoot.raws, shoot.renders, RECIPE.identity)

    shoot.add_raw("P2", SMALL, recipe=OTHER_RECIPE)
    with pytest.raises(MatchError, match=r"renders of P2\.RAF .* another recipe"):
        find_photos(shoot.raws, shoot.renders, RECIPE.identity)


def test_folders_that_do_not_say_which_photo_is_which_are_refused(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    with pytest.raises(MatchError, match="holds no RAW file"):
        find_photos(shoot.raws, tmp_path, RECIPE.identity)
    with pytest.raises(MatchError, match="cannot be read"):
        find_photos(tmp_path / "nowhere", tmp_path, RECIPE.identity)
    shoot.add_raw("P1", SMALL)
    (shoot.raws / "p1.DNG").write_bytes(b"another")
    with pytest.raises(MatchError, match="have one name"):
        find_photos(shoot.raws, shoot.renders, RECIPE.identity)


def test_one_raw_file_under_two_names_is_refused(tmp_path: Path) -> None:
    """One of them could be fitted and the other judged."""
    shoot = Shoot(tmp_path)
    shoot.add_raw("P1", SMALL)
    (shoot.raws / "P1 copy.RAF").write_bytes((shoot.raws / "P1.RAF").read_bytes())

    with pytest.raises(MatchError, match=r"P1 copy\.RAF and P1\.RAF are the same photo"):
        find_photos(shoot.raws, shoot.renders, RECIPE.identity)


def test_the_hidden_files_macos_leaves_are_no_photos(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    shoot.add_raw("P1", SMALL)
    (shoot.raws / "._P1.RAF").write_bytes(b"not a photo")

    found = find_photos(shoot.raws, shoot.renders, RECIPE.identity)

    assert [photo.name for photo in found] == ["P1"]


def test_files_among_the_exports_that_match_no_photo_are_found(tmp_path: Path) -> None:
    for name in (
        "P1.tif",
        "P1.xmp",
        "P2-Edit.tif",
        "P2.jpg",
        "P8.jpg",
        "P8.dng",
        "P9.TIFF",
        "image-roll-chart.tif",
        "image-roll-chart-2.tif",
        "image-roll-chart.jpg",
        "notes.txt",
        "Thumbs.db",
        "._P1.tif",
    ):
        (tmp_path / name).touch()
    (tmp_path / "folder.tif").mkdir()

    found = find_strays(tmp_path, ["P1", "P2"])

    assert [path.name for path in found] == ["P2-Edit.tif", "P2.jpg", "P8.dng", "P8.jpg", "P9.TIFF"]


def test_the_folder_with_no_preset_is_known_in_any_letter_case(tmp_path: Path) -> None:
    (tmp_path / "No-Preset").mkdir()
    (tmp_path / "Warm").mkdir()

    assert untouched_folder(tmp_path) == tmp_path / "No-Preset"
    assert preset_folders(tmp_path) == [tmp_path / "Warm"]


def test_a_render_must_say_its_recipe_and_its_camera(tmp_path: Path) -> None:
    with pytest.raises(MatchError, match="not named as a render"):
        read_render(write_tiff(tmp_path / "P1.tif", SMALL))
    unnamed = write_tiff(tmp_path / f"{'a' * 64}.{RECIPE.identity}.tif", SMALL, make=None)
    with pytest.raises(MatchError, match="does not say which camera"):
        read_render(unnamed)


def test_exports_are_matched_by_name_and_a_second_export_is_pointed_out(tmp_path: Path) -> None:
    for name in ("P1.TIF", "p2.tiff", "P3-4.tif", "image-roll-chart.tif", "P1.jpg"):
        (tmp_path / name).touch()

    found = find_exports(tmp_path, ["P1", "P2", "P3-4"])

    assert {name: path.name for name, path in found.items()} == {
        "P1": "P1.TIF",
        "P2": "p2.tiff",
        "P3-4": "P3-4.tif",
    }
    (tmp_path / "P1-2.tif").touch()
    with pytest.raises(MatchError, match="second export of P1"):
        find_exports(tmp_path, ["P1", "P2", "P3-4"])
    (tmp_path / "P1-2.tif").rename(tmp_path / "P1.tiff")
    with pytest.raises(MatchError, match="both exports of P1"):
        find_exports(tmp_path, ["P1"])


def test_an_export_of_another_photo_is_refused_by_its_exif(tmp_path: Path) -> None:
    ours = photo("P1", "a" * 64)

    check_same_photo(ours, write_tiff(tmp_path / "same.tif", SMALL, taken="2026:12:01 12:00:00"))
    check_same_photo(ours, write_tiff(tmp_path / "silent.tif", SMALL, make=None, taken=None))
    with pytest.raises(PairError, match="two photos") as two:
        check_same_photo(
            ours, write_tiff(tmp_path / "later.tif", SMALL, taken="2026:12:03 09:05:07")
        )
    assert "taken on 3 Dec 2026 at 09:05:07, and the RAW file on 1 Dec 2026 at 12:00:00," in str(
        two.value
    )
    with pytest.raises(PairError, match="ACME Two"):
        check_same_photo(ours, write_tiff(tmp_path / "other.tif", SMALL, model="Two"))


def test_photos_of_two_cameras_are_not_fitted_together(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    shoot.add_raw("P1", SMALL)
    assert one_kind(find_photos(shoot.raws, shoot.renders, RECIPE.identity)) == (
        Camera("ACME", "One"),
        RECIPE.identity,
    )
    shoot.add_raw("P2", SMALL, model="Two")

    with pytest.raises(MatchError, match="holds for one camera"):
        one_kind(find_photos(shoot.raws, shoot.renders, RECIPE.identity))
