"""``image-roll presets check``: from two folders to verdicts, over and over."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import weakref
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import numpy as np
import pytest

from image_roll.cli import main
from image_roll.config import ENV_DARKTABLE_CLI, ENV_EXIFTOOL, ENV_PHOTOS_ROOT, Settings
from image_roll.heavy_work import BusyError, analysis_turn, render_turn
from image_roll.lut import exports as exports_module
from image_roll.lut import folder as folder_module
from image_roll.lut import validate as validate_module
from image_roll.lut.apply import sample
from image_roll.lut.chart import chart_pixels
from image_roll.lut.charts import DEPENDS_ON_PLACE, ChartChange, Charts
from image_roll.lut.errors import LutError, MatchError
from image_roll.lut.exports import read_all_exports
from image_roll.lut.fit import fit_lut
from image_roll.lut.folder import FolderFit, judge_folder
from image_roll.lut.groups import groups_of
from image_roll.lut.matching import (
    CHART_NAME,
    UNTOUCHED,
    find_photos,
    read_fitted,
)
from image_roll.lut.pairs import Pairs
from image_roll.lut.settings import ChartSettings
from image_roll.presets import check as check_module
from image_roll.presets import cli as cli_module
from image_roll.presets.check import check_presets
from image_roll.presets.errors import PresetCheckError
from image_roll.presets.files import luts_folder, reduced_folder, results_folder, store_result
from image_roll.presets.record import Check, State, read_check, running_step
from image_roll.render import check as render_check
from image_roll.render.recipe import RECIPE
from image_roll.render.run import AREA, OUTSIDE
from tests.lut.colours import film_look
from tests.lut.scenes import RULE, develop, scene
from tests.lut.test_charts import TONES, rolled_off, strong_tones, write_with_settings
from tests.presets.support import (
    NAMES,
    NODES,
    Shoot,
    content,
    dark,
    photo,
    preset,
    sha256,
    standard,
    tags_of,
    tree,
    warm,
)
from tests.render.stub import StubEngine, make_stub, make_stub_exiftool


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
        assert tuple(found.name for found in each.photos) == NAMES
        assert each.tally.may_fail == 1
    green = preset(check, "Green")
    assert [each.name for each in green.photos if each.badly] == ["P2"]
    assert green.tally.not_passing == 1, "one may fail, and this one fails by too much"
    result = photo(check, "Green", "P2").result
    assert result is not None
    assert result.typical > 4
    assert result.within + result.seen + result.over == pytest.approx(1, abs=0.001)
    assert result.judged == pytest.approx(0.95, abs=0.02)


def test_the_figures_are_those_of_the_lut_command(finished: Shoot, tmp_path: Path) -> None:
    """``image-roll lut fit`` judges the same files to the same figures, and keeps one LUT."""
    settings = finished.settings
    photos = find_photos(settings.preset_raws, settings.previews / AREA / OUTSIDE, RECIPE.identity)
    folders = read_all_exports(settings.preset_exports, NAMES)
    charts = Charts(folders[0].folder, None)
    check = read_check(settings)
    assert check is not None
    kept = {}
    for path in luts_folder(settings).glob("*/preset.cube"):
        found = read_fitted(path)
        kept[found.preset] = found

    for folder in folders:
        report, fitted = judge_folder(
            folder, groups_of(photos), charts, Pairs(tmp_path), say=lambda _: None, nodes=NODES
        )

        ours = preset(check, folder.name)
        assert report.verdict is ours.verdict
        assert (report.count, report.not_passing, report.may_fail) == (
            ours.tally.photos,
            ours.tally.not_passing,
            ours.tally.may_fail,
        )
        for each in report.photos:
            result = photo(check, folder.name, each.name).result
            assert result is not None
            assert result.typical == pytest.approx(each.score.median, abs=0.051)
            assert result.worst == pytest.approx(each.score.p95, abs=0.051)
            assert result.badly is each.badly
        assert fitted is not None
        np.testing.assert_allclose(fitted.lut.table, kept[folder.name].lut.table, atol=1e-6)
        assert kept[folder.name].groups == fitted.groups


def test_nothing_of_the_persons_is_changed(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path / "photos")
    settings.ensure_layout()
    shoot = Shoot(settings)
    for number, name in enumerate(NAMES[:5]):
        shoot.photo(name, 60 + number)
    before = tree(settings.presets)

    done = shoot.check()

    assert tree(settings.presets) == before
    assert [(each.name, each.state) for each in done.check.presets] == [(None, State.PASSES)]
    assert list(reduced_folder(settings).iterdir()) == [], "nothing is left lying about"


def test_a_second_run_does_nothing_again(shoot: Shoot, monkeypatch: pytest.MonkeyPatch) -> None:
    before = tree(results_folder(shoot.settings)) | tree(luts_folder(shoot.settings))
    monkeypatch.setattr(folder_module, "fit_lut", _never)
    monkeypatch.setattr(folder_module, "compare_pair", _never)
    monkeypatch.setattr(Pairs, "evidence", _never)

    done = shoot.check()

    assert shoot.rendered == []
    assert preset(done.check, "Warm").state is State.PASSES
    assert tree(results_folder(shoot.settings)) | tree(luts_folder(shoot.settings)) == before


def test_results_from_before_the_small_pictures_get_them_without_a_render(shoot: Shoot) -> None:
    """An older version stored none, so the next run judges those photos once more."""
    results = results_folder(shoot.settings)
    small = {path.name for path in results.glob("*.small.jpg")}
    last = read_check(shoot.settings)
    assert last is not None
    assert {name[:64] for name in small} == last.keys
    luts = tree(luts_folder(shoot.settings))
    for name in small:
        (results / name).unlink()

    done = shoot.check()

    assert {path.name for path in results.glob("*.small.jpg")} == small
    # The same files and rules, so the same keys. A fit may differ in its last digits.
    assert done.check.keys == last.keys
    assert [each.state for each in done.check.presets] == [each.state for each in last.presets]
    assert shoot.rendered == []
    assert tree(luts_folder(shoot.settings)) == luts, "the LUTs for use are kept"


def _never(*args: Any, **options: Any) -> Any:
    raise AssertionError("this was done already")


def test_a_stopped_run_goes_on_where_it_was(shoot: Shoot, monkeypatch: pytest.MonkeyPatch) -> None:
    """The disk goes away when two photos of six are judged."""
    _new_export(shoot, "Warm", "P2")
    stored: list[str] = []

    def stops_after_two(settings: Settings, key: str, compared: Any) -> Any:
        if len(stored) == 2:
            raise PresetCheckError("The disk is full.", hint="Free some room.")
        stored.append(compared.report.name)
        return store_result(settings, key, compared)

    monkeypatch.setattr(check_module, "store_result", stops_after_two)
    with pytest.raises(PresetCheckError):
        shoot.check()

    check = read_check(shoot.settings)
    assert check is not None
    assert check.stopped is not None
    assert check.stopped.message == "The disk is full."
    judged = {each.name for each in preset(check, "Warm").photos if each.result}
    assert judged == set(stored)
    assert preset(check, "Warm").state is State.WAITING
    assert preset(check, "Warm").verdict is None
    assert preset(check, "Green").state is State.FAILS, "the finished preset still shows"
    assert running_step(shoot.settings) is None

    fits = Mock(side_effect=fit_lut)
    compared = []

    def noted(settings: Settings, key: str, found: Any) -> Any:
        compared.append(found.report.name)
        return store_result(settings, key, found)

    monkeypatch.setattr(check_module, "store_result", noted)
    monkeypatch.setattr(folder_module, "fit_lut", fits)
    done = shoot.check()

    assert done.check.stopped is None
    assert preset(done.check, "Warm").state is State.PASSES
    assert sorted(compared) == sorted(set(NAMES) - judged)
    assert fits.call_count <= 5, "four groups at most, and the LUT for use"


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
    shoot.with_look("Warm", "P2", dark)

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


def _stopped_at_the_renders(shoot: Shoot, **options: Any) -> Any:
    """What the page shows from the first moment of a run."""
    with pytest.raises(AssertionError):
        check_presets(shoot.settings, render=_never, nodes=NODES, **options)
    check = read_check(shoot.settings)
    assert check is not None
    return check


def test_a_changed_export_takes_the_verdict_of_its_whole_preset_at_once(shoot: Shoot) -> None:
    """The other photos were judged by LUTs that were fitted to it."""
    _new_export(shoot, "Warm", "P2")

    check = _stopped_at_the_renders(shoot)

    assert {each.state for each in preset(check, "Warm").photos} == {State.WAITING}
    assert preset(check, "Warm").verdict is None
    assert preset(check, "Green").state is State.FAILS
    assert preset(check, None).state is State.PASSES


def _change(shoot: Shoot, what: str) -> None:
    """One change to the files that every verdict hangs on."""
    settings = shoot.settings
    if what == "a photo more":
        (settings.preset_raws / "P7.RAF").write_bytes(content("P7"))
    elif what == "a photo less":
        (settings.preset_raws / "P4.RAF").unlink()
    elif what == "a RAW copy":
        raw = settings.preset_raws / "P1.RAF"
        os.utime(raw, ns=(1, raw.stat().st_mtime_ns + 1))


@pytest.mark.parametrize("what", ["a photo more", "a photo less", "a RAW copy"])
def test_no_verdict_outlives_the_photos_its_luts_were_fitted_to(shoot: Shoot, what: str) -> None:
    _change(shoot, what)

    check = _stopped_at_the_renders(shoot)

    for each in check.presets:
        assert each.verdict is None, each.name
        assert each.unjudged == len(each.photos)


def test_an_export_without_a_preset_says_nothing_about_the_presets(shoot: Shoot) -> None:
    """Every preset has photos of its own now."""
    _new_export(shoot, UNTOUCHED, "P3")

    check = _stopped_at_the_renders(shoot)

    assert preset(check, None).verdict is None
    assert preset(check, "Warm").state is State.PASSES


@pytest.mark.parametrize(("folder", "waits"), [("Warm", {"Warm"}), (UNTOUCHED, {"Warm", "Green"})])
def test_a_new_chart_takes_the_verdicts_that_started_from_it(
    shoot: Shoot, folder: str, waits: set[str]
) -> None:
    chart = shoot.settings.preset_exports / folder / CHART_NAME
    os.utime(chart, ns=(1, chart.stat().st_mtime_ns + 1))

    check = _stopped_at_the_renders(shoot)

    assert {each.name for each in check.presets if each.verdict is None} == waits


@pytest.mark.parametrize(
    ("folder", "refused"), [("Warm", {"Warm"}), (UNTOUCHED, {"Warm", "Green"})]
)
def test_a_second_chart_refuses_the_presets_that_had_a_verdict(
    shoot: Shoot, folder: str, refused: set[str]
) -> None:
    """The first chart is as it was. But which of the two is right is not known any more."""
    chart = shoot.settings.preset_exports / folder / CHART_NAME
    shutil.copy2(chart, chart.with_name("image-roll-chart-2.tif"))

    waiting = _stopped_at_the_renders(shoot)
    check = shoot.check().check

    assert {each.name for each in waiting.presets if each.verdict is None} == refused
    for name in refused:
        found = preset(check, name)
        assert (found.verdict, found.state) == (None, State.NOT_JUDGED)
        assert "has another chart beside it" in (found.reason or "")
        assert {each.state for each in found.photos} == {State.NOT_JUDGED}
    assert {each.tally.photos for each in check.presets} == {6}, "a chart is no photo"
    assert preset(check, None).state is State.PASSES


def test_work_that_breaks_off_leaves_no_verdict_from_the_photos_before_it(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Five of six results are there from the last run, which would be enough for a pass."""
    before = photo(read_check(shoot.settings) or Check(datetime.now(UTC)), "Warm", "P1").result
    assert before is not None
    (results_folder(shoot.settings) / f"{before.key}.json").unlink()
    monkeypatch.setattr(
        folder_module, "fit_lut", Mock(side_effect=MatchError("No fit.", hint="Look."))
    )

    found = preset(shoot.check().check, "Warm")

    assert (found.verdict, found.reason, found.hint) == (None, "No fit.", "Look.")
    assert {each.state for each in found.photos} == {State.NOT_JUDGED}


def test_a_verdict_is_never_shown_under_other_limits(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """John may name others. Neither the page nor the next run takes the old ones for them."""
    before = read_check(shoot.settings)
    assert before is not None
    monkeypatch.setattr(validate_module, "BADLY", validate_module.Limit(30, 60))

    with pytest.raises(PresetCheckError, match="by other limits than those of now"):
        read_check(shoot.settings)
    check = _stopped_at_the_renders(shoot)
    assert {each.verdict for each in check.presets} == {None}

    check = shoot.check().check

    assert not photo(check, "Green", "P2").badly
    assert preset(check, "Green").state is State.PASSES, "one in five may fail"
    assert check.keys.isdisjoint(before.keys), "the maps show where a photo is over a mark"


@pytest.mark.parametrize("form", [1, 2])
def test_results_of_an_older_form_are_not_read(shoot: Shoot, form: int) -> None:
    path = shoot.settings.preset_check / "check.json"
    record = json.loads(path.read_text())
    path.write_text(json.dumps({**record, "format": form}))

    with pytest.raises(PresetCheckError, match="another version of image-roll wrote it"):
        read_check(shoot.settings)
    done = shoot.check()

    assert any("Every photo is judged again" in note for note in done.notes)
    assert preset(done.check, "Warm").state is State.PASSES


def test_results_of_a_lut_alone_are_judged_again(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check before this one put the same LUT on every photo as it was: number 3."""
    with monkeypatch.context() as before:
        before.setattr(check_module, "_JUDGED_BY", 3)
        old = shoot.check().check

    check = _stopped_at_the_renders(shoot)

    assert old.keys
    assert {photo.state for each in check.presets for photo in each.photos} == {State.WAITING}
    assert not old.keys & shoot.check().check.keys


def test_a_folder_without_a_rule_for_the_photos_own_changes_says_so_once(shoot: Shoot) -> None:
    (shoot.settings.preset_exports / "Warm" / "P2.tif").unlink()
    said: list[str] = []

    shoot.check(say=said.append)

    assert [text for text in said if "its own exposure" in text] == [
        "  No photo gets its own exposure and contrast before the LUT. That takes 6 scenes in "
        "every fit, and here one has 3: 1 of the 6 photos has no export that can be used."
    ]


def test_a_photos_own_change_is_stored_with_its_figures(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(folder_module, "FEWEST_SCENES", 4)
    monkeypatch.setattr(folder_module, "learn_rule", lambda lessons, fit: RULE)
    _new_export(shoot, "Warm", "P2")

    check = shoot.check().check

    changes = {each.result.change for each in preset(check, "Warm").photos if each.result}
    assert len(changes) > 1
    kept = [read_fitted(path) for path in luts_folder(shoot.settings).glob("*/preset.cube")]
    assert {each.preset: each.rule for each in kept if each.rule is not None} == {"Warm": RULE}


def test_a_fit_that_fails_leaves_its_reason_and_no_verdict(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    _new_export(shoot, "Warm", "P3")
    monkeypatch.setattr(
        folder_module, "fit_lut", Mock(side_effect=MatchError("No fit.", hint="Look."))
    )

    check = shoot.check().check

    found = preset(check, "Warm")
    assert (found.verdict, found.reason, found.hint) == (None, "No fit.", "Look.")
    assert {each.state for each in found.photos} == {State.NOT_JUDGED}
    assert preset(check, None).state is State.PASSES


def test_a_folder_that_was_refused_is_let_go_before_the_next(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each holds the reduced pictures' evidence, and the server has little memory."""
    for folder in (UNTOUCHED, "Warm", "Green"):
        for name in NAMES:
            shoot.export(folder, name, shoot.renders[name][:, ::-1])
    made: list[weakref.ref[FolderFit]] = []

    def watched(*parts: Any, **options: Any) -> FolderFit:
        assert [each() for each in made] == [None] * len(made), "one before it is still held"
        fit = FolderFit(*parts, **options)
        made.append(weakref.ref(fit))
        return fit

    monkeypatch.setattr(check_module, "FolderFit", watched)

    check = shoot.check().check

    assert len(made) == 3
    assert {each.state for each in check.presets} == {State.NOT_JUDGED}


def test_the_lut_for_use_holds_for_the_photos_and_is_kept_with_what_it_is_of(
    finished: Shoot,
) -> None:
    kept = [read_fitted(path) for path in luts_folder(finished.settings).glob("*/preset.cube")]

    assert {each.preset for each in kept} == {None, "Warm", "Green"}
    fitted = next(each for each in kept if each.preset == "Warm")
    assert sorted(each.name for group in fitted.groups for each in group) == list(NAMES)
    grey = np.full((1, 3), 0.5, dtype=np.float32)
    np.testing.assert_allclose(sample(fitted.lut, grey), warm(film_look(grey)), atol=0.01)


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


def test_an_empty_folder_says_what_is_missing(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    for path in (shoot.settings.preset_exports / "Warm").iterdir():
        path.unlink()

    done = shoot.check()

    found = preset(done.check, "Warm")
    assert {each.state for each in found.photos} == {State.PHOTO_MISSING}
    assert found.state is State.NOT_JUDGED
    assert found.verdict is None, "a preset nobody exported has not failed"
    assert found.reason == "There is no export in the folder Warm."
    assert "Export every photo to it with this preset" in (found.hint or "")
    assert (found.tally.photos, found.tally.not_passing) == (6, 6)
    assert read_check(shoot.settings) == done.check

    monkeypatch.setattr(cli_module, "check_presets", Mock(return_value=done))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(shoot.settings.photos_root))
    assert main(["presets", "check"]) == 1


@pytest.mark.parametrize("name", ["Evil\u202eneerg", "Bad\udcff"])
def test_no_folder_name_can_break_the_page_or_the_run(shoot: Shoot, name: str) -> None:
    """A name that turns text round, and one that is no text at all, which Linux allows."""
    exports = shoot.settings.preset_exports
    plain = name.replace("\u202e", "\ufffd").replace("\udcff", "\ufffd")
    try:
        (exports / f"{name} empty").mkdir()
    except OSError:
        pytest.skip("this file system takes no such name")
    (exports / "Warm").rename(exports / name)
    (exports / name / "P1.tif").write_bytes(b"no TIFF")
    (exports / "Green" / CHART_NAME).rename(exports / "Green" / "image-roll-chart-2.tif")
    said: list[str] = []

    check = shoot.check(say=said.append).check

    assert preset(check, plain).verdict is not None
    empty = preset(check, f"{plain} empty")
    assert empty.reason == f"There is no export in the folder {plain} empty."
    shown_text = json.dumps(asdict(check), default=str, ensure_ascii=False) + "".join(said)
    shown_text.encode()
    assert name not in shown_text


def test_a_missing_folder_with_no_preset_says_what_to_do(shoot: Shoot) -> None:
    shutil.rmtree(shoot.settings.preset_exports / UNTOUCHED)

    found = preset(shoot.check().check, None)

    assert (found.verdict, found.state) == (None, State.NOT_JUDGED)
    assert found.reason == "There is no export in the folder no-preset."
    assert "Export every photo to it with no preset" in (found.hint or "")


def test_a_preset_without_its_chart_says_what_to_do(shoot: Shoot) -> None:
    (shoot.settings.preset_exports / "Warm" / CHART_NAME).unlink()

    found = preset(shoot.check().check, "Warm")

    assert (found.verdict, found.state) == (None, State.CHART_MISSING)
    assert found.reason == "The chart was not exported with this preset."
    assert "to the folder Warm" in (found.hint or "")


def test_a_preset_whose_photos_all_fail_to_render_points_to_their_reasons(shoot: Shoot) -> None:
    for name in NAMES[1:]:
        (shoot.settings.preset_exports / "Warm" / f"{name}.tif").unlink()
    shutil.rmtree(shoot.settings.previews / AREA)
    shoot.fails = {"P1.RAF": "broken"}

    # Five photos are left, and they show five scenes, so the others are judged.
    found = preset(shoot.check().check, "Warm")

    assert (found.verdict, found.state) == (None, State.NOT_JUDGED)
    assert found.reason == "None of its photos could be judged. Each has its reason."


def test_a_missing_and_a_wrong_photo_are_named_and_count_as_not_passing(shoot: Shoot) -> None:
    exports = shoot.settings.preset_exports
    (exports / "Warm" / "P5.tif").unlink()
    shoot.export("Green", "P2", develop(scene(99), warm))
    shoot.with_look("Soft", "P2", warm)

    check = shoot.check().check

    assert photo(check, "Warm", "P5").state is State.PHOTO_MISSING
    assert preset(check, "Warm").state is State.PASSES, "one of six may be missing"
    assert preset(check, "Warm").tally.not_passing == 1
    assert preset(check, "Warm").unjudged == 1
    other = photo(check, "Green", "P2")
    assert other.state is State.NOT_JUDGED
    assert other.reason is not None
    assert "do not show the same photo" in other.reason
    assert preset(check, "Green").state is State.PASSES, "the bad photo is not compared any more"
    assert photo(check, "Soft", "P2").state is State.CHART_MISSING
    assert preset(check, "Soft").verdict is None


def test_two_photos_of_six_that_do_not_pass_fail_a_preset(shoot: Shoot) -> None:
    """With an export less there would be too few scenes, so the other is one too many."""
    shoot.export("Warm", "X9", develop(scene(61), warm))
    (shoot.settings.preset_exports / "Warm" / "P5.tif").unlink()

    warm_now = preset(shoot.check().check, "Warm")

    assert (warm_now.tally.photos, warm_now.tally.not_passing, warm_now.tally.may_fail) == (7, 2, 1)
    assert warm_now.state is State.FAILS


def test_too_few_scenes_in_one_folder_leave_only_that_one_without_a_verdict(shoot: Shoot) -> None:
    for name in ("P4", "P5"):
        (shoot.settings.preset_exports / "Warm" / f"{name}.tif").unlink()

    check = shoot.check().check

    found = preset(check, "Warm")
    assert found.verdict is None
    assert "show 4 scenes, and at least 5 are needed" in (photo(check, "Warm", "P1").reason or "")
    assert preset(check, None).state is State.PASSES


def test_an_export_without_a_raw_copy_is_named_and_counts(shoot: Shoot) -> None:
    shoot.export("Warm", "X9", develop(scene(61), warm))

    check = shoot.check().check

    stranger = photo(check, "Warm", "X9")
    assert stranger.state is State.NOT_JUDGED
    assert stranger.reason == "There is no RAW copy named X9."
    assert preset(check, "Warm").tally.not_passing == 1


def test_a_photo_with_no_raw_copy_and_no_tiff_still_counts(shoot: Shoot) -> None:
    """Without this, a photo that nothing can be said of would leave the count in silence."""
    (shoot.settings.preset_raws / "P1.RAF").unlink()
    for folder in shoot.settings.preset_exports.iterdir():
        (folder / "P1.tif").rename(folder / "P1.jpg")

    check = shoot.check().check

    for each in check.presets:
        assert (each.tally.photos, each.tally.uncompared) == (6, 1)
        assert photo(check, each.name, "P1").reason == "There is no RAW copy named P1."


def test_a_photo_exported_twice_without_a_raw_copy_counts_once(shoot: Shoot) -> None:
    export = shoot.export("Warm", "X9", develop(scene(61), warm))
    shutil.copy(export, export.with_suffix(".jpg"))

    assert preset(shoot.check().check, "Warm").tally.photos == 7


def test_a_second_export_beside_the_first_keeps_only_its_preset_from_a_verdict(
    shoot: Shoot,
) -> None:
    shoot.export("Warm", "P2-2", develop(scene(61), warm))

    check = shoot.check().check

    assert preset(check, "Warm").state is State.NOT_JUDGED
    assert preset(check, "Warm").verdict is None
    assert "second export" in (preset(check, "Warm").reason or "")
    assert "second export" in (photo(check, "Warm", "P5").reason or "")
    assert preset(check, "Green").state is State.FAILS


def test_a_raw_copy_that_does_not_render_keeps_its_reason(shoot: Shoot) -> None:
    shoot.fails["P5.RAF"] = "darktable ran out of memory"

    check = shoot.check().check

    for name in (None, "Warm"):
        found = photo(check, name, "P5")
        assert found.state is State.NOT_JUDGED
        assert "ran out of memory" in (found.reason or "")
        assert preset(check, name).tally.not_passing == 1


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
        # The change is where the LUT starts, and the photos take it out again.
        (ChartChange.AS_IS, State.PASSES),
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

    assert preset(check, None).state is State.PASSES, "photos with no preset need no chart"
    assert preset(check, "Warm").state is expected
    assert any(
        "The editor changed the chart" in each for each in preset(check, "Warm").remarks
    ) is (choice is not None)
    if choice is None:
        assert "--correct" in (photo(check, "Warm", "P2").hint or "")


def test_the_other_decision_on_the_chart_judges_again(shoot: Shoot) -> None:
    (shoot.settings.preset_exports / UNTOUCHED / CHART_NAME).unlink()

    def darker(colours: Any) -> Any:
        return colours**1.3

    shoot.chart(UNTOUCHED, darker)
    first = shoot.check(chart_change=ChartChange.CORRECT).check

    stopped = _stopped_at_the_renders(shoot, chart_change=ChartChange.AS_IS)
    assert preset(stopped, "Warm").state is State.WAITING
    assert preset(stopped, None).state is State.PASSES

    second = shoot.check(chart_change=ChartChange.AS_IS).check
    was, now = photo(first, "Warm", "P2").result, photo(second, "Warm", "P2").result
    assert was is not None
    assert now is not None
    assert was.key != now.key


def test_a_chart_that_depends_on_place_is_used_and_said(shoot: Shoot) -> None:
    """As the first real presets' charts do. The photos then judge."""
    path = shoot.settings.preset_exports / "Warm" / CHART_NAME
    path.unlink()
    shoot.chart("Warm", lambda each: rolled_off(warm(each)))

    check = shoot.check().check

    assert preset(check, "Warm").remarks == (DEPENDS_ON_PLACE,)
    assert preset(check, "Warm").state is State.PASSES
    kept = shoot.check().check
    assert preset(kept, "Warm").remarks == (DEPENDS_ON_PLACE,), "it stays with a result kept"


def test_a_preset_refused_for_its_strong_tones_is_judged_after_the_upgrade(
    shoot: Shoot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A version before ADR-0052 refused it. The others keep their verdicts, with no new fit."""
    path = shoot.settings.preset_exports / "Warm" / CHART_NAME
    write_with_settings(path, TONES, strong_tones(warm(chart_pixels() / 65535)))
    with monkeypatch.context() as before:
        before.setattr(ChartSettings, "explain_the_rows", False)
        refused = shoot.check().check
    assert preset(refused, "Warm").state is State.NOT_JUDGED

    said: list[str] = []
    check = shoot.check(say=said.append).check

    found = preset(check, "Warm")
    assert found.state is State.PASSES
    assert found.reason is None
    (remark,) = found.remarks
    assert "without its chart" in remark
    assert said.count("  judged by an earlier check.") == len(check.presets) - 1
    assert preset(shoot.check().check, "Warm").remarks == found.remarks, "it stays with the result"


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
    assert {each.name for each in preset(done.check, "Warm").photos} == set(NAMES)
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
    monkeypatch.setattr(exports_module, "untouched_folder", Mock(side_effect=error))
    monkeypatch.setattr(check_module, "untouched_folder", Mock(side_effect=error))

    with pytest.raises(MatchError, match="both for exports with no preset"):
        check_presets(shoot.settings, render=_never)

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
    assert preset(check, "Warm").tally.not_passing == 1


def test_an_export_in_no_presets_folder_is_said(shoot: Shoot) -> None:
    shoot.with_look("", "P2", warm)

    assert any("P2.tif is in no preset's folder" in note for note in shoot.check().notes)


def test_one_photo_under_two_names_stops_it(shoot: Shoot) -> None:
    """One could be in the fit and the other judge it."""
    raws = shoot.settings.preset_raws
    (raws / "P7.RAF").write_bytes(content("P1"))
    shoot.renders["P7"] = shoot.renders["P1"]

    with pytest.raises(LutError, match="the same photo under two names"):
        shoot.check()


def test_an_export_that_lacks_part_of_the_photo_is_not_judged(shoot: Shoot) -> None:
    whole = develop(scene(61), film_look, shift=(1.5, -1), bend=0.001)
    shoot.export("Warm", "P2", whole[:, : -(whole.shape[1] // 8)])

    check = shoot.check().check

    assert photo(check, "Warm", "P2").state is State.NOT_JUDGED
    assert preset(check, "Warm").tally.not_passing == 1


# --- what stops a run ---


def test_no_export_at_all_stops_it_before_the_renders(shoot: Shoot) -> None:
    for folder in shoot.settings.preset_exports.iterdir():
        for path in folder.iterdir():
            path.unlink()

    with pytest.raises(PresetCheckError, match="holds no export of the RAW copies"):
        check_presets(shoot.settings, render=_never)

    check = read_check(shoot.settings)
    assert check is not None
    assert check.stopped is not None


@pytest.mark.parametrize("missing", ["lightroom-exports", "lightroom"])
def test_a_missing_folder_is_named(settings: Settings, missing: str) -> None:
    for folder in (settings.preset_exports, settings.preset_raws):
        if folder.name != missing:
            folder.mkdir(parents=True)

    with pytest.raises(PresetCheckError, match=f"no folder .*/{missing} with"):
        check_presets(settings)

    assert not settings.preset_check.exists()
    assert not (settings.presets / missing).exists()


def test_a_dataset_that_is_not_there_gets_no_folder(tmp_path: Path) -> None:
    settings = Settings(photos_root=tmp_path, catalogue_db_override=tmp_path / "catalogue.db")

    with pytest.raises(PresetCheckError, match="10_cull"):
        check_presets(settings)

    assert not settings.cull.exists()


def test_it_runs_beside_no_analysis_and_no_render(shoot: Shoot) -> None:
    with analysis_turn(shoot.settings), pytest.raises(BusyError, match="an analysis is running"):
        shoot.check()
    with render_turn(shoot.settings), pytest.raises(BusyError, match="another render"):
        shoot.check()


def test_no_analysis_starts_while_it_judges(shoot: Shoot, monkeypatch: pytest.MonkeyPatch) -> None:
    _new_export(shoot, "Warm", "P2")
    tried = []

    def meanwhile(*args: Any, **options: Any) -> Any:
        with pytest.raises(BusyError), analysis_turn(shoot.settings):
            pass
        assert running_step(shoot.settings) is not None
        tried.append(True)
        return fit_lut(*args, **options)

    monkeypatch.setattr(folder_module, "fit_lut", meanwhile)
    shoot.check()
    assert tried


# --- the person's folders are never written to ---


OWN: dict[str, Callable[[Settings], Path]] = {
    "the results": results_folder,
    "the cache": lambda settings: settings.preset_check,
    "the LUTs": luts_folder,
    "one LUT": lambda settings: luts_folder(settings) / ("d" * 64),
    "the reduced pictures": reduced_folder,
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
    for name in (f"{'a' * 64}.ours.jpg", f"render-{'a' * 64}.npz", f"render-{'a' * 8}"):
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
        check_presets(settings)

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
        check_presets(settings)

    assert (cache / f"{'a' * 64}.ours.jpg").read_text() == "the only copy"


@pytest.mark.parametrize("deeper", [".", "kept here"])
def test_exports_that_are_a_link_to_the_cache_are_refused(settings: Settings, deeper: str) -> None:
    kept = results_folder(settings) / deeper
    kept.mkdir(parents=True)
    settings.preset_raws.mkdir(parents=True)
    settings.preset_exports.symlink_to(kept)

    with pytest.raises(PresetCheckError, match="are not apart"):
        check_presets(settings)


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
    (luts_folder(shoot.settings) / ("d" * 64)).mkdir()
    kept = luts_folder(shoot.settings) / "kept by hand"
    kept.mkdir()
    link = luts_folder(shoot.settings) / ("e" * 64)
    link.symlink_to(outside)

    shoot.check()

    assert notes.exists()
    assert kept.is_dir()
    assert not old.exists()
    assert not left.exists()
    assert not (luts_folder(shoot.settings) / ("d" * 64)).exists()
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
            extratags=tags_of(name),
        )
    monkeypatch.setattr(render_check, "MIN_PIXELS", 900_000)
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.setenv(ENV_DARKTABLE_CLI, str(stub.program))
    monkeypatch.setenv(ENV_EXIFTOOL, str(make_stub_exiftool(tmp_path / "exiftool").program))
    monkeypatch.setattr(cli_module, "check_presets", partial(check_presets, nodes=NODES))

    assert main(["presets", "check"]) == 0

    said = capsys.readouterr()
    assert "Warm: passes" in said.out
    assert "Green: fails" in said.out
    assert "No preset: passes. 0 of 6 photos do not pass, and 1 may." in said.out
    assert "P2: fails badly" in said.out
    assert len(stub.calls) == len(NAMES)
    assert tree(settings.presets) == before

    (settings.preset_exports / "Warm" / "P2.tif").unlink()
    assert main(["presets", "check"]) == 1, "a photo is missing"

    said = capsys.readouterr()
    assert "P2: export missing" in said.out
    assert len(stub.calls) == len(NAMES), "nothing is rendered twice"
    stub.end()


#: ``image-roll presets check`` with the small tables of these tests.
_THE_COMMAND = f"""
from functools import partial
from image_roll.cli import main
from image_roll.presets import cli
cli.check_presets = partial(cli.check_presets, nodes={NODES})
raise SystemExit(main(["presets", "check"]))
"""


@pytest.mark.parametrize("sent", [signal.SIGTERM, signal.SIGHUP])
def test_a_signal_leaves_the_reason(shoot: Shoot, tmp_path: Path, sent: signal.Signals) -> None:
    """The deploy's wrapper stops a run this way."""
    settings = shoot.settings
    stub: StubEngine = make_stub(tmp_path / "stub")
    stub.goes("held")
    exiftool = make_stub_exiftool(tmp_path / "exiftool")
    for path in (settings.previews / AREA / OUTSIDE).iterdir():
        path.unlink()
    process = subprocess.Popen(
        [sys.executable, "-c", _THE_COMMAND],
        env={
            **os.environ,
            ENV_PHOTOS_ROOT: str(settings.photos_root),
            ENV_DARKTABLE_CLI: str(stub.program),
            ENV_EXIFTOOL: str(exiftool.program),
        },
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        stub.wait_until_held(process)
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


def test_a_photo_more_judges_every_photo_again(shoot: Shoot) -> None:
    before = read_check(shoot.settings)
    assert before is not None
    shoot.photo("P7", 66)

    done = shoot.check()

    assert photo(done.check, None, "P7").state is State.PASSES
    assert photo(done.check, "Warm", "P7").state is State.PHOTO_MISSING
    assert done.check.keys
    assert done.check.keys.isdisjoint(before.keys), "a result belongs to the photos of its LUT"


def test_a_photo_that_cannot_be_used_is_said_and_said_again(shoot: Shoot) -> None:
    shoot.export(UNTOUCHED, "P3", develop(scene(99), film_look))

    first = photo(shoot.check().check, None, "P3")
    second = photo(shoot.check().check, None, "P3")

    assert first.state is State.NOT_JUDGED
    assert "do not show the same photo" in (first.reason or "")
    assert second == first


def test_too_few_scenes_stop_it_with_the_reason(settings: Settings) -> None:
    shoot = Shoot(settings)
    for number, name in enumerate(NAMES[:4]):
        shoot.photo(name, 60 + number)

    with pytest.raises(LutError, match="show 4 scenes, and at least 5 are needed"):
        shoot.check()

    check = read_check(settings)
    assert check is not None
    assert check.stopped is not None
    assert "at least 5 are needed" in check.stopped.message
    assert check.keys == set()
