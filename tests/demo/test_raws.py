"""``image-roll demo-raws``: the demo's RAW files prepared with drawn pictures."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from image_roll.catalogue.edit import Edit, originals
from image_roll.catalogue.models import Decision, ShotShape
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo import cli as demo_cli
from image_roll.demo import raws
from image_roll.demo.build import DemoError
from image_roll.edit.shape import WHOLE
from image_roll.preview_cache import cache_file
from image_roll.render.ahead import Ahead, Count
from image_roll.render.errors import Why
from image_roll.render.queue import Queue, Standing
from image_roll.render.reduced import Unplaced, measured_with, reduced_file, size_of
from tests.demo import support


def run(argv: list[str], settings: Settings) -> int:
    parser = argparse.ArgumentParser(prog="image-roll")
    demo_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


@pytest.fixture
def copy(demo: Settings, tmp_path: Path) -> Settings:
    return support.copy_of(demo, tmp_path / "photos")


def raw_of(settings: Settings, *, alone: bool) -> tuple[str, str, Path | None]:
    """The first shot with a RAW: its roll, the RAW's checksum and the preview beside it."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.list_rolls()[0]
        for shot in catalogue.list_shots(roll.id):
            found = originals(shot.shape, catalogue.list_files(shot_id=shot.id))
            if found is None or found.raw is None or (found.rendered is None) != alone:
                continue
            beside = found.rendered
            preview = (
                None
                if beside is None
                else cache_file(settings, "v1", roll.name, beside.sha256, "preview.jpg")
            )
            return roll.name, found.raw.sha256, preview
    raise AssertionError("the demo roll has no such shot")


def test_a_raw_with_a_jpg_gets_a_picture_that_lies_where_the_jpg_does(copy: Settings) -> None:
    roll, sha256, preview = raw_of(copy, alone=False)
    Queue(copy).ask(roll, sha256)

    assert run(["demo-raws", "ready"], copy) == 0

    target = reduced_file(copy, roll, sha256)
    assert Queue(copy).look(roll, sha256) is None
    assert size_of(target) is not None
    measured = measured_with(target, preview)
    assert measured is not None
    assert measured.place is not None
    assert measured.place.left == pytest.approx(0, abs=0.01)
    assert measured.place.width == pytest.approx(1, abs=0.01)


def test_a_raw_alone_is_drawn_and_fills_its_frame(copy: Settings) -> None:
    roll, sha256, _ = raw_of(copy, alone=True)
    Queue(copy).ask(roll, sha256)

    # With nothing beside it there is nothing to line up, so "unplaced" changes nothing here.
    assert raws.prepare_demo_raws(copy, "unplaced") == 1

    measured = measured_with(reduced_file(copy, roll, sha256), None)
    assert measured is not None
    assert measured.place == WHOLE


def test_unplaced_says_that_the_two_could_not_be_lined_up(copy: Settings) -> None:
    roll, sha256, preview = raw_of(copy, alone=False)
    Queue(copy).ask(roll, sha256)

    raws.prepare_demo_raws(copy, "unplaced")

    measured = measured_with(reduced_file(copy, roll, sha256), preview)
    assert measured is not None
    assert measured.place is None
    assert measured.unplaced is Unplaced.NO_MATCH


def test_failed_leaves_the_reason(copy: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    roll, sha256, _ = raw_of(copy, alone=False)
    Queue(copy).ask(roll, sha256)

    run(["demo-raws", "failed"], copy)

    entry = Queue(copy).look(roll, sha256)
    assert entry is not None
    assert (entry.standing, entry.why) == (Standing.FAILED, Why.NO_PICTURE)
    assert "Answered 1 request for a RAW file." in capsys.readouterr().out


def test_a_watch_answers_what_comes_later_until_it_is_stopped(
    copy: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    roll, sha256, _ = raw_of(copy, alone=False)
    slept: list[float] = []

    def sleep(seconds: float) -> None:
        slept.append(seconds)
        if len(slept) == 1:
            Queue(copy).ask(roll, sha256)
        if len(slept) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(raws, "sleep", sleep)
    assert run(["demo-raws", "failed", "--watch", "--seconds", "2"], copy) == 0

    assert slept[1] == 2
    assert Queue(copy).is_empty()
    assert "Stopped." in capsys.readouterr().out


def test_it_refuses_a_dataset_with_no_roll(empty: Settings) -> None:
    with pytest.raises(DemoError, match="does not hold the demo roll alone"):
        raws.prepare_demo_raws(empty, "ready")


def test_it_refuses_a_dataset_that_holds_another_roll_too(copy: Settings) -> None:
    with Catalogue.open(copy.catalogue_db) as catalogue:
        catalogue.create_roll("2026-12-12_card_01", "card", [], actor="test")
    with pytest.raises(DemoError, match="does not hold the demo roll alone"):
        raws.prepare_demo_raws(copy, "ready")


@pytest.mark.parametrize("seconds", ["-1", "nan", "soon", "601"])
def test_the_seconds_have_to_make_sense(seconds: str, copy: Settings) -> None:
    with pytest.raises(SystemExit):
        run(["demo-raws", "ready", "--seconds", seconds], copy)


def keep_raws(settings: Settings, how_many: int) -> None:
    """Keep the first shots of the roll that have a RAW file and are not kept yet."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.list_rolls()[0]
        kept = {each.shot_id for each in catalogue.kept_raws()}
        found = [
            shot.id
            for shot in catalogue.list_shots(roll.id)
            if shot.id not in kept
            and (files := originals(shot.shape, catalogue.list_files(shot_id=shot.id)))
            and files.raw is not None
        ]
        decisions = [(shot_id, Decision.KEEP) for shot_id in found[:how_many]]
        catalogue.set_decisions(roll.id, decisions, actor="test", action="test")


def count(settings: Settings) -> tuple[int, int, int, Why | None]:
    with Catalogue.open(settings.catalogue_db) as catalogue:
        found = Ahead(settings, Queue(settings)).count(catalogue, catalogue.list_rolls()[0].name)
    assert isinstance(found, Count)
    return found.ready, found.of, found.given_up, found.held_up_by


def test_the_kept_photos_get_ready_and_one_that_fails_is_given_up(copy: Settings) -> None:
    keep_raws(copy, 2)
    assert count(copy) == (0, 2, 0, None)

    assert run(["demo-raws", "ready"], copy) == 0
    assert count(copy) == (0, 2, 0, None), "only --kept prepares what nobody opened"

    assert run(["demo-raws", "ready", "--kept"], copy) == 0
    assert count(copy) == (2, 2, 0, None)

    keep_raws(copy, 1)
    assert run(["demo-raws", "failed", "--kept"], copy) == 0
    assert count(copy) == (2, 3, 1, None)


def test_an_edited_photo_gets_ready_before_the_kept_ones(copy: Settings) -> None:
    """As the render queue has it, so that the exact picture can be seen to replace a quick one."""
    keep_raws(copy, 1)
    with Catalogue.open(copy.catalogue_db) as catalogue:
        kept = {each.shot_id for each in catalogue.kept_raws()}
        shot = next(
            shot
            for shot in catalogue.list_shots(catalogue.list_rolls()[0].id)
            if shot.shape is ShotShape.RAW_RENDERED and shot.id not in kept
        )
        catalogue.set_edit(shot.id, Edit(exposure=10), made_on=None, actor="test", action="test")
        (edited,) = catalogue.edited_raws()
    picture = reduced_file(copy, edited.roll, edited.sha256)

    assert raws.prepare_demo_kept(copy, "ready") == 2
    assert picture.is_file()
    assert count(copy) == (0, 1, 0, None)
    assert raws.prepare_demo_kept(copy, "ready") == 1
    assert count(copy) == (1, 1, 0, None)


def test_a_missing_program_holds_up_the_kept_photos_until_it_is_there(copy: Settings) -> None:
    keep_raws(copy, 2)
    assert run(["demo-raws", "program", "--kept"], copy) == 0
    ready, of, given_up, held_up_by = count(copy)
    assert (ready, of, given_up) == (0, 2, 0)
    # Before that comes a disk with too little room, as this machine's may have.
    assert held_up_by in {Why.PROGRAM, Why.NO_ROOM}

    assert run(["demo-raws", "ready", "--kept"], copy) == 0
    assert count(copy) == (2, 2, 0, None)


def test_a_watch_prepares_the_kept_photos_one_after_another(
    copy: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    keep_raws(copy, 2)
    seen: list[int] = []

    def sleep(seconds: float) -> None:
        if seconds:
            seen.append(count(copy)[0])
        if len(seen) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(raws, "sleep", sleep)
    assert run(["demo-raws", "ready", "--kept", "--watch", "--seconds", "0"], copy) == 0
    assert seen == [1, 2, 2]
