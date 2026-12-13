"""``image-roll ingest``: the summary a person reads, the exit code and the notification."""

from __future__ import annotations

import argparse
import os
import shutil
import urllib.request
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest

import image_roll.cli
from image_roll.catalogue.models import ShotShape
from image_roll.config import ENV_CATALOGUE_DB, ENV_NTFY_URL, ENV_PHOTOS_ROOT, Settings
from image_roll.ingest import cli as ingest_cli
from image_roll.ingest import copy as copy_module
from image_roll.ingest import run as run_module
from image_roll.ingest.copy import OnChunk
from image_roll.ingest.errors import SourceError, SourceNameError
from tests.ingest.support import (
    ROLL,
    Crash,
    FakeNtfy,
    closed_port_url,
    crash,
    entries,
    lock,
    rolls,
    unlock,
)
from tests.support.rolls import Card, make_card, tree_snapshot


def run(argv: list[str], settings: Settings) -> int:
    """Run a command through a parser built the way ``image_roll.cli`` builds its own."""
    parser = argparse.ArgumentParser(prog="image-roll")
    ingest_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


@pytest.fixture(autouse=True)
def fake_reader(
    request: pytest.FixtureRequest, card: Card, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The command reads metadata with the card's fake reader, except in the exiftool test."""
    if "requires_exiftool" not in request.keywords:
        monkeypatch.setattr(run_module, "_default_reader", lambda settings: card.metadata_reader)


@pytest.fixture
def through_main(dataset: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """What ``image-roll`` does once the lead lists the module in ``COMMAND_MODULES``."""
    monkeypatch.setattr(image_roll.cli, "COMMAND_MODULES", ("image_roll.ingest.cli",))
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(dataset.photos_root))
    for name in (ENV_CATALOGUE_DB, ENV_NTFY_URL):
        monkeypatch.delenv(name, raising=False)


def corrupt_copies_of(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    real = copy_module._write_copy

    def write_then_corrupt(
        source: Path, destination: Path, on_chunk: OnChunk | None = None
    ) -> tuple[str, int]:
        result = real(source, destination, on_chunk)
        if source.name == name:
            destination.write_bytes(b"not what the card holds")
        return result

    monkeypatch.setattr(copy_module, "_write_copy", write_then_corrupt)


# --- the summary ---------------------------------------------------------------------------


def test_ingest_prints_the_roll_and_the_counts(
    card: Card, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["ingest", str(card.root)], dataset) == 0

    captured = capsys.readouterr()
    size = sum(size for size, _, _ in tree_snapshot(card.root).values())
    assert captured.out.splitlines() == [
        f"Roll {ROLL} is in {dataset.inbox / ROLL}",
        f"  files copied           {len(card.files)} ({size / 1000:.1f} kB)",
        "  shots                  17 (raw+rendered 7, raw 1, rendered 4, live_photo 1, "
        "video 2, other 2)",
        "  duplicates skipped     0",
        "  housekeeping left out  0",
        "  not copied             0",
    ]
    assert captured.err == ""
    assert [roll.name for roll in rolls(dataset)] == [ROLL]
    shapes = Counter(shot.shape for shot in card.expected_shots)
    assert (shapes[ShotShape.RAW_RENDERED], shapes[ShotShape.VIDEO]) == (7, 2)  # as printed


def test_a_second_ingest_says_nothing_new_and_exits_zero(
    card: Card, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    run(["ingest", str(card.root)], dataset)
    capsys.readouterr()

    assert run(["ingest", str(card.root)], dataset) == 0

    assert capsys.readouterr().out.splitlines() == [
        f"Nothing new on {card.root}: every file ({len(card.files)}) is already in the "
        "catalogue. No roll was made.",
        f"  duplicates skipped     {len(card.files)}",
        "  housekeeping left out  0",
        "  not copied             0",
    ]
    assert [roll.name for roll in rolls(dataset)] == [ROLL]


def test_an_empty_folder_says_nothing_new(
    tmp_path: Path, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()

    assert run(["ingest", str(empty)], dataset) == 0

    assert capsys.readouterr().out.splitlines()[0] == (
        f"Nothing new on {empty}: it holds no files to ingest. No roll was made."
    )
    assert rolls(dataset) == []


def test_the_summary_names_everything_that_was_left_out_and_why(
    card: Card, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    unlock(card.root)
    card.path(".DS_Store").write_bytes(b"finder")
    card.path("DCIM/100MEDIA/._IMG_0001.JPG").write_bytes(b"resource fork")
    card.path("DCIM/101MEDIA/COPY.JPG").write_bytes(
        card.path("DCIM/100MEDIA/IMG_0009.JPG").read_bytes()
    )
    card.path("DCIM/LINK.JPG").symlink_to(card.path("DCIM/100MEDIA/IMG_0009.JPG"))
    os.mkfifo(card.path("DCIM/pipe"))
    lock(card.root)

    assert run(["ingest", str(card.root)], dataset) == 0

    lines = capsys.readouterr().out.splitlines()
    assert lines[3:] == [
        "  duplicates skipped     1",
        "    DCIM/101MEDIA/COPY.JPG: same content as DCIM/100MEDIA/IMG_0009.JPG",
        "  housekeeping left out  2 (.DS_Store, DCIM/100MEDIA/._IMG_0001.JPG)",
        "  not copied             2",
        "    DCIM/LINK.JPG: a symbolic link. Ingest copies regular files only.",
        "    DCIM/pipe: a special file (a pipe, socket or device). Ingest copies regular "
        "files only.",
    ]


def test_a_long_housekeeping_list_is_cut_short(
    card: Card, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    unlock(card.root)
    for number in range(8):
        card.path(f"DCIM/._{number}.JPG").write_bytes(b"resource fork %d" % number)
    lock(card.root)

    run(["ingest", str(card.root)], dataset)

    assert (
        "  housekeeping left out  8 (DCIM/._0.JPG, DCIM/._1.JPG, DCIM/._2.JPG, DCIM/._3.JPG, "
        "DCIM/._4.JPG and 3 more)"
    ) in capsys.readouterr().out.splitlines()


def test_source_option_names_the_roll(
    card: Card, dataset: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(["ingest", str(card.root), "--source", "wedding"], dataset) == 0

    assert capsys.readouterr().out.startswith("Roll 2026-12-11_wedding_01 is in ")
    assert [roll.source for roll in rolls(dataset)] == ["wedding"]


def test_the_summary_says_what_a_rerun_finished_and_cleared(
    card: Card,
    dataset: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(run_module, "_move_into_inbox", crash)
        with pytest.raises(Crash):
            run(["ingest", str(card.root)], dataset)
    old = dataset.incoming / "ingest-old"
    old.mkdir()
    (old / "IMG_0009.JPG").write_bytes(card.path("DCIM/100MEDIA/IMG_0009.JPG").read_bytes())
    unknown = dataset.incoming / "ingest-unknown"
    unknown.mkdir()
    (unknown / "ONLY_COPY.JPG").write_bytes(b"the only copy")
    capsys.readouterr()

    assert run(["ingest", str(card.root)], dataset) == 0

    out = capsys.readouterr().out.splitlines()
    assert out[0] == (
        f"Finished roll {ROLL}: an earlier run catalogued it and stopped before moving it "
        f"into the inbox. It is now in {dataset.inbox / ROLL}."
    )
    assert out[1].startswith(f"Nothing new on {card.root}: ")
    assert out[-2] == (f"Removed the leftover folder {old}: every file in it is in the catalogue.")
    assert out[-1] == (
        f"Kept the folder {unknown}: ONLY_COPY.JPG is not in the catalogue. If no other "
        f"ingest is running, add its files with `image-roll ingest {unknown}`, or remove "
        "the folder to discard them."
    )


def test_the_summary_says_when_a_rerun_made_a_roll_read_only(
    card: Card,
    dataset: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with monkeypatch.context() as patch:
        patch.setattr(run_module, "_make_read_only", crash)
        with pytest.raises(Crash):
            run(["ingest", str(card.root)], dataset)
    capsys.readouterr()

    assert run(["ingest", str(card.root)], dataset) == 0

    assert capsys.readouterr().out.splitlines()[0] == (
        f"Made roll {ROLL} read-only: an earlier run stopped before that step."
    )


def test_a_warning_goes_to_stderr_and_the_run_still_succeeds(
    card: Card,
    dataset: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(Path, "chmod", lambda self, mode: None)

    assert run(["ingest", str(card.root)], dataset) == 0

    captured = capsys.readouterr()
    assert captured.err.startswith("warning: ")
    assert ROLL in captured.err
    assert "warning: " not in captured.out


# --- failures ------------------------------------------------------------------------------


def test_a_failed_verification_exits_non_zero_with_a_message_naming_the_file(
    card: Card,
    dataset: Settings,
    through_main: None,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    corrupt_copies_of(monkeypatch, "IMG_0008.RAF")

    assert image_roll.cli.main(["ingest", str(card.root)]) == 1

    captured = capsys.readouterr()
    assert captured.err.startswith("error: Couldn't verify the copy of ")
    assert str(card.path("DCIM/100MEDIA/IMG_0008.RAF")) in captured.err
    assert "Traceback" not in captured.err
    assert captured.out == ""
    assert entries(dataset.inbox) == [".incoming"]
    assert rolls(dataset) == []


def remove_roll_folder(settings: Settings, name: str) -> None:
    """Take a roll's folder off the dataset and keep its rows, as a snapshot rollback does."""
    unlock(settings.inbox / name)
    shutil.rmtree(settings.inbox / name)


def test_a_card_whose_catalogued_copies_are_missing_exits_non_zero_and_notifies(
    card: Card,
    dataset: Settings,
    through_main: None,
    ntfy: FakeNtfy,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert image_roll.cli.main(["ingest", str(card.root)]) == 0
    remove_roll_folder(dataset, ROLL)
    monkeypatch.setenv(ENV_NTFY_URL, ntfy.url)
    capsys.readouterr()

    assert image_roll.cli.main(["ingest", str(card.root)]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""  # no "Nothing new", and no summary that reads like success
    assert captured.err.startswith(f"error: Couldn't ingest {card.root}: {len(card.files)} of ")
    assert f"roll {ROLL}" in captured.err
    assert "do not format" in captured.err
    assert "Traceback" not in captured.err
    [request] = ntfy.requests
    body = request.body.decode("utf-8")
    assert body.startswith(f"Ingest of {card.root} failed. Couldn't ingest {card.root}: ")
    assert f"roll {ROLL}" in body


def test_a_missing_roll_is_a_warning_and_a_notification_on_every_run(
    tmp_path: Path,
    card: Card,
    dataset: Settings,
    ntfy: FakeNtfy,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = replace(dataset, ntfy_url=ntfy.url)
    run(["ingest", str(card.root)], settings)
    remove_roll_folder(dataset, ROLL)
    other = make_card(tmp_path / "other", seed=1)
    ntfy.requests.clear()
    capsys.readouterr()
    missing = (
        f"Roll {ROLL} is in the catalogue and its folder is missing from the dataset. "
        "The command's output has the details."
    )

    assert run(["ingest", str(other.root)], settings) == 0

    captured = capsys.readouterr()
    assert captured.out.startswith("Roll 2026-12-11_ec-1_02 is in ")
    assert captured.err.startswith(f"warning: Roll {ROLL} is in the catalogue")
    assert str(dataset.inbox / ROLL) in captured.err
    [request] = ntfy.requests
    assert request.body.decode("utf-8") == (
        f"New roll 2026-12-11_ec-1_02: 17 shots, 2 of them videos.\n{missing}"
    )

    # Nothing new this time, and the missing roll is still said out loud.
    ntfy.requests.clear()

    assert run(["ingest", str(other.root)], settings) == 0

    assert capsys.readouterr().err.startswith(f"warning: Roll {ROLL} is in the catalogue")
    [request] = ntfy.requests
    assert request.body.decode("utf-8") == missing


def test_a_missing_card_exits_non_zero_and_says_what_to_do(
    tmp_path: Path, through_main: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_roll.cli.main(["ingest", str(tmp_path / "no-card")]) == 1

    err = capsys.readouterr().err
    assert err.startswith(f"error: Couldn't ingest {tmp_path / 'no-card'}: no such folder")
    assert len(err.splitlines()) == 2  # the message, then the hint
    assert "Traceback" not in err


def test_a_bad_source_name_is_refused(card: Card, dataset: Settings) -> None:
    with pytest.raises(SourceNameError):
        run(["ingest", str(card.root), "--source", "Not OK"], dataset)

    assert rolls(dataset) == []


def test_ingest_registers_with_the_image_roll_command(
    card: Card, dataset: Settings, through_main: None, capsys: pytest.CaptureFixture[str]
) -> None:
    assert image_roll.cli.main(["ingest", str(card.root)]) == 0
    assert capsys.readouterr().out.startswith(f"Roll {ROLL} is in ")

    assert image_roll.cli.main([]) == 2
    assert "ingest" in capsys.readouterr().err


# --- criterion 7: the notification ---------------------------------------------------------


def test_one_notification_carries_the_roll_name_and_the_shot_and_video_counts(
    card: Card, dataset: Settings, ntfy: FakeNtfy
) -> None:
    assert run(["ingest", str(card.root)], replace(dataset, ntfy_url=ntfy.url)) == 0

    [request] = ntfy.requests
    assert request.method == "POST"
    assert request.path == "/secret-topic"
    assert request.body.decode("utf-8") == f"New roll {ROLL}: 17 shots, 2 of them videos."


def test_nothing_new_sends_no_notification(card: Card, dataset: Settings, ntfy: FakeNtfy) -> None:
    settings = replace(dataset, ntfy_url=ntfy.url)
    run(["ingest", str(card.root)], settings)
    ntfy.requests.clear()

    assert run(["ingest", str(card.root)], settings) == 0

    assert ntfy.requests == []


def test_no_ntfy_url_sends_nothing(card: Card, dataset: Settings, ntfy: FakeNtfy) -> None:
    assert dataset.ntfy_url is None

    assert run(["ingest", str(card.root)], dataset) == 0

    assert ntfy.requests == []


def test_a_failed_ingest_sends_one_notification_naming_the_source_and_the_reason(
    tmp_path: Path, dataset: Settings, ntfy: FakeNtfy
) -> None:
    missing = tmp_path / "no-card"

    with pytest.raises(SourceError):
        run(["ingest", str(missing)], replace(dataset, ntfy_url=ntfy.url))

    [request] = ntfy.requests
    body = request.body.decode("utf-8")
    assert body.startswith(f"Ingest of {missing} failed. Couldn't ingest {missing}: no such folder")
    assert "\n" not in body  # the reason, without the hint


def test_an_unexpected_failure_is_notified_and_still_raised(
    card: Card, dataset: Settings, ntfy: FakeNtfy, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("a bug")

    monkeypatch.setattr(ingest_cli, "ingest", broken)

    with pytest.raises(RuntimeError):
        run(["ingest", str(card.root)], replace(dataset, ntfy_url=ntfy.url))

    [request] = ntfy.requests
    assert request.body.decode("utf-8") == (
        f"Ingest of {card.root} failed. An unexpected error stopped it (RuntimeError). "
        "The command's output has the details."
    )


def test_a_notification_that_cannot_be_sent_is_a_warning_and_changes_nothing(
    card: Card,
    dataset: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    settings = replace(dataset, ntfy_url=closed_port_url())

    assert run(["ingest", str(card.root)], settings) == 0

    captured = capsys.readouterr()
    assert captured.out.startswith(f"Roll {ROLL} is in ")
    assert captured.err.startswith("warning: Couldn't send the notification to 127.0.0.1")
    assert "secret-topic" not in captured.err
    assert [roll.name for roll in rolls(dataset)] == [ROLL]


def test_a_notification_that_cannot_be_sent_does_not_hide_the_ingest_error(
    tmp_path: Path,
    dataset: Settings,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    settings = replace(dataset, ntfy_url=closed_port_url())

    with pytest.raises(SourceError) as caught:
        run(["ingest", str(tmp_path / "no-card")], settings)

    assert "no such folder" in caught.value.message
    assert capsys.readouterr().err.startswith("warning: Couldn't send the notification")


# --- end to end ----------------------------------------------------------------------------


@pytest.mark.requires_exiftool
def test_the_command_ingests_a_card_end_to_end_with_real_exiftool(
    card: Card,
    dataset: Settings,
    through_main: None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    before = tree_snapshot(card.root)

    assert image_roll.cli.main(["ingest", str(card.root)]) == 0

    out = capsys.readouterr().out
    assert out.startswith(f"Roll {ROLL} is in {dataset.inbox / ROLL}\n")
    assert f"  files copied           {len(card.files)} " in out
    assert tree_snapshot(dataset.inbox / ROLL) == before
    assert tree_snapshot(card.root) == before

    assert image_roll.cli.main(["ingest", str(card.root)]) == 0
    assert capsys.readouterr().out.startswith(f"Nothing new on {card.root}: ")
