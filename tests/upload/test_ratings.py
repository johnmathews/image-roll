"""A rated roll from promote to the sweep (ADR-0022), with the fake immich-go and fake Immich.

The sidecars promote writes go to immich-go with the roll, are never asked about in the
checksum check, and the archive deletes them from ``30_done/<roll>/``: ``library/`` holds
the roll's catalogued files only. No catalogued file changes on the way.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from image_roll.catalogue.models import REJECT_RETENTION, Decision, FileKind, RollState, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.catalogue.xmp import rating_packet
from image_roll.config import Settings
from image_roll.promote.promote import promote_roll
from image_roll.retention import sweep as sweep_module
from image_roll.upload import archive as archive_module
from image_roll.upload.archive import archive_roll
from image_roll.upload.immich_go import upload_roll
from tests.promote.rolls import (
    LIVE_PHOTO,
    RAW_RENDERED,
    RENDERED_ONLY,
    VIDEO,
    BuiltRoll,
    Crash,
    build_roll,
    snapshot,
    tree,
)
from tests.promote.test_promote import crash_in
from tests.support.decisions import keep_all_but
from tests.upload.conftest import FakeImmichGo
from tests.upload.test_immich_go import asked

ROLL = "2026-12-01_test_01"
#: The sidecars promote writes for the stars below. The RAW+JPEG shot holds its own XMP.
GENERATED = {
    "DCIM/100TEST/IMG_0003.HEIC.xmp": rating_packet(3),
    "DCIM/100TEST/IMG_0004.HEIC.xmp": rating_packet(2),
}


def rated_roll(settings: Settings, catalogue: Catalogue) -> BuiltRoll:
    """Every shot but the video kept. Three keepers have stars, one of them its own XMP."""
    built = build_roll(settings, catalogue, ROLL)
    keep_all_but(catalogue, built.roll.id, (VIDEO,))
    stars = {RENDERED_ONLY: 3, LIVE_PHOTO: 2, RAW_RENDERED: 5}
    ids = {built.shots[key].id: rating for key, rating in stars.items()}
    catalogue.set_decisions(
        built.roll.id,
        [(shot_id, Decision.KEEP) for shot_id in ids],
        actor="web",
        action="decision_action",
        ratings=ids,
    )
    return built


def kept_contents(built: BuiltRoll) -> dict[str, bytes]:
    not_kept = built.paths_of(VIDEO)
    return {path: data for path, data in built.contents.items() if path not in not_kept}


def test_a_rated_roll_goes_through_upload_archive_close_and_sweep(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    built = rated_roll(settings, catalogue)
    inbox_before = snapshot(settings.inbox)
    promote_roll(catalogue, settings, ROLL)
    assert snapshot(settings.inbox) == inbox_before  # promote wrote nothing there
    kept = kept_contents(built)

    result = upload_roll(catalogue, settings, ROLL)

    # immich-go was given the roll's kept files and the two sidecars beside them.
    (call,) = fake.calls
    assert set(call["files"]) - set(call["markers"]) == set(kept) | set(GENERATED)
    # The check asked Immich about the kept files only: no sidecar, generated or not.
    assert sorted(asked(catalogue, built, fake)) == sorted(
        str(record.rel_path)
        for record in catalogue.list_files(roll_id=built.roll.id)
        if str(record.rel_path) in kept and record.kind is not FileKind.SIDECAR
    )
    assert result.not_in_immich == ()
    # The roll is closed, its kept files are in the library byte for byte, and only them.
    assert result.closed
    assert catalogue.get_roll(ROLL).state is RollState.CLOSED
    library = tree(settings.library)
    assert sorted(library.values()) == sorted(kept.values())
    assert not any(data in GENERATED.values() for data in library.values())
    assert not (settings.done / ROLL).exists()
    archived = [e for e in catalogue.events(roll_id=built.roll.id) if e.action == "roll_archived"]
    assert archived[-1].detail["sidecars_removed"] == len(GENERATED)
    assert archived[-1].detail["done_removed"] is True
    # Every catalogued file reads as it did at ingest, wherever it is now.
    for record in catalogue.list_files(roll_id=built.roll.id):
        if record.stage is Stage.ARCHIVED:
            assert record.library_path is not None
            where = settings.library / record.library_path
        else:
            where = settings.rejected / ROLL / record.rel_path
        assert where.read_bytes() == built.contents[str(record.rel_path)]
    # The keepers keep their stars in the catalogue.
    stars = {shot.key: shot.rating for shot in catalogue.list_shots(built.roll.id)}
    assert (stars[RENDERED_ONLY], stars[LIVE_PHOTO], stars[RAW_RENDERED]) == (3, 2, 5)
    assert tree(settings.rejected) == {
        f"{ROLL}/{path}": built.contents[path] for path in built.paths_of(VIDEO)
    }

    # 14 days on, the sweep deletes what was not kept and leaves the library alone.
    later = datetime.now(UTC) + REJECT_RETENTION + timedelta(hours=1)
    swept = sweep_module.sweep(catalogue, settings, clock=lambda: later)

    assert len(swept.deleted) == len(built.paths_of(VIDEO))
    assert tree(settings.rejected) == {}
    assert tree(settings.library) == library


def test_a_sidecar_that_is_not_promotes_stays_in_done_and_is_named(
    settings: Settings, catalogue: Catalogue, fake: FakeImmichGo
) -> None:
    """The archive deletes only the exact bytes promote writes, beside a catalogued file."""
    rated_roll(settings, catalogue)
    promote_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    edited = folder / "DCIM/100TEST/IMG_0002.DNG.xmp"
    edited.write_bytes(b"<x:xmpmeta>someone's edits</x:xmpmeta>")
    beside_nothing = folder / "DCIM/100TEST/IMG_0099.JPG.xmp"
    beside_nothing.write_bytes(rating_packet(4))

    result = upload_roll(catalogue, settings, ROLL)

    done = settings.done / ROLL
    assert result.closed
    assert sorted(path.relative_to(done).as_posix() for path in done.rglob("*.xmp")) == [
        "DCIM/100TEST/IMG_0002.DNG.xmp",
        "DCIM/100TEST/IMG_0099.JPG.xmp",
    ]
    assert "IMG_0002.DNG.xmp" in result.message
    assert "IMG_0099.JPG.xmp" in result.message
    assert not any((done / path).exists() for path in GENERATED)


def test_a_crash_before_the_tidy_leaves_the_sidecars_and_the_next_archive_removes_them(
    settings: Settings,
    catalogue: Catalogue,
    fake: FakeImmichGo,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    built = rated_roll(settings, catalogue)
    promote_roll(catalogue, settings, ROLL)
    with monkeypatch.context() as patch:
        crash_in(patch, archive_module, "_tidy_done")
        with pytest.raises(Crash):
            upload_roll(catalogue, settings, ROLL)
    done = settings.done / ROLL
    assert catalogue.get_roll(ROLL).state is RollState.UPLOADED
    assert tree(done) == GENERATED  # every kept file moved, the sidecars are left

    result = archive_roll(catalogue, settings, ROLL)

    assert result.done_removed
    assert result.left_in_done == ()
    assert not done.exists()
    assert sorted(tree(settings.library).values()) == sorted(kept_contents(built).values())
    archived = [e for e in catalogue.events(roll_id=built.roll.id) if e.action == "roll_archived"]
    assert archived[-1].detail["sidecars_removed"] == len(GENERATED)
