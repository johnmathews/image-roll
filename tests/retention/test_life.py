"""The whole life of a roll through the real commands, from a card to a lean catalogue.

Ingest a generated card, decide, promote, upload (with the stand-in for immich-go the
upload tests use), which archives and closes, sweep on day 13 and on day 14, and ingest
the same card again. Only the decisions are set through the store: the review app is the
one part with no command.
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

#: The shots the reviewer rejects: a pair with a sidecar, a video and a lone sidecar.
REJECTS = ("DCIM/100MEDIA/IMG_0005", "DCIM/100MEDIA/IMG_0012", "DCIM/101MEDIA/IMG_0099")


def test_a_roll_from_card_to_retired_through_the_commands(
    tmp_path: Path,
    card: Card,
    fake: FakeImmichGo,
    clock: Clock,
    guard: Guard,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = Settings(photos_root=tmp_path / "dataset")
    monkeypatch.setenv(ENV_PHOTOS_ROOT, str(settings.photos_root))
    monkeypatch.setenv(ENV_IMMICH_GO, str(fake.path))
    monkeypatch.setenv(ENV_IMMICH_SERVER, SERVER)
    monkeypatch.setenv(ENV_IMMICH_API_KEY, API_KEY)
    for name in (ENV_CATALOGUE_DB, ENV_NTFY_URL):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(run_module, "_default_reader", lambda settings: card.metadata_reader)
    main = image_roll.cli.main
    on_card = tree_snapshot(card.root)

    assert main(["init"]) == 0
    assert main(["ingest", str(card.root)]) == 0
    with Catalogue.open(settings.catalogue_db) as catalogue:
        roll = catalogue.get_roll(ROLL)
        records = catalogue.list_files(roll_id=roll.id)
        rejected_shots = set()
        for shot in catalogue.list_shots(roll.id):
            if shot.key in REJECTS:
                catalogue.set_decision(shot.id, Decision.REJECT, actor="web")
                rejected_shots.add(shot.id)
    rejected = {str(each.rel_path) for each in records if each.shot_id in rejected_shots}
    kept = {each.sha256 for each in records if each.shot_id not in rejected_shots}
    assert len(rejected) == 5 and len(kept) == len(records) - 5

    assert main(["promote", ROLL]) == 0
    assert main(["upload", ROLL]) == 0  # uploads, archives and closes
    assert len(fake.calls) == 1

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

    # Day 14: the rejects go, their folder goes, and the roll leaves the live tables.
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
    assert f"{len(kept)} files already kept, 5 already rejected: not imported again." in out
    with Catalogue.open(settings.catalogue_db) as catalogue:
        assert catalogue.list_rolls() == []
    assert list(settings.inbox.iterdir()) == [settings.incoming]
    assert tree_snapshot(card.root) == on_card
    assert tree(settings.library) == library
    assert guard.runs == 3
