"""W22 acceptance criterion 4: a roll approved before "keep or nothing" keeps what it kept.

An earlier release kept every shot that was not rejected: the keeps and the undecided
shots. ADR-0013 keeps only the shots marked keep. A roll that the earlier release approved
is finished by this one under the rule it was approved under, from whichever state the
earlier release left it in: approved and waiting in the outbox, uploaded, or closed. Its
undecided shots reach ``library/`` and are never set aside or deleted. Only the shots the
earlier release stored as ``reject`` are set aside, and deleted 14 days later.

The state is built as the earlier release left it: ``reject`` is written behind the store
(the store refuses it now) and the approving event carries no rule.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from image_roll.catalogue.models import REJECT_RETENTION, Decision, RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.config import Settings
from image_roll.promote.promote import READY_MARKER, PromoteStatus, promote_roll
from image_roll.retention import sweep as sweep_module
from image_roll.upload.immich_go import upload_roll
from tests.promote.rolls import (
    LIVE_PHOTO,
    OTHER,
    RAW_ONLY,
    RAW_RENDERED,
    RENDERED_ONLY,
    ROLL,
    VIDEO,
    BuiltRoll,
    build_roll,
    tree,
)
from tests.retention.conftest import Clock, Guard, stages
from tests.support.decisions import store_old_reject, stored_decisions
from tests.upload.conftest import API_KEY, SERVER, FakeImmichGo

MARKED_KEEP = RAW_RENDERED
UNDECIDED = (RAW_ONLY, RENDERED_ONLY, LIVE_PHOTO)
OLD_REJECTS = (VIDEO, OTHER)
#: What the earlier release kept: the keep and the three shots nobody decided on.
KEPT = (MARKED_KEEP, *UNDECIDED)
MARKERS = {"READY", "UPLOADING", "UPLOADED", "FAILED"}


@pytest.fixture
def settings(settings: Settings, fake: FakeImmichGo) -> Settings:
    """The temporary dataset, pointed at the stand-in for immich-go."""
    return replace(settings, immich_go=str(fake.path), immich_server=SERVER, immich_api_key=API_KEY)


def approve_as_the_earlier_release_did(
    catalogue: Catalogue, built: BuiltRoll, *, reject_all: bool = False
) -> None:
    """The approving event of a release before ADR-0013 names no rule for undecided shots."""
    catalogue.record_event(
        "promote_approving",
        actor="promote",
        roll_id=built.roll.id,
        detail={"keep_all": False, "reject_all": reject_all},
    )
    catalogue.set_roll_state(built.roll.id, RollState.APPROVED, actor="promote")


def approved_before(settings: Settings, catalogue: Catalogue) -> BuiltRoll:
    """A roll the earlier release approved: one keep, three undecided, two old rejects.
    Its four shots that were not rejected wait in the outbox behind ``READY``."""
    built = build_roll(settings, catalogue, ROLL)
    catalogue.set_decision(built.shots[MARKED_KEEP].id, Decision.KEEP, actor="web")
    store_old_reject(settings, *(built.shots[key].id for key in OLD_REJECTS))
    approve_as_the_earlier_release_did(catalogue, built)

    result = promote_roll(catalogue, settings, ROLL)

    assert (result.shots_promoted, result.shots_not_kept) == (4, 2)
    waiting = tree(settings.outbox / ROLL)
    assert waiting.pop(READY_MARKER) is not None
    assert waiting == {path: built.contents[path] for path in built.paths_of(*KEPT)}
    return built


def record_the_upload_by_hand(settings: Settings, catalogue: Catalogue, built: BuiltRoll) -> None:
    """What the earlier release's clean upload left: the folder in ``30_done``, the kept
    files at ``uploaded`` and the roll ``uploaded``. Nothing archived, nothing closed."""
    folder = settings.outbox / ROLL
    (folder / READY_MARKER).unlink()
    folder.rename(settings.done / ROLL)
    for key in KEPT:
        catalogue.move_shot_files(built.shots[key].id, Stage.UPLOADED, actor="upload")
    catalogue.set_roll_state(built.roll.id, RollState.UPLOADED, actor="upload")


def decision_events(catalogue: Catalogue, built: BuiltRoll) -> int:
    return sum(
        event.action == "decision_changed" for event in catalogue.events(roll_id=built.roll.id)
    )


@pytest.mark.parametrize("left_at", ["approved", "uploaded", "closed"])
def test_a_roll_approved_before_keeps_its_undecided_shots_to_the_end(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    clock: Clock,
    guard: Guard,
    left_at: str,
) -> None:
    built = approved_before(settings, catalogue)
    kept = {path: built.contents[path] for path in built.paths_of(*KEPT)}
    rejected = {path: built.contents[path] for path in built.paths_of(*OLD_REJECTS)}
    assert len(kept) + len(rejected) == len(built.contents)

    if left_at == "approved":
        # The upload, the archive and the close all run in this release.
        upload_roll(catalogue, settings, ROLL)
        assert len(fake.calls) == 1
        assert set(fake.calls[0]["files"]) - MARKERS == set(kept)
    else:
        record_the_upload_by_hand(settings, catalogue, built)
        # ``upload`` on an uploaded roll finishes its archive and its close.
        upload_roll(catalogue, settings, ROLL)
        assert fake.calls == []
    if left_at == "closed":
        # Closed already when this release first sees it: a sweep on the day changes nothing.
        before = tree(settings.photos_root)
        sweep_module.sweep(catalogue, settings)
        assert tree(settings.photos_root) == before

    # The four shots that were not rejected are in the library, byte for byte, and only
    # the two old rejects are set aside.
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    library = tree(settings.library)
    assert sorted(library.values()) == sorted(kept.values())
    assert tree(settings.rejected) == {f"{ROLL}/{path}": data for path, data in rejected.items()}
    now = stages(catalogue, built)
    assert {path for path, stage in now.items() if stage is Stage.ARCHIVED} == set(kept)
    assert {path for path, stage in now.items() if stage is Stage.SET_ASIDE} == set(rejected)
    # No decision was rewritten: the undecided rows and the old rejects are as stored.
    assert stored_decisions(settings, built.roll.id) == {
        MARKED_KEEP: "keep",
        **dict.fromkeys(UNDECIDED, "undecided"),
        **dict.fromkeys(OLD_REJECTS, "reject"),
    }
    assert decision_events(catalogue, built) == 1  # the reviewer's one keep

    clock.advance(REJECT_RETENTION - timedelta(days=1))
    sweep_module.sweep(catalogue, settings)
    assert len(tree(settings.rejected)) == len(rejected)

    clock.advance(timedelta(days=1))
    swept = sweep_module.sweep(catalogue, settings)

    assert len(swept.deleted) == len(rejected)
    assert tree(settings.rejected) == {}
    assert tree(settings.library) == library
    [retired] = catalogue.list_retired_rolls()
    assert (retired.files_archived, retired.files_deleted) == (len(kept), len(rejected))
    assert guard.runs == (3 if left_at == "closed" else 2)


def test_a_roll_with_nothing_kept_before_is_closed_and_swept_as_before(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo, clock: Clock
) -> None:
    """Every shot holds an old ``reject`` and the earlier release's ``--reject-all``
    confirmed it. No new confirmation is asked for and no file reaches the library."""
    built = build_roll(settings, catalogue, ROLL)
    store_old_reject(settings, *(shot.id for shot in built.shots.values()))
    approve_as_the_earlier_release_did(catalogue, built, reject_all=True)
    result = promote_roll(catalogue, settings, ROLL)
    assert result.status is PromoteStatus.NOTHING_TO_UPLOAD
    assert catalogue.get_roll(ROLL).state is RollState.NOTHING_KEPT

    closing = sweep_module.sweep(catalogue, settings)  # the sweep closes what can be closed

    assert [each.roll_name for each in closing.closed] == [ROLL]
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    assert tree(settings.rejected) == {
        f"{ROLL}/{path}": data for path, data in built.contents.items()
    }
    assert tree(settings.library) == {}
    assert set(stored_decisions(settings, built.roll.id).values()) == {"reject"}
    assert decision_events(catalogue, built) == 0
    assert fake.calls == []

    clock.advance(REJECT_RETENTION - timedelta(days=1))
    sweep_module.sweep(catalogue, settings)
    assert len(tree(settings.rejected)) == len(built.contents)
    clock.advance(timedelta(days=1))
    sweep_module.sweep(catalogue, settings)

    assert tree(settings.rejected) == {}
    assert tree(settings.library) == {}
    [retired] = catalogue.list_retired_rolls()
    assert (retired.files_archived, retired.files_deleted) == (0, len(built.contents))
