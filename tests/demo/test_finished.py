"""``image-roll demo-finished``: the demo's edited photos in each state of their finished ones."""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

from image_roll.catalogue.finished import Fault, PhotoState
from image_roll.catalogue.models import RollState
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.demo import cli as demo_cli
from image_roll.demo import finished
from image_roll.demo.build import DemoError
from image_roll.finished.freeze import unfinishable
from image_roll.finished.status import Standing, standing
from tests.demo import support
from tests.lut.colours import lut_of
from tests.presets.luts import leave_lut


def run(argv: list[str], settings: Settings) -> int:
    parser = argparse.ArgumentParser(prog="image-roll")
    demo_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


@pytest.fixture
def copy(demo: Settings, tmp_path: Path) -> Settings:
    """The demo roll with a LUT of the preset, as the demo's own preset check leaves one."""
    settings = support.copy_of(demo, tmp_path / "photos")
    leave_lut(settings, finished.PRESET, lut_of(3))
    return settings


def stands(settings: Settings) -> Standing:
    roll = support.demo_roll(settings)
    with Catalogue.open(settings.catalogue_db) as catalogue:
        return standing(settings, catalogue.finished_photos(roll.name))


def cannot(settings: Settings) -> list[Fault]:
    """Why which of the kept photos could not be finished, were the roll approved now."""
    with Catalogue.open(settings.catalogue_db) as catalogue:
        (roll,) = catalogue.list_rolls()
        shots = catalogue.list_shots(roll.id)
        files = {shot.id: catalogue.list_files(shot_id=shot.id) for shot in shots}
        edits = catalogue.edits_of_roll(roll.id)
        assert len(edits) == finished.EDITED
        return [each.fault for each in unfinishable(settings, roll, shots, files, edits)]


@pytest.mark.parametrize(
    ("how", "fault"),
    [("preset-gone", Fault.PRESET_GONE), ("preset-damaged", Fault.PRESET_DAMAGED)],
)
def test_a_roll_under_review_has_one_photo_that_cannot_be_finished(
    how: str, fault: Fault, copy: Settings
) -> None:
    assert run(["demo-finished", how], copy) == 0

    assert support.demo_roll(copy).state is RollState.ANALYSED
    assert cannot(copy) == [fault]


def test_the_last_one_is_being_made_and_then_done(
    copy: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[Standing] = []
    monkeypatch.setattr(finished, "sleep", lambda seconds: seen.append(stands(copy)))

    assert run(["demo-finished", "making", "--seconds", "3"], copy) == 0

    assert support.demo_roll(copy).state is RollState.CLOSED
    (while_made,) = seen
    assert (while_made.in_immich, while_made.making, while_made.waiting) == (3, 1, 0)
    assert stands(copy) == Standing(in_immich=4)


def test_a_hold_goes_on_until_it_is_stopped(
    copy: Settings, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    looks: list[float] = []

    def sleep(seconds: float) -> None:
        looks.append(seconds)
        if len(looks) == 3:
            raise KeyboardInterrupt

    monkeypatch.setattr(finished, "sleep", sleep)
    assert run(["demo-finished", "making"], copy) == 0

    assert "Stopped." in capsys.readouterr().out
    after = stands(copy)
    assert (after.in_immich, after.making, after.waiting) == (3, 0, 1)


def test_one_failed_and_is_done_after_another_try(copy: Settings) -> None:
    run(["demo-finished", "failed"], copy)

    after = stands(copy)
    assert after.in_immich == 3
    (failed,) = after.failed
    assert (failed.fault, failed.why) == (Fault.NO_ROOM, finished.NO_ROOM)
    assert failed.next_try_at is not None

    run(["demo-finished", "done"], copy)
    assert stands(copy) == Standing(in_immich=4)


def test_one_is_stuck_without_its_preset(copy: Settings) -> None:
    run(["demo-finished", "stuck"], copy)

    after = stands(copy)
    assert after.in_immich == 3
    (failed,) = after.failed
    assert (failed.state, failed.fault) == (PhotoState.FAILED, Fault.PRESET_GONE)
    assert failed.next_try_at is None


def test_it_says_when_there_is_nothing_left_to_show(copy: Settings) -> None:
    run(["demo-finished", "done"], copy)
    with pytest.raises(DemoError, match="no finished photo that is still to come"):
        run(["demo-finished", "failed"], copy)
    with pytest.raises(DemoError, match="is past review"):
        run(["demo-finished", "preset-gone"], copy)


def test_it_refuses_a_dataset_without_the_demo_roll(empty: Settings) -> None:
    with pytest.raises(DemoError, match="does not hold the demo roll alone"):
        finished.show_demo_finished(empty, "done")


def test_it_refuses_a_dataset_with_another_roll(copy: Settings) -> None:
    with Catalogue.open(copy.catalogue_db) as catalogue:
        catalogue.create_roll("2026-12-12_card_01", "card", [], actor="test")
    with pytest.raises(DemoError, match="does not hold the demo roll alone"):
        finished.show_demo_finished(copy, "done")


def test_an_unknown_state_is_refused(copy: Settings) -> None:
    with pytest.raises(ValueError, match="how must be one of"):
        finished.show_demo_finished(copy, "nearly")
