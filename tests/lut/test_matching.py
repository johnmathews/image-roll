"""What a matching LUT holds for, which photos it may see, and how pairs are found."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from image_roll.lut.cube import Lut, write_cube
from image_roll.lut.errors import MatchError, PairError
from image_roll.lut.fit import NODES, Coverage
from image_roll.lut.matching import (
    UNTOUCHED,
    Camera,
    MatchingLut,
    Photo,
    Render,
    Seen,
    check_same_photo,
    choose_held_out,
    find_exports,
    find_photos,
    find_strays,
    fit_matching,
    near_in_time,
    preset_folders,
    read_matching,
    read_render,
    record_path,
    untouched_folder,
    write_matching,
)
from image_roll.render.recipe import RECIPE
from tests.lut.colours import film_look
from tests.lut.scenes import Shoot, develop, scene, write_tiff

SMALL = np.zeros((4, 6, 3), dtype=np.uint16)
OTHER_RECIPE = "darktable-5.8.0-0123456789abcdef"
NOON = datetime(2026, 12, 1, 12)


def photo(name: str, sha256: str) -> Photo:
    path = Path(f"{sha256}.{RECIPE.identity}.tif")
    render = Render(path, sha256, RECIPE.identity, "5.8.0", Camera("ACME", "One"), NOON)
    return Photo(name, render)


def match_for(model: str = "One", recipe: str = RECIPE.identity) -> MatchingLut:
    cells = np.zeros((NODES - 1,) * 3, dtype=np.bool_)
    cells[3, 4, 5] = True
    return MatchingLut(
        Lut.identity(5),
        Camera("ACME", model),
        recipe,
        "5.8.0",
        (Seen("A", "a" * 64, NOON, 1.25),),
        (Seen("B", "b" * 64, None, with_preset=True),),
        Coverage(cells),
    )


# --- which photos the fit may see ----------------------------------------------------------


def test_a_third_is_held_out_by_checksum_whatever_the_names_and_the_order() -> None:
    photos = [photo(f"P{number}", f"{(number * 7) % 15:064x}") for number in range(15)]

    held = choose_held_out(photos, [])

    assert sorted(int(each.render.sha256, 16) for each in held) == [0, 1, 2, 3, 4]
    assert choose_held_out(photos[::-1], []) == held


def test_photos_exported_with_a_preset_are_held_out_first() -> None:
    photos = [photo(f"P{number}", f"{number:064x}") for number in range(9)]

    assert [each.name for each in choose_held_out(photos, ["P7", "P8"])] == ["P7", "P8", "P0"]
    many = choose_held_out(photos, [f"P{number}" for number in range(3, 9)])
    assert [each.name for each in many] == [f"P{number}" for number in range(3, 9)]


@pytest.mark.parametrize("count", [3, 4, 10, 15, 20])
def test_at_least_a_third_is_held_out(count: int) -> None:
    photos = [photo(f"P{number}", f"{number:064x}") for number in range(count)]

    assert len(choose_held_out(photos, [])) == math.ceil(count / 3)


def test_the_fit_does_not_even_open_a_photo_it_holds_out(tmp_path: Path) -> None:
    """The exports of the photos held out are ruined, and the fit does not notice."""
    shoot = Shoot(tmp_path)
    shas = {}
    for number in range(3):
        name, colours = f"P{number}", scene(number)
        shas[name] = shoot.add_raw(name, develop(colours))
        shoot.add_export(UNTOUCHED, name, develop(colours, film_look))
    first = min(shas, key=lambda name: shas[name])
    (shoot.exports / UNTOUCHED / f"{first}.tif").write_bytes(b"ruined")

    fitted = fit_matching(find_photos(shoot.raws, shoot.renders, RECIPE.identity), shoot.exports)

    assert [each.name for each in fitted.match.held_out] == [first]
    assert sorted(each.name for each in fitted.match.fitted) == sorted(set(shas) - {first})
    assert not fitted.refused


# --- what a LUT holds for ------------------------------------------------------------------


def test_a_matching_lut_is_read_back_with_all_it_holds_for(tmp_path: Path) -> None:
    match = match_for()

    path = write_matching(tmp_path, match)
    again = read_matching(path)

    assert path.name == f"ACME-One.{RECIPE.identity}.cube"
    assert (again.camera, again.recipe, again.engine_version) == (
        match.camera,
        match.recipe,
        match.engine_version,
    )
    assert (again.fitted, again.held_out) == (match.fitted, match.held_out)
    np.testing.assert_array_equal(again.lut.table, match.lut.table)
    np.testing.assert_array_equal(again.coverage.cells, match.coverage.cells)


def test_another_camera_or_recipe_is_refused(tmp_path: Path) -> None:
    render = read_render(write_tiff(tmp_path / f"{'a' * 64}.{RECIPE.identity}.tif", SMALL))

    match_for().check(render)
    with pytest.raises(MatchError, match="is from a ACME One, and this matching LUT is for a"):
        match_for(model="Two").check(render)
    with pytest.raises(MatchError, match="rendered by the recipe"):
        match_for(recipe=OTHER_RECIPE).check(render)


def without_record(cube: Path) -> None:
    record_path(cube).unlink()


def another_cube(cube: Path) -> None:
    write_cube(cube, Lut.identity(4))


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
        (cut_short, "is damaged"),
        (without_camera, "is damaged"),
    ],
)
def test_a_lut_without_its_own_record_is_refused(
    tmp_path: Path, damage: Callable[[Path], None], words: str
) -> None:
    path = write_matching(tmp_path, match_for())
    damage(path)

    with pytest.raises(MatchError, match=words):
        read_matching(path)


# --- finding the pairs ---------------------------------------------------------------------


def test_a_render_is_found_by_the_checksum_of_its_raw_file(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    sha256 = shoot.add_raw("P1", SMALL)
    (shoot.raws / "notes.txt").write_text("not a photo")

    (found,) = find_photos(shoot.raws, shoot.renders, RECIPE.identity)

    assert (found.name, found.render.sha256) == ("P1", sha256)
    assert found.render.camera == Camera("ACME", "One")
    assert found.render.engine_version == RECIPE.engine_version
    assert found.render.taken == datetime(2026, 12, 1, 10)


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
        "P9.TIFF",
        "image-roll-chart.tif",
        "Thumbs.db",
        "._P1.tif",
    ):
        (tmp_path / name).touch()
    (tmp_path / "folder.tif").mkdir()

    found = find_strays(tmp_path, ["P1", "P2"])

    assert [path.name for path in found] == ["P2-Edit.tif", "P2.jpg", "P9.TIFF"]


def test_the_folder_with_no_preset_is_known_in_any_letter_case(tmp_path: Path) -> None:
    (tmp_path / "No-Preset").mkdir()
    (tmp_path / "Warm").mkdir()

    assert untouched_folder(tmp_path) == tmp_path / "No-Preset"
    assert preset_folders(tmp_path) == [tmp_path / "Warm"]


def test_a_fit_names_the_files_it_could_not_place(tmp_path: Path) -> None:
    """A preset's export that was renamed leaves its photo in the fit, so it has to be said."""
    shoot = Shoot(tmp_path)
    for number in range(3):
        name, colours = f"P{number}", scene(number)
        shoot.add_raw(name, develop(colours))
        shoot.add_export(UNTOUCHED, name, develop(colours, film_look))
    shoot.add_export(UNTOUCHED, "P7", SMALL)
    shoot.add_export("Warm", "P0", SMALL)
    shoot.add_export("Warm", "P1-Edit", SMALL)
    write_tiff(shoot.exports / "P2.tif", SMALL)

    fitted = fit_matching(find_photos(shoot.raws, shoot.renders, RECIPE.identity), shoot.exports)

    assert [each.name for each in fitted.match.held_out if each.with_preset] == ["P0"]
    assert any("P7.tif" in note for note in fitted.notes)
    assert ["P2.tif" in each for each in fitted.problems] == [True, False]
    assert ["P1-Edit.tif" in each for each in fitted.problems] == [False, True]


def test_a_photo_that_does_not_agree_with_the_others_is_named(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    shas = {}
    for number in range(6):
        name, colours = f"P{number}", scene(number)
        shas[name] = shoot.add_raw(name, develop(colours))
        shoot.add_export(UNTOUCHED, name, develop(colours, film_look))
    odd = max(shas, key=lambda name: shas[name])
    dark = develop(scene(int(odd[1:])), lambda colours: film_look(np.asarray(colours) * 0.6))
    shoot.add_export(UNTOUCHED, odd, dark)

    fitted = fit_matching(find_photos(shoot.raws, shoot.renders, RECIPE.identity), shoot.exports)

    assert [note.split()[0] for note in fitted.notes] == [odd]
    assert "does not agree with the other photos" in fitted.notes[0]


def test_a_fit_leaves_out_an_export_of_another_photo_by_its_exif(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    shas = {}
    for number in range(3):
        name, colours = f"P{number}", scene(number)
        shas[name] = shoot.add_raw(name, develop(colours))
        shoot.add_export(UNTOUCHED, name, develop(colours, film_look))
    wrong = max(shas, key=lambda name: shas[name])
    pixels = develop(scene(int(wrong[1:])), film_look)
    shoot.add_export(UNTOUCHED, wrong, pixels, taken="2026:12:01 10:00:01")

    fitted = fit_matching(find_photos(shoot.raws, shoot.renders, RECIPE.identity), shoot.exports)

    assert ["two photos" in str(error) for error in fitted.refused] == [True]
    assert wrong not in {each.name for each in fitted.match.fitted}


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
    with pytest.raises(PairError, match="two photos"):
        check_same_photo(ours, write_tiff(tmp_path / "later.tif", SMALL))
    with pytest.raises(PairError, match="ACME Two"):
        check_same_photo(ours, write_tiff(tmp_path / "other.tif", SMALL, model="Two"))


def test_photos_of_two_cameras_are_not_fitted_together(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    shoot.add_raw("P1", SMALL)
    shoot.add_raw("P2", SMALL, model="Two")

    with pytest.raises(MatchError, match="holds for one camera"):
        fit_matching(find_photos(shoot.raws, shoot.renders, RECIPE.identity), shoot.exports)


def test_missing_exports_and_too_few_photos_stop_the_fit(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    for name in ("P1", "P2"):
        shoot.add_raw(name, SMALL)
    shoot.add_export(UNTOUCHED, "P1", SMALL)
    photos = find_photos(shoot.raws, shoot.renders, RECIPE.identity)

    with pytest.raises(MatchError, match="holds no export of P2"):
        fit_matching(photos, shoot.exports)
    shoot.add_export(UNTOUCHED, "P2", SMALL)
    with pytest.raises(MatchError, match="too few"):
        fit_matching(photos, shoot.exports)


def test_a_fit_needs_a_photo_without_a_preset(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    for name in ("P1", "P2", "P3"):
        shoot.add_raw(name, SMALL)
        shoot.add_export(UNTOUCHED, name, SMALL)
        shoot.add_export("Warm", name, SMALL)

    with pytest.raises(MatchError, match="none is left"):
        fit_matching(find_photos(shoot.raws, shoot.renders, RECIPE.identity), shoot.exports)


def test_a_fit_with_no_usable_pair_says_why(tmp_path: Path) -> None:
    shoot = Shoot(tmp_path)
    plain = np.full((800, 1200, 3), 30000, dtype=np.uint16)
    for name in ("P1", "P2", "P3"):
        shoot.add_raw(name, plain)
        shoot.add_export(UNTOUCHED, name, plain)

    with pytest.raises(MatchError, match="too little detail"):
        fit_matching(find_photos(shoot.raws, shoot.renders, RECIPE.identity), shoot.exports)


def test_photos_of_one_scene_are_told_by_their_time() -> None:
    first = Seen("A", "a", NOON)
    others = [Seen("B", "b", None), Seen("C", "c", NOON + timedelta(minutes=4))]

    assert near_in_time(first, others, timedelta(minutes=5)) == others[1]
    assert near_in_time(first, others, timedelta(minutes=3)) is None
