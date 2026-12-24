"""``image-roll presets check``: from two folders to verdicts, over and over."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from image_roll.cli import main
from image_roll.config import ENV_DARKTABLE_CLI, ENV_PHOTOS_ROOT, Settings
from image_roll.heavy_work import BusyError, analysis_turn, render_turn
from image_roll.lut.convert import read_exported_chart
from image_roll.lut.cube import write_cube
from image_roll.lut.errors import LutError, MatchError
from image_roll.lut.matching import (
    CHART_NAME,
    UNTOUCHED,
    find_photos,
    fit_matching,
    read_matching,
)
from image_roll.lut.validate import compare_exports, make_report
from image_roll.presets import check as check_module
from image_roll.presets import cli as cli_module
from image_roll.presets import folders as folders_module
from image_roll.presets.check import ChartChange
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.files import matching_folder, results_folder, store_result
from image_roll.presets.record import State, read_check, running_step
from image_roll.render import check as render_check
from image_roll.render.recipe import RECIPE
from image_roll.render.run import AREA, OUTSIDE
from tests.lut.colours import film_look
from tests.lut.scenes import develop, scene
from tests.presets.support import (
    NAMES,
    WITH_PRESET,
    Shoot,
    after,
    content,
    photo,
    preset,
    sha256,
    standard,
    tree,
    warm,
)
from tests.render.stub import StubEngine, make_stub


def test_each_preset_gets_its_verdict_from_its_photos(finished: Shoot) -> None:
    check = read_check(finished.settings)

    assert check is not None
    assert check.finished is not None
    assert check.stopped is None
    assert [(each.name, each.state) for each in check.presets] == [
        (None, State.PASSES),
        ("Green", State.FAILS),
        ("Warm", State.PASSES),
    ]
    for each in check.presets:
        assert tuple(found.name for found in each.photos) == WITH_PRESET
    result = photo(check, "Green", "P2").result
    assert result is not None
    assert result.typical > 2
    assert result.within + result.seen + result.over == pytest.approx(1, abs=0.001)
    assert result.judged == pytest.approx(0.95, abs=0.02)


def test_the_figures_are_those_of_the_report(finished: Shoot, tmp_path: Path) -> None:
    """``image-roll lut report`` judges the same files to the same figures."""
    settings = finished.settings
    (cube,) = matching_folder(settings).glob("*/*.cube")
    photos = find_photos(settings.preset_raws, settings.previews / AREA / OUTSIDE, RECIPE.identity)
    write_cube(tmp_path / "Warm.cube", read_exported_chart(settings.preset_exports / "Warm"))
    write_cube(tmp_path / "Green.cube", read_exported_chart(settings.preset_exports / "Green"))

    report = make_report(read_matching(cube), photos, settings.preset_exports, tmp_path)

    check = read_check(settings)
    assert check is not None
    for judged in report.presets:
        assert preset(check, judged.preset).state.value == judged.verdict
        for each in judged.photos:
            result = photo(check, judged.preset, each.name).result
            assert result is not None
            assert result.typical == pytest.approx(each.score.median, abs=0.051)
            assert result.worst == pytest.approx(each.score.p95, abs=0.051)
            assert result.spot.across == each.worst_spot.across


def test_nothing_of_the_persons_is_changed(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path / "photos")
    settings.ensure_layout()
    shoot = Shoot(settings)
    for number, name in enumerate(NAMES[:3]):
        shoot.photo(name, 60 + number)
    before = tree(settings.presets)

    done = shoot.check()

    assert tree(settings.presets) == before
    assert [each.name for each in done.check.presets] == [None]


def test_a_second_run_does_nothing_again(shoot: Shoot, monkeypatch: pytest.MonkeyPatch) -> None:
    before = tree(results_folder(shoot.settings))
    monkeypatch.setattr(check_module, "fit_matching", _never)
    monkeypatch.setattr(check_module, "compare_exports", _never)

    done = shoot.check()

    assert shoot.rendered == []
    assert preset(done.check, "Warm").state is State.PASSES
    assert tree(results_folder(shoot.settings)) == before


def _never(*args: Any, **options: Any) -> Any:
    raise AssertionError("this was done already")


def test_a_stopped_run_goes_on_where_it_was(shoot: Shoot, monkeypatch: pytest.MonkeyPatch) -> None:
    """The last picture of a photo is half written when the disk goes away."""
    real = store_result
    warm_p2 = _new_export(shoot, "Warm", "P2")
    warm_p5 = _new_export(shoot, "Warm", "P5")
    stored: list[str] = []

    def stops_after_one(settings: Settings, key: str, compared: Any) -> Any:
        if stored:
            raise PresetCheckError("The disk is full.", hint="Free some room.")
        stored.append(compared.report.name)
        return real(settings, key, compared)

    monkeypatch.setattr(check_module, "store_result", stops_after_one)
    with pytest.raises(PresetCheckError):
        shoot.check()

    check = read_check(shoot.settings)
    assert check is not None
    assert check.stopped is not None
    assert check.stopped.message == "The disk is full."
    assert photo(check, "Warm", "P2").state is State.PASSES
    assert photo(check, "Warm", "P5").state is State.WAITING
    assert preset(check, "Warm").state is State.WAITING
    assert preset(check, "Green").state is State.FAILS, "the finished preset still shows"
    assert running_step(shoot.settings) is None

    def only_the_rest(photo: Any, exports: Any, match: Any) -> Any:
        assert [path for path, _ in exports] == [warm_p5]
        return compare(photo, exports, match)

    compare = compare_exports
    monkeypatch.setattr(check_module, "store_result", real)
    monkeypatch.setattr(check_module, "compare_exports", only_the_rest)
    monkeypatch.setattr(check_module, "fit_matching", _never)
    done = shoot.check()

    assert warm_p2.exists()
    assert done.check.stopped is None
    assert preset(done.check, "Warm").state is State.PASSES


def _new_export(shoot: Shoot, folder: str, name: str) -> Path:
    """The same export again, as when the editor wrote it a second time."""
    path = shoot.settings.preset_exports / folder / f"{name}.tif"
    os.utime(path, ns=(1, path.stat().st_mtime_ns + 1))
    return path


def test_a_changed_export_is_judged_again_and_the_old_result_goes_one_run_later(
    shoot: Shoot,
) -> None:
    settings = shoot.settings
    old = read_check(settings)
    assert old is not None
    before = photo(old, "Warm", "P2").result
    assert before is not None
    wrong = develop(scene(61), film_look, shift=(1.5, -1), bend=0.001)
    shoot.settings.preset_exports.joinpath("Warm", "P2.tif").unlink()
    shoot.export("Warm", "P2", wrong)

    done = shoot.check()

    now = photo(done.check, "Warm", "P2")
    assert now.state is State.FAILS
    assert now.result is not None
    assert now.result.key != before.key
    kept = {path.name[:64] for path in results_folder(settings).iterdir()}
    assert before.key in kept, "a page may still show it"

    shoot.check()

    kept = {path.name[:64] for path in results_folder(settings).iterdir()}
    assert kept == done.check.keys


def test_a_changed_export_loses_its_verdict_at_once(shoot: Shoot) -> None:
    """Also when the run stops before it gets there: the verdict was another file's."""
    _new_export(shoot, "Warm", "P2")

    with pytest.raises(AssertionError):
        check_module.check_presets(shoot.settings, render=_never)

    check = read_check(shoot.settings)
    assert check is not None
    assert photo(check, "Warm", "P2").state is State.WAITING
    assert photo(check, "Warm", "P2").result is None
    assert photo(check, "Warm", "P5").state is State.PASSES
    assert preset(check, "Warm").state is State.WAITING


def _change(shoot: Shoot, what: str) -> None:
    """One change to the files the matching LUT is from, or to which photos it may use."""
    settings = shoot.settings
    if what == "an export with no preset":
        _new_export(shoot, UNTOUCHED, "P3")
    elif what == "a photo more":
        shoot.photo("P6", 65)
    elif what == "an export less":
        (settings.preset_exports / UNTOUCHED / "P4.tif").unlink()
    elif what == "a RAW copy":
        raw = settings.preset_raws / "P1.RAF"
        os.utime(raw, ns=(1, raw.stat().st_mtime_ns + 1))
    elif what == "a photo that is held out now":
        shoot.export("Warm", "P3", develop(scene(62), after(warm)))


@pytest.mark.parametrize(
    "what",
    [
        "an export with no preset",
        "a photo more",
        "an export less",
        "a RAW copy",
        "a photo that is held out now",
    ],
)
def test_no_verdict_outlives_the_photos_of_the_matching_lut(shoot: Shoot, what: str) -> None:
    """From the first moment of a run, and also when it ends in the fit."""
    _change(shoot, what)

    with pytest.raises(AssertionError):
        check_module.check_presets(shoot.settings, render=_never)

    check = read_check(shoot.settings)
    assert check is not None
    for each in check.presets:
        assert each.state in (State.WAITING, State.PHOTO_MISSING), each.name
        assert each.unjudged == len(each.photos)


def test_a_fit_that_fails_leaves_no_old_verdict(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    _change(shoot, "an export with no preset")
    monkeypatch.setattr(
        check_module, "fit_matching", Mock(side_effect=MatchError("No fit.", hint="Look."))
    )

    with pytest.raises(LutError, match="No fit"):
        shoot.check()

    check = read_check(shoot.settings)
    assert check is not None
    assert check.stopped is not None
    assert {each.state for each in check.presets} == {State.WAITING}


def test_a_photo_that_gets_a_preset_leaves_the_fit(shoot: Shoot) -> None:
    """It would else be judged on a LUT that was fitted to it."""
    (old,) = matching_folder(shoot.settings).iterdir()
    assert "P3" not in {each.name for each in read_matching(*old.glob("*.cube")).held_out}
    _change(shoot, "a photo that is held out now")

    check = shoot.check().check

    assert photo(check, None, "P3").result is not None
    (new,) = [each for each in matching_folder(shoot.settings).iterdir() if each != old]
    assert "P3" in {each.name for each in read_matching(*new.glob("*.cube")).held_out}


def test_two_presets_with_files_of_one_name_size_and_time_keep_their_own_results(
    shoot: Shoot,
) -> None:
    exports = shoot.settings.preset_exports
    for path in (exports / "Warm").iterdir():
        other = exports / "Green" / path.name
        assert other.stat().st_size == path.stat().st_size
        os.utime(other, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns))

    check = shoot.check().check

    assert preset(check, "Warm").state is State.PASSES
    assert preset(check, "Green").state is State.FAILS


@pytest.mark.parametrize("fault", [None, "a second export"])
def test_a_preset_without_photos_says_why(
    shoot: Shoot, fault: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    exports = shoot.settings.preset_exports
    for name in ("Warm", "Green"):
        for photo_name in WITH_PRESET:
            (exports / name / f"{photo_name}.tif").unlink()
    if fault:
        shoot.export("Warm", "P2", develop(scene(61), warm))
        shoot.export("Warm", "P2-2", develop(scene(61), warm))

    done = shoot.check()

    found = preset(done.check, "Warm")
    assert found.photos == ()
    assert found.state is State.PHOTO_MISSING
    assert found.reason is not None
    assert found.hint
    assert ("second export" if fault else "holds no export of a photo") in found.reason
    assert preset(done.check, None).photos, "a third of the photos is held out all the same"
    assert read_check(shoot.settings) == done.check

    monkeypatch.setattr(cli_module, "check_presets", Mock(return_value=done))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(shoot.settings.photos_root))
    assert main(["presets", "check"]) == 1


def test_a_photo_that_is_missing_or_wrong_is_never_a_pass(shoot: Shoot) -> None:
    exports = shoot.settings.preset_exports
    (exports / "Warm" / "P5.tif").unlink()
    (exports / "Green" / "P2.tif").unlink()
    shoot.export("Green", "P2", develop(scene(99), warm))
    shoot.export("Soft", "P2", develop(scene(61), film_look))
    shoot.export("Soft", "P5", develop(scene(64), film_look))

    check = shoot.check().check

    assert photo(check, "Warm", "P5").state is State.PHOTO_MISSING
    assert preset(check, "Warm").state is State.PHOTO_MISSING
    other = photo(check, "Green", "P2")
    assert other.state is State.NOT_JUDGED
    assert other.reason is not None
    assert "do not show the same photo" in other.reason
    assert preset(check, "Green").state is State.FAILS, "the other photo still fails it"
    assert preset(check, "Soft").state is State.CHART_MISSING


def test_an_export_without_a_raw_copy_is_named_and_stops_a_pass(shoot: Shoot) -> None:
    shoot.export("Warm", "X9", develop(scene(61), warm))

    check = shoot.check().check

    stranger = photo(check, "Warm", "X9")
    assert stranger.state is State.NOT_JUDGED
    assert stranger.reason == "There is no RAW copy named X9."
    assert preset(check, "Warm").state is State.NOT_JUDGED


def test_a_second_export_beside_the_first_keeps_only_its_preset_from_a_verdict(
    shoot: Shoot,
) -> None:
    shoot.export("Warm", "P2-2", develop(scene(61), warm))

    check = shoot.check().check

    assert preset(check, "Warm").state is State.NOT_JUDGED
    assert "second export" in (photo(check, "Warm", "P5").reason or "")
    assert preset(check, "Green").state is State.FAILS


def test_a_raw_copy_that_does_not_render_keeps_its_reason(shoot: Shoot) -> None:
    shoot.fails["P5.RAF"] = "darktable ran out of memory"

    check = shoot.check().check

    for name in (None, "Warm"):
        found = photo(check, name, "P5")
        assert found.state is State.NOT_JUDGED
        assert "ran out of memory" in (found.reason or "")
    assert preset(check, "Warm").state is State.NOT_JUDGED


def test_a_photo_with_no_export_without_a_preset_is_not_judged(shoot: Shoot) -> None:
    (shoot.settings.preset_exports / UNTOUCHED / "P5.tif").unlink()

    check = shoot.check().check

    assert photo(check, None, "P5").state is State.PHOTO_MISSING
    assert photo(check, "Warm", "P5").state is State.NOT_JUDGED
    assert photo(check, "Warm", "P2").state is State.PASSES


def test_a_render_that_is_damaged_inside_is_the_reason(shoot: Shoot) -> None:
    (render,) = (shoot.settings.previews / AREA / OUTSIDE).glob(f"{sha256('P2')}*")
    damaged = bytearray(render.read_bytes())
    middle = len(damaged) // 2
    damaged[middle : middle + 4000] = bytes(4000)
    render.write_bytes(damaged)
    _new_export(shoot, "Warm", "P2")

    check = shoot.check().check

    assert photo(check, "Warm", "P2").state is State.NOT_JUDGED
    assert photo(check, "Warm", "P5").state is State.PASSES


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        (None, State.NOT_JUDGED),
        (ChartChange.CORRECT, State.PASSES),
        # The change is in the LUT once and in the photos not at all.
        (ChartChange.AS_IS, State.FAILS),
    ],
)
def test_a_chart_the_editor_changed_needs_a_decision(
    shoot: Shoot, choice: ChartChange | None, expected: State
) -> None:
    def darker(colours: Any) -> Any:
        return colours**1.3

    for folder, look in ((UNTOUCHED, darker), ("Warm", lambda each: warm(darker(each)))):
        (shoot.settings.preset_exports / folder / "image-roll-chart.tif").unlink()
        shoot.chart(folder, look)

    check = shoot.check(chart_change=choice).check

    assert preset(check, None).state is State.PASSES, "the matching LUT needs no chart"
    assert preset(check, "Warm").state is expected
    if choice is None:
        assert "--correct" in (photo(check, "Warm", "P2").hint or "")


def test_the_other_decision_on_the_chart_judges_again(shoot: Shoot) -> None:
    (shoot.settings.preset_exports / UNTOUCHED / CHART_NAME).unlink()

    def darker(colours: Any) -> Any:
        return colours**1.3

    shoot.chart(UNTOUCHED, darker)
    first = shoot.check(chart_change=ChartChange.CORRECT).check

    with pytest.raises(AssertionError):
        check_module.check_presets(shoot.settings, chart_change=ChartChange.AS_IS, render=_never)
    stopped = read_check(shoot.settings)
    assert stopped is not None
    assert preset(stopped, "Warm").state is State.WAITING
    assert preset(stopped, None).state is not State.FAILS

    second = shoot.check(chart_change=ChartChange.AS_IS).check
    was, now = photo(first, "Warm", "P2").result, photo(second, "Warm", "P2").result
    assert was is not None
    assert now is not None
    assert (was.typical, was.worst) != (now.typical, now.worst)


def test_the_folders_as_they_come_from_the_editors_computer(shoot: Shoot) -> None:
    """docs/presets.md §2: the chart lies with the RAW files, and a third folder beside them."""
    beside = shoot.settings.presets / "exposure-test"
    beside.mkdir()
    (beside / "P2.tif").write_bytes(b"not looked at")
    (beside / "P9.RAF").write_bytes(b"not looked at")
    (shoot.settings.preset_raws / CHART_NAME).write_bytes(b"the chart")
    for folder in (shoot.settings.preset_raws, shoot.settings.preset_exports / "Warm"):
        # macOS writes these on some disks.
        (folder / "._P2.RAF").write_bytes(b"no photo")
        (folder / "._P2.tif").write_bytes(b"no photo")

    done = shoot.check()

    assert {each.name for each in done.check.presets} == {None, "Warm", "Green"}
    assert preset(done.check, "Warm").state is State.PASSES
    assert {each.name for each in preset(done.check, "Warm").photos} == set(WITH_PRESET)
    assert preset(done.check, None).state is State.PASSES
    assert done.notes == ()


def test_the_folder_with_no_preset_is_known_in_any_letter_case(shoot: Shoot) -> None:
    exports = shoot.settings.preset_exports
    (exports / UNTOUCHED).rename(exports / "aside")
    (exports / "aside").rename(exports / "No-Preset")

    check = shoot.check().check

    assert {each.name for each in check.presets} == {None, "Warm", "Green"}
    assert preset(check, "Warm").state is State.PASSES


def test_two_folders_with_no_preset_stop_it_before_the_renders(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    error = MatchError("a and b are both for exports with no preset.", hint="Keep the right one.")
    monkeypatch.setattr(folders_module, "untouched_folder", Mock(side_effect=error))

    with pytest.raises(MatchError, match="both for exports with no preset"):
        check_module.check_presets(shoot.settings, render=_never)

    check = read_check(shoot.settings)
    assert check is not None
    assert check.stopped is not None
    assert "both for exports" in check.stopped.message


def test_an_export_in_another_format_is_named_and_never_a_pass(shoot: Shoot) -> None:
    export = shoot.settings.preset_exports / "Warm" / "P5.tif"
    export.rename(export.with_suffix(".jpg"))

    check = shoot.check().check

    found = photo(check, "Warm", "P5")
    assert found.state is State.NOT_JUDGED
    assert "P5.jpg is no TIFF" in (found.reason or "")
    assert preset(check, "Warm").state is State.NOT_JUDGED


def test_an_export_in_no_presets_folder_is_said(shoot: Shoot) -> None:
    shoot.export("", "P2", develop(scene(61), after(warm)))

    assert any("P2.tif is in no preset's folder" in note for note in shoot.check().notes)


def test_one_photo_under_two_names_stops_it(shoot: Shoot) -> None:
    """One could be in the fit and the other judge it."""
    raws = shoot.settings.preset_raws
    (raws / "P7.RAF").write_bytes(content("P1"))
    shoot.renders["P7"] = shoot.renders["P1"]

    with pytest.raises(LutError, match="the same photo under two names"):
        shoot.check()


def test_an_export_that_lacks_part_of_the_photo_is_not_judged(shoot: Shoot) -> None:
    whole = develop(scene(61), after(warm), shift=(1.5, -1), bend=0.001)
    shoot.export("Warm", "P2", whole[:, : -(whole.shape[1] // 8)])

    check = shoot.check().check

    assert photo(check, "Warm", "P2").state is State.NOT_JUDGED
    assert preset(check, "Warm").state is not State.PASSES


# --- what stops a run ---


def test_no_exports_with_no_preset_stops_it_before_the_renders(shoot: Shoot) -> None:
    folder = shoot.settings.preset_exports / UNTOUCHED
    for path in folder.iterdir():
        path.unlink()

    with pytest.raises(PresetCheckError, match="holds no export of the RAW copies"):
        check_module.check_presets(shoot.settings, render=_never)

    check = read_check(shoot.settings)
    assert check is not None
    assert check.stopped is not None


@pytest.mark.parametrize("missing", ["lightroom-exports", "lightroom"])
def test_a_missing_folder_is_named(settings: Settings, missing: str) -> None:
    for folder in (settings.preset_exports, settings.preset_raws):
        if folder.name != missing:
            folder.mkdir(parents=True)

    with pytest.raises(PresetCheckError, match=f"no folder .*/{missing} with"):
        check_module.check_presets(settings)

    assert not settings.preset_check.exists()
    assert not (settings.presets / missing).exists()


def test_a_dataset_that_is_not_there_gets_no_folder(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path, catalogue_db_override=tmp_path / "catalogue.db")

    with pytest.raises(PresetCheckError, match="10_cull"):
        check_module.check_presets(settings)

    assert not settings.cull.exists()


def test_it_runs_beside_no_analysis_and_no_render(shoot: Shoot) -> None:
    with analysis_turn(shoot.settings), pytest.raises(BusyError, match="an analysis is running"):
        shoot.check()
    with render_turn(shoot.settings), pytest.raises(BusyError, match="another render"):
        shoot.check()


def test_no_analysis_starts_while_it_judges(shoot: Shoot, monkeypatch: pytest.MonkeyPatch) -> None:
    _new_export(shoot, "Warm", "P2")
    compare = compare_exports
    tried = []

    def meanwhile(*args: Any) -> Any:
        with pytest.raises(BusyError), analysis_turn(shoot.settings):
            pass
        assert running_step(shoot.settings) is not None
        tried.append(True)
        return compare(*args)

    monkeypatch.setattr(check_module, "compare_exports", meanwhile)
    shoot.check()
    assert tried


# --- the person's folders are never written to ---


OWN: dict[str, Callable[[Settings], Path]] = {
    "the results": results_folder,
    "the cache": lambda settings: settings.preset_check,
    "the matching LUTs": matching_folder,
    "one matching LUT": lambda settings: matching_folder(settings) / ("d" * 64),
    "the renders": lambda settings: settings.previews / AREA / OUTSIDE,
    "the scratch folder": lambda settings: settings.render_scratch,
}


@pytest.mark.parametrize("own", OWN)
@pytest.mark.parametrize("theirs", ["exports", "a preset", "raws", "the folder of both"])
def test_a_link_from_its_own_folder_into_the_persons_is_refused(
    settings: Settings, own: str, theirs: str
) -> None:
    exports = settings.preset_exports
    (exports / "Warm").mkdir(parents=True)
    settings.preset_raws.mkdir()
    (settings.preset_raws / "P1.RAF").write_bytes(content("P1"))
    # Named as the check names its own files, so that a clean-up would take them.
    for name in (f"{'a' * 64}.ours.jpg", f"render-{'a' * 8}"):
        (exports / "Warm" / name).write_text("the only copy")
        (exports / name).write_text("the only copy")
    target = {
        "exports": exports,
        "a preset": exports / "Warm",
        "raws": settings.preset_raws,
        "the folder of both": settings.presets,
    }[theirs]
    link = OWN[own](settings)
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)
    before = tree(settings.presets)

    with pytest.raises(PresetCheckError, match="are not apart"):
        check_module.check_presets(settings)

    assert tree(settings.presets) == before


@pytest.mark.parametrize("own", OWN)
@pytest.mark.parametrize("where", ["a preset", "beside the exports"])
def test_a_link_from_the_persons_folders_into_its_own_is_refused(
    settings: Settings, own: str, where: str
) -> None:
    """A preset's folder that is kept elsewhere may be kept in the cache."""
    cache = OWN[own](settings)
    cache.mkdir(parents=True)
    (cache / f"{'a' * 64}.ours.jpg").write_text("the only copy")
    settings.preset_exports.mkdir(parents=True)
    settings.preset_raws.mkdir()
    folder = settings.preset_exports if where == "a preset" else settings.presets
    (folder / "Warm").symlink_to(cache)

    with pytest.raises(PresetCheckError, match="are not apart"):
        check_module.check_presets(settings)

    assert (cache / f"{'a' * 64}.ours.jpg").read_text() == "the only copy"


@pytest.mark.parametrize("deeper", [".", "kept here"])
def test_exports_that_are_a_link_to_the_cache_are_refused(settings: Settings, deeper: str) -> None:
    kept = results_folder(settings) / deeper
    kept.mkdir(parents=True)
    settings.preset_raws.mkdir(parents=True)
    settings.preset_exports.symlink_to(kept)

    with pytest.raises(PresetCheckError, match="are not apart"):
        check_module.check_presets(settings)


def test_a_link_where_a_result_goes_is_replaced_and_not_followed(shoot: Shoot) -> None:
    precious = shoot.settings.preset_exports / "Warm" / "P5.tif"
    before = precious.read_bytes()
    check = read_check(shoot.settings)
    assert check is not None
    result = photo(check, "Warm", "P2").result
    assert result is not None
    results = results_folder(shoot.settings)
    (results / f"{result.key}.json").unlink()
    picture = results / f"{result.key}.ours.jpg"
    picture.unlink()
    picture.symlink_to(precious)

    shoot.check()

    assert precious.read_bytes() == before
    assert not picture.is_symlink()


def test_the_clean_up_takes_only_its_own_files(shoot: Shoot) -> None:
    results = results_folder(shoot.settings)
    outside = shoot.settings.photos_root / "outside"
    outside.mkdir()
    (outside / "photo.jpg").write_text("the only copy")
    notes = results / "notes.txt"
    notes.write_text("mine")
    old = results / f"{'b' * 64}.ours.jpg"
    old.write_text("old")
    left = results / f".{'c' * 64}.ours.jpg.123.tmp"
    left.write_text("half")
    (matching_folder(shoot.settings) / ("d" * 64)).mkdir()
    kept = matching_folder(shoot.settings) / "kept by hand"
    kept.mkdir()
    link = matching_folder(shoot.settings) / ("e" * 64)
    link.symlink_to(outside)

    shoot.check()

    assert notes.exists()
    assert kept.is_dir()
    assert not old.exists()
    assert not left.exists()
    assert not (matching_folder(shoot.settings) / ("d" * 64)).exists()
    assert link.is_symlink()
    assert (outside / "photo.jpg").exists()


# --- the command ---


def test_the_command_with_a_stand_in_for_darktable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = Settings(photos_root=tmp_path / "photos")
    settings.ensure_layout()
    shoot = standard(settings)
    before = tree(settings.presets)
    stub = make_stub(tmp_path / "stub")
    for name, pixels in shoot.renders.items():
        stub.makes(
            pixels,
            of=sha256(name),
            extratags=[(271, "s", 0, "ACME", True), (272, "s", 0, "One", True)],
        )
    monkeypatch.setattr(render_check, "MIN_PIXELS", 900_000)
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.setenv(ENV_DARKTABLE_CLI, str(stub.program))

    assert main(["presets", "check"]) == 0

    said = capsys.readouterr()
    assert "Warm: passes" in said.out
    assert "Green: fails" in said.out
    assert "No preset, the matching LUT alone: passes" in said.out
    assert len(stub.calls) == len(NAMES)
    assert tree(settings.presets) == before

    (settings.preset_exports / "Warm" / "P2.tif").unlink()
    assert main(["presets", "check"]) == 1, "a photo is missing"

    said = capsys.readouterr()
    assert "P2: export missing" in said.out
    assert len(stub.calls) == len(NAMES), "nothing is rendered twice"
    stub.end()


@pytest.mark.parametrize("sent", [signal.SIGTERM, signal.SIGHUP])
def test_a_signal_leaves_the_reason(shoot: Shoot, tmp_path: Path, sent: signal.Signals) -> None:
    """The deploy's wrapper stops a run this way."""
    settings = shoot.settings
    stub: StubEngine = make_stub(tmp_path / "stub")
    stub.goes("held")
    for path in (settings.previews / AREA / OUTSIDE).iterdir():
        path.unlink()
    process = subprocess.Popen(
        [sys.executable, "-m", "image_roll.cli", "presets", "check"],
        env={
            **os.environ,
            ENV_PHOTOS_ROOT: str(settings.photos_root),
            ENV_DARKTABLE_CLI: str(stub.program),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        stub.wait_until_held()
        assert running_step(settings) is not None
        process.send_signal(sent)
        assert process.wait(timeout=60) == -sent
    finally:
        process.kill()
        process.wait()
        stub.end()

    check = read_check(settings)
    assert check is not None
    assert check.stopped is not None
    assert "stopped before it finished" in check.stopped.message
    assert preset(check, "Warm").state is State.PASSES, "what was judged still shows"
    assert running_step(settings) is None, "the page would wait for a run that is gone"


def test_an_unexpected_error_is_recorded_without_its_text(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    def breaks(*args: Any, **options: Any) -> Any:
        raise RuntimeError("secret detail")

    monkeypatch.setattr(check_module, "find_photos", breaks)
    with pytest.raises(RuntimeError):
        shoot.check()

    text = (shoot.settings.preset_check / "check.json").read_text()
    assert "secret detail" not in text
    assert json.loads(text)["stopped"]["message"].endswith("(RuntimeError).")


def test_a_new_photo_of_the_fit_fits_again(shoot: Shoot, monkeypatch: pytest.MonkeyPatch) -> None:
    fits = []
    fit = fit_matching

    def counted(*args: Any, **options: Any) -> Any:
        fits.append(True)
        return fit(*args, **options)

    monkeypatch.setattr(check_module, "fit_matching", counted)
    before = read_check(shoot.settings)
    assert before is not None
    shoot.photo("P6", 65)

    done = shoot.check()

    assert fits
    assert done.check.keys
    assert done.check.keys.isdisjoint(before.keys), "a result belongs to one matching LUT"


def test_a_fault_of_the_fit_is_said_and_said_again(shoot: Shoot) -> None:
    (shoot.settings.preset_exports / UNTOUCHED / "P3.tif").unlink()
    shoot.export(UNTOUCHED, "P3", develop(scene(99), film_look))

    first = shoot.check().notes
    second = shoot.check().notes

    assert any("Left out of the fit: P3" in note for note in first)
    assert second == first


def test_too_few_photos_stop_it_with_the_reason(settings: Settings) -> None:
    shoot = Shoot(settings)
    shoot.photo("P1", 60)

    with pytest.raises(LutError, match="too few"):
        shoot.check()

    check = read_check(settings)
    assert check is not None
    assert check.stopped is not None
    assert "too few" in check.stopped.message
    assert replace(check, presets=()).keys == set()
