"""The whole life of a roll through the real commands, from a card to a lean catalogue.

Ingest a generated card, decide, promote, upload (with the stand-in for immich-go the
upload tests use), which archives and closes, sweep on day 13 and on day 14, and ingest
the same card again. Only the decisions are set through the store: the review app is the
one part with no command.

Only a shot marked keep goes on (ADR-0013): a shot nobody touched is set aside at the
close and deleted 14 days later.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

import image_roll.cli
from image_roll.catalogue.models import (
    REJECT_RETENTION,
    Decision,
    FileFate,
    RetiredOutcome,
    RollState,
    Stage,
)
from image_roll.catalogue.store import Catalogue
from image_roll.config import (
    ENV_CATALOGUE_DB,
    ENV_IMMICH_API_KEY,
    ENV_IMMICH_GO,
    ENV_IMMICH_SERVER,
    ENV_NTFY_URL,
    ENV_PHOTOS_ROOT,
    Settings,
)
from image_roll.ingest import run as run_module
from tests.ingest.support import ROLL
from tests.promote.rolls import tree
from tests.retention.conftest import Clock, Guard
from tests.support.rolls import Card, tree_snapshot
from tests.upload.conftest import API_KEY, SERVER, FakeImmichGo

#: The shots the reviewer never touches: a pair with a sidecar, a video and a lone sidecar.
NOT_KEPT = ("DCIM/100MEDIA/IMG_0005", "DCIM/100MEDIA/IMG_0012", "DCIM/101MEDIA/IMG_0099")


def the_commands(
    tmp_path: Path, card: Card, fake: FakeImmichGo, monkeypatch: pytest.MonkeyPatch
) -> Settings:
    """Point the command line at an empty dataset, the stand-in for immich-go and the card's
    own metadata reader. Returns the dataset's settings."""
    settings = Settings(photos_root=tmp_path / "dataset")
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.setenv(ENV_IMMICH_GO, str(fake.path))
    monkeypatch.setenv(ENV_IMMICH_SERVER, SERVER)
    monkeypatch.setenv(ENV_IMMICH_API_KEY, API_KEY)
    for name in (ENV_CATALOGUE_DB, ENV_NTFY_URL):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(run_module, "_default_reader", lambda settings: card.metadata_reader)
    return settings


def test_a_roll_from_card_to_retired_through_the_commands(
    tmp_path: Path,
    card: Card,
    fake: FakeImmichGo,
    clock: Clock,
    guard: Guard,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = the_commands(tmp_path, card, fake, monkeypatch)
    main = image_roll.cli.main
    on_card = tree_snapshot(card.root)

    assert main(["init"]) == 0
    assert main(["ingest", str(card.root)]) == 0
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.get_roll(ROLL)
        records = catalogue.list_files(roll_id=roll.id)
        left = set()
        for shot in catalogue.list_shots(roll.id):
            if shot.key in NOT_KEPT:
                left.add(shot.id)  # never touched: it stays undecided
            else:
                catalogue.set_decision(shot.id, Decision.KEEP, actor="web")
    rejected = {str(each.rel_path) for each in records if each.shot_id in left}
    kept = {each.sha256 for each in records if each.shot_id not in left}
    assert len(rejected) == 5 and len(kept) == len(records) - 5

    capsys.readouterr()
    assert main(["promote", ROLL]) == 0
    assert "3 shots are not kept" in capsys.readouterr().out
    assert main(["upload", ROLL]) == 0  # uploads, archives and closes
    assert len(fake.calls) == 1
    assert set(fake.calls[0]["files"]) - {"UPLOADING"} == {
        str(each.rel_path) for each in records if each.shot_id not in left
    }

    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.get_roll(ROLL).state is RollState.CLOSED
        stages = {record.stage for record in catalogue.list_files(roll_id=roll.id)}
        assert stages == {Stage.ARCHIVED, Stage.SET_ASIDE}
    assert not (settings.inbox / ROLL).exists()
    library = tree(settings.library)
    assert len(library) == len(kept)
    assert sorted(tree(settings.rejected)) == sorted(f"{ROLL}/{path}" for path in rejected)

    # Day 13: nothing goes.
    clock.advance(REJECT_RETENTION - timedelta(days=1))
    capsys.readouterr()
    assert main(["sweep"]) == 0
    assert "No file was due for deletion." in capsys.readouterr().out
    assert len(tree(settings.rejected)) == 5

    # Day 14: the set-aside files go, their folder goes, and the roll leaves the live tables.
    clock.advance(timedelta(days=1))
    assert main(["sweep", "--dry-run"]) == 0
    assert len(tree(settings.rejected)) == 5
    assert main(["sweep"]) == 0
    out = capsys.readouterr().out
    assert f"Retired roll {ROLL}" in out
    assert tree(settings.rejected) == {}
    assert list(settings.rejected.iterdir()) == []
    assert tree(settings.library) == library
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.list_rolls() == []
        assert catalogue.list_files() == []
        [retired] = catalogue.list_retired_rolls()
        assert (retired.name, retired.outcome) == (ROLL, RetiredOutcome.FINISHED)
        assert (retired.files_archived, retired.files_deleted) == (len(kept), 5)
        fates = [
            copy.fate
            for copies in catalogue.retired_copies(each.sha256 for each in records).values()
            for copy in copies
        ]
        assert fates.count(FileFate.DELETED) == 5
        assert fates.count(FileFate.ARCHIVED) == len(kept)
        # What is left of the roll's history: the one event that says it was retired.
        assert [event.action for event in catalogue.events() if event.roll_id == roll.id] == []
        assert catalogue.events()[-1].action == "roll_retired"

    # The same card again: nothing is imported, and the card was never written to.
    assert main(["ingest", str(card.root)]) == 0
    out = capsys.readouterr().out
    assert "Nothing new" in out
    assert (
        f"{len(kept)} files already kept, 5 already set aside or deleted: not imported again."
        in out
    )
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.list_rolls() == []
    assert list(settings.inbox.iterdir()) == [settings.incoming]
    assert tree_snapshot(card.root) == on_card
    assert tree(settings.library) == library
    assert guard.runs == 3


def test_three_keeps_and_nothing_else_touched_uploads_exactly_those_three(
    tmp_path: Path,
    card: Card,
    fake: FakeImmichGo,
    clock: Clock,
    guard: Guard,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """W22 acceptance criterion 1, through the real commands: the reviewer marks three shots
    keep and touches nothing else. Those three reach Immich and the library, byte for byte.
    Every other shot is set aside, byte for byte, and deleted 14 days later."""
    settings = the_commands(tmp_path, card, fake, monkeypatch)
    main = image_roll.cli.main
    assert main(["init"]) == 0
    assert main(["ingest", str(card.root)]) == 0
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.get_roll(ROLL)
        shots = catalogue.list_shots(roll.id)
        records = catalogue.list_files(roll_id=roll.id)
        keeps = {shot.id for shot in shots[:3]}
        for shot_id in keeps:
            catalogue.set_decision(shot_id, Decision.KEEP, actor="web")
    assert len(shots) > 6  # most of the roll is left untouched
    on_card = {str(each.rel_path): (card.root / each.rel_path).read_bytes() for each in records}
    kept = {str(each.rel_path) for each in records if each.shot_id in keeps}
    others = set(on_card) - kept
    assert kept and others

    capsys.readouterr()
    assert main(["promote", ROLL]) == 0
    assert f"{len(shots) - 3} shots are not kept" in capsys.readouterr().out
    assert main(["upload", ROLL]) == 0

    # Immich's stand-in was given exactly the three shots' files.
    assert len(fake.calls) == 1
    assert set(fake.calls[0]["files"]) - {"UPLOADING"} == kept
    # The library holds exactly their bytes, and the set-aside folder exactly the others'.
    assert sorted(tree(settings.library).values()) == sorted(on_card[path] for path in kept)
    assert tree(settings.rejected) == {f"{ROLL}/{path}": on_card[path] for path in others}
    assert not (settings.inbox / ROLL).exists()
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.get_roll(ROLL).state is RollState.CLOSED
        stages = {str(each.rel_path): each.stage for each in catalogue.list_files(roll_id=roll.id)}
        decisions = {shot.id: shot.decision for shot in catalogue.list_shots(roll.id)}
    assert {path for path, stage in stages.items() if stage is Stage.ARCHIVED} == kept
    assert {path for path, stage in stages.items() if stage is Stage.SET_ASIDE} == others
    # Nothing decided for the reviewer: the untouched shots are still undecided.
    assert {
        shot_id for shot_id, decision in decisions.items() if decision is Decision.KEEP
    } == keeps
    assert {decision for shot_id, decision in decisions.items() if shot_id not in keeps} == {
        Decision.UNDECIDED
    }

    library = tree(settings.library)
    clock.advance(REJECT_RETENTION - timedelta(days=1))
    assert main(["sweep"]) == 0
    assert len(tree(settings.rejected)) == len(others)
    clock.advance(timedelta(days=1))
    assert main(["sweep"]) == 0
    assert tree(settings.rejected) == {}
    assert tree(settings.library) == library
    with Catalogue.open(settings.catalogue_db) as catalogue:
        [retired] = catalogue.list_retired_rolls()
        assert (retired.files_archived, retired.files_deleted) == (len(kept), len(others))
    assert guard.runs == 2
