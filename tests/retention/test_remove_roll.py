"""``image-roll remove-roll``: back a roll out of the catalogue before it is approved.

The roll's rows go, its name stays taken, and not one byte of its files is
touched. The same card, and the folder left in the inbox, can be ingested again.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pytest

import image_roll.cli
from image_roll.analysis.preview import ProxySize, cache_path
from image_roll.catalogue.models import Decision, FileFate, RetiredOutcome, RollState, Stage
from image_roll.catalogue.store import Catalogue, RollNotRemovableError, UnknownRollError
from image_roll.config import ENV_CATALOGUE_DB, ENV_NTFY_URL, ENV_PHOTOS_ROOT, Settings
from image_roll.errors import ImageRollError
from image_roll.ingest.run import Known, ingest
from image_roll.retention import cli as retention_cli
from image_roll.retention.remove import ACTOR, RollBusyError, plan_removal, remove_roll
from tests.ingest.support import ROLL as CARD_ROLL
from tests.ingest.support import finish_roll
from tests.promote.rolls import RAW_ONLY, VIDEO, BuiltRoll, build_roll, snapshot
from tests.retention.conftest import MakeRoll, whole_tree
from tests.support.rolls import Card

ROLL = "2026-12-01_test_01"


def run(argv: list[str], settings: Settings) -> int:
    parser = argparse.ArgumentParser(prog="image-roll")
    retention_cli.register(parser.add_subparsers(dest="command"))
    args = parser.parse_args(argv)
    code: int = args.handler(args, settings)
    return code


@pytest.fixture
def built(settings: Settings, catalogue: Catalogue) -> BuiltRoll:
    return build_roll(settings, catalogue, ROLL)


def answer(monkeypatch: pytest.MonkeyPatch, text: str) -> list[str]:
    """Answer the command's question with ``text``. Returns the questions it asked."""
    asked: list[str] = []

    def typed(prompt: str = "") -> str:
        asked.append(prompt)
        return text

    monkeypatch.setattr("builtins.input", typed)
    return asked


def test_remove_roll_takes_the_roll_out_of_the_catalogue_and_touches_no_file(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    other = build_roll(settings, catalogue, "2026-12-02_test_01")
    catalogue.set_decision(built.shots[VIDEO].id, Decision.KEEP, actor="web")
    catalogue.set_decision(built.shots[RAW_ONLY].id, Decision.KEEP, actor="web")
    for size in ProxySize:
        preview = cache_path(settings, ROLL, "a" * 64, size)
        preview.parent.mkdir(parents=True, exist_ok=True)
        preview.write_bytes(b"jpeg")
        kept = cache_path(settings, other.name, "b" * 64, size)
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(b"jpeg")
    inbox = snapshot(settings.inbox)

    plan = plan_removal(catalogue, settings, ROLL)
    assert (plan.shots, plan.files, plan.decided) == (6, len(built.contents), 2)
    assert plan.folder == settings.inbox / ROLL
    assert snapshot(settings.inbox) == inbox and catalogue.get_roll(ROLL) == built.roll

    removal = remove_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == inbox  # paths, modes, times and bytes
    assert removal.folder == settings.inbox / ROLL
    assert removal.previews_removed == len(ProxySize)
    assert not cache_path(settings, ROLL, "a" * 64, ProxySize.PREVIEW).parent.exists()
    assert cache_path(settings, other.name, "b" * 64, ProxySize.PREVIEW).is_file()
    assert removal.record.outcome is RetiredOutcome.REMOVED
    assert removal.record.files_removed == len(built.contents)
    with pytest.raises(UnknownRollError):
        catalogue.get_roll(ROLL)
    assert catalogue.get_roll(other.name) == other.roll
    assert [event.actor for event in catalogue.events() if event.action == "roll_removed"] == [
        ACTOR
    ]


def test_the_command_asks_first_and_does_nothing_without_a_yes(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    catalogue.set_decision(built.shots[VIDEO].id, Decision.KEEP, actor="web")
    before = whole_tree(settings.photos_root)

    for text in ("", "n", "no", "maybe", ROLL):
        asked = answer(monkeypatch, text)

        assert run(["remove-roll", ROLL], settings) == 1

        assert len(asked) == 1 and "yes" in asked[0]
        out = capsys.readouterr().out
        assert f"Roll {ROLL!r} is ingested: 6 shots, {len(built.contents)} files" in out
        assert "1 decision" in out and "are lost" in out
        assert "Nothing was removed." in out
        assert whole_tree(settings.photos_root) == before

    asked = answer(monkeypatch, " Yes ")
    assert run(["remove-roll", ROLL], settings) == 0
    assert len(asked) == 1
    with pytest.raises(UnknownRollError):
        catalogue.get_roll(ROLL)


def test_yes_on_the_command_line_skips_the_question_and_the_output_says_what_to_do_next(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr("builtins.input", lambda prompt="": 1 / 0)
    folder = settings.inbox / ROLL

    assert run(["remove-roll", ROLL, "--yes"], settings) == 0

    out = capsys.readouterr().out
    assert f"Removed roll {ROLL!r} from the catalogue: 6 shots, {len(built.contents)} files" in out
    assert "name is never given to another roll" in out
    assert f"Its files were not touched. They are in {folder}" in out
    assert f"image-roll ingest {folder}" in out
    assert f"chmod -R u+w {folder} && rm -r {folder}" in out


def test_no_terminal_to_ask_on_is_an_error_that_names_the_flag(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def closed(prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", closed)

    with pytest.raises(ImageRollError) as stopped:
        run(["remove-roll", ROLL], settings)

    assert "Nothing was removed" in stopped.value.message
    assert stopped.value.hint is not None and "--yes" in stopped.value.hint
    assert catalogue.get_roll(ROLL) == built.roll


@pytest.mark.parametrize(
    "state",
    [RollState.APPROVED, RollState.UPLOADED, RollState.NOTHING_KEPT, RollState.CLOSED],
)
def test_a_roll_past_review_is_refused_before_any_question_is_asked(
    settings: Settings,
    catalogue: Catalogue,
    closed_roll: MakeRoll,
    monkeypatch: pytest.MonkeyPatch,
    state: RollState,
) -> None:
    if state is RollState.APPROVED:
        built = build_roll(settings, catalogue, ROLL)
        catalogue.set_roll_state(built.roll.id, RollState.APPROVED, actor="test")
    elif state is RollState.NOTHING_KEPT:
        built = build_roll(settings, catalogue, ROLL)
        finish_roll(settings, ROLL, not_kept=tuple(built.shots), close=False)
    else:
        built = closed_roll(ROLL, close=state is RollState.CLOSED)
    assert catalogue.get_roll(ROLL).state is state
    monkeypatch.setattr("builtins.input", lambda prompt="": 1 / 0)
    before = whole_tree(settings.photos_root)

    for argv in (["remove-roll", ROLL], ["remove-roll", ROLL, "--yes"]):
        with pytest.raises(RollNotRemovableError) as refused:
            run(argv, settings)

        assert f"the roll is {state.value}" in refused.value.message
        assert "Nothing was changed" in refused.value.message
        assert refused.value.hint
    assert whole_tree(settings.photos_root) == before


def test_an_unknown_roll_is_a_named_error_through_the_command(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    for name in (ENV_CATALOGUE_DB, ENV_NTFY_URL):
        monkeypatch.delenv(name, raising=False)

    assert image_roll.cli.main(["remove-roll", "2026-01-01_none_01", "--yes"]) == 1

    err = capsys.readouterr().err
    assert "error: No roll named '2026-01-01_none_01'" in err
    assert ROLL in err  # the hint names the rolls there are


def test_a_removed_rolls_files_are_not_known_to_ingest(
    settings: Settings, card: Card, tmp_path: Path
) -> None:
    """The same card goes in again as a new roll with the next name, and so does the folder
    the removal left in the inbox."""
    with Catalogue.open(settings.catalogue_db):
        pass
    first = ingest(card.root, settings, reader=card.metadata_reader)
    assert first.roll is not None and first.roll.name == CARD_ROLL
    left = settings.inbox / CARD_ROLL
    before = snapshot(left)

    with Catalogue.open(settings.catalogue_db) as catalogue:
        removal = remove_roll(catalogue, settings, CARD_ROLL)
        checksums = [record.sha256 for record in card.scanned_files()]
        assert catalogue.known_checksums(checksums) == set()
        fates = {
            copy.fate for copies in catalogue.retired_copies(checksums).values() for copy in copies
        }
        assert fates == {FileFate.REMOVED}
    assert removal.folder == left

    again = ingest(card.root, settings, reader=card.metadata_reader)

    assert again.roll is not None and again.roll.name == CARD_ROLL[:-2] + "02"
    assert again.files_copied == len(card.files) == first.files_copied
    assert again.duplicates == ()
    assert snapshot(left) == before  # the folder the removal left is as it was
    assert snapshot(settings.inbox / again.roll.name).keys() == before.keys()

    # The left folder is now a second copy: ingesting it finds every file catalogued.
    as_folder = ingest(left, settings, reader=card.metadata_reader)
    assert as_folder.roll is None
    assert {each.known for each in as_folder.duplicates} == {Known.CATALOGUED}
    assert len(as_folder.duplicates) == len(card.files)


def test_the_folder_left_in_the_inbox_can_be_ingested_as_a_folder(
    settings: Settings, card: Card
) -> None:
    with Catalogue.open(settings.catalogue_db):
        pass
    ingest(card.root, settings, reader=card.metadata_reader)
    left = settings.inbox / CARD_ROLL
    with Catalogue.open(settings.catalogue_db) as catalogue:
        remove_roll(catalogue, settings, CARD_ROLL)
    before = snapshot(left)

    again = ingest(left, settings, reader=card.metadata_reader)

    assert again.roll is not None and again.roll.name == CARD_ROLL[:-2] + "02"
    assert again.files_copied == len(card.files)
    assert snapshot(left) == before
    with Catalogue.open(settings.catalogue_db) as catalogue:
        files = catalogue.list_files(roll_id=again.roll.id)
        assert {record.stage for record in files} == {Stage.INBOX}


def test_a_roll_whose_folder_is_gone_is_removed_and_the_output_says_so(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The back-out by hand that issue 6 describes: the folder was deleted, the rows stayed."""
    import shutil

    (settings.inbox / ROLL).chmod(0o755)
    for folder in (settings.inbox / ROLL).rglob("*"):
        if folder.is_dir():
            folder.chmod(0o755)
    shutil.rmtree(settings.inbox / ROLL)

    assert run(["remove-roll", ROLL, "--yes"], settings) == 0

    out = capsys.readouterr().out
    assert "No folder of the roll is on the dataset" in out
    with pytest.raises(UnknownRollError):
        catalogue.get_roll(ROLL)


def test_a_roll_that_a_promote_holds_is_refused_and_nothing_changes(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    """Promote takes a lock per roll. A removal beside it would pull the rows from under it."""
    import fcntl
    import os

    lock = settings.promote_lock(ROLL)
    held = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    before = whole_tree(settings.photos_root)
    try:
        with pytest.raises(RollBusyError) as refused:
            remove_roll(catalogue, settings, ROLL)
        with pytest.raises(RollBusyError):
            run(["remove-roll", ROLL, "--yes"], settings)
    finally:
        os.close(held)

    assert "a promote of this roll is running" in refused.value.message
    assert "Nothing was removed" in refused.value.message
    assert refused.value.hint and f"image-roll remove-roll {ROLL}" in refused.value.hint
    assert whole_tree(settings.photos_root) == before
    assert catalogue.get_roll(ROLL) == built.roll

    remove_roll(catalogue, settings, ROLL)  # the lock went with its holder

    assert not lock.exists()  # and the removal leaves no lock file behind
    with pytest.raises(UnknownRollError):
        catalogue.get_roll(ROLL)


def test_a_roll_that_moved_on_after_the_question_is_refused_by_the_store(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    """A pin: the store checks again inside its transaction, whatever the caller saw before."""
    plan_removal(catalogue, settings, ROLL)  # the roll was removable when the question was asked
    approved = catalogue.set_roll_state(built.roll.id, RollState.APPROVED, actor="web")
    inbox = snapshot(settings.inbox)
    events = catalogue.events()

    with pytest.raises(RollNotRemovableError):
        remove_roll(catalogue, settings, ROLL)

    assert catalogue.get_roll(ROLL) == approved and catalogue.events() == events
    assert snapshot(settings.inbox) == inbox
    assert not settings.promote_lock(ROLL).exists()


def test_remove_roll_takes_cached_files_in_subfolders_and_leaves_the_files_a_link_leads_to(
    settings: Settings, catalogue: Catalogue, built: BuiltRoll
) -> None:
    # A file directly in the roll's folder, which a dataset that ignores modes leaves writable.
    original = settings.inbox / ROLL / f"{'a' * 64}.jpg"
    original.parent.chmod(0o755)
    original.write_bytes(b"an original")
    folder = settings.previews / "renders-v1" / ROLL
    for name in (f"{'a' * 64}-9f8e7d.tif", f"9f8e7d/{'a' * 64}.tif", f"{'a' * 64}/9f8e7d.tif"):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b"a render")
    # The clean-up by glob followed the first link and deleted what it led to.
    (settings.previews / "v1").symlink_to(settings.inbox)
    (settings.previews / "v2").mkdir()
    (settings.previews / "v2" / ROLL).symlink_to(settings.inbox / ROLL)
    inbox = snapshot(settings.inbox)

    removal = remove_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == inbox
    assert removal.previews_removed == 3
    assert not folder.exists()


@pytest.mark.parametrize("what", ["a linked cache", "a linked area", "a closed folder"])
def test_the_command_says_which_part_of_the_cache_it_left_and_still_succeeds(
    settings: Settings,
    catalogue: Catalogue,
    built: BuiltRoll,
    capsys: pytest.CaptureFixture[str],
    what: str,
) -> None:
    elsewhere = settings.photos_root / "elsewhere"
    elsewhere.mkdir()
    if what == "a linked cache":
        left = settings.previews
        left.rmdir()
        left.symlink_to(elsewhere)
    elif what == "a linked area":
        left = settings.previews / "v1"
        left.symlink_to(elsewhere)
    else:
        left = settings.previews / "v1" / ROLL
        left.mkdir(parents=True)
        left.chmod(0)
    try:
        assert run(["remove-roll", ROLL, "--yes"], settings) == 0
    finally:
        if not left.is_symlink():
            left.chmod(0o700)

    output = capsys.readouterr()
    assert f"Removed roll {ROLL!r}" in output.out
    assert str(left) in output.err
    assert ("Permission denied" if what == "a closed folder" else "it is a link") in output.err
    with pytest.raises(UnknownRollError):
        catalogue.get_roll(ROLL)
