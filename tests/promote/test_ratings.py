"""Promote writes a rated keeper's stars into the outbox as XMP sidecars (ADR-0022).

The sidecars go into the staging copy, never beside an original, and a shot that holds an
XMP of its own gets none: the camera's is never overwritten.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any

import pytest

from image_roll.catalogue.models import Decision, RollState, Shot, ShotShape, Stage
from image_roll.catalogue.store import Catalogue
from image_roll.catalogue.xmp import StarPlan, rating_packet
from image_roll.config import Settings
from image_roll.promote import promote as promote_module
from image_roll.promote.promote import (
    READY_MARKER,
    OutboxConflictError,
    PromoteError,
    PromoteStatus,
    promote_roll,
)
from tests.promote.rolls import (
    LIVE_PHOTO,
    OTHER,
    RAW_ONLY,
    RAW_RENDERED,
    RENDERED_ONLY,
    ROLL,
    VIDEO,
    BuiltRoll,
    Crash,
    snapshot,
    stages,
    tree,
)
from tests.promote.test_promote import crash_in

#: The exiftool the metadata reader runs.
EXIFTOOL = os.environ.get("IMAGE_ROLL_EXIFTOOL", "exiftool")
#: The roll's own camera sidecar, catalogued with the RAW+JPEG shot.
CAMERA_XMP = "DCIM/100TEST/IMG_0001.RAF.xmp"


def rate(catalogue: Catalogue, built: BuiltRoll, ratings: dict[str, int | None]) -> None:
    """Keep these shots with these stars, as the review API does."""
    ids = {built.shots[key].id: rating for key, rating in ratings.items()}
    catalogue.set_decisions(
        built.roll.id,
        [(shot_id, Decision.KEEP) for shot_id in ids],
        actor="web",
        action="decision_action",
        ratings=ids,
    )


def outbox(settings: Settings) -> dict[str, bytes]:
    """The roll's folder in the outbox, ``READY`` left out."""
    found = tree(settings.outbox / ROLL)
    return {path: content for path, content in found.items() if path != READY_MARKER}


def promoted_event(catalogue: Catalogue) -> dict[str, Any]:
    (event,) = [event for event in catalogue.events() if event.action == "roll_promoted"]
    return dict(event.detail)


# --- what reaches the outbox ---------------------------------------------------------------


def test_each_file_of_a_rated_keeper_gets_a_sidecar_with_its_stars_in_the_outbox(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    rate(catalogue, kept_roll, {RAW_ONLY: 5, RENDERED_ONLY: 3, LIVE_PHOTO: 2, VIDEO: 1, OTHER: 4})

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert outbox(settings) == {
        **kept_roll.contents,
        "DCIM/100TEST/IMG_0002.DNG.xmp": rating_packet(5),
        "DCIM/100TEST/IMG_0003.HEIC.xmp": rating_packet(3),
        "DCIM/100TEST/IMG_0004.HEIC.xmp": rating_packet(2),  # and none for the Live Photo's MOV
        "DCIM/100TEST/MOV_0005.MP4.xmp": rating_packet(1),
        # The file of an unknown type gets none.
    }
    # The sidecars are no files of the roll: the counts and the stages are the files'.
    assert result.files_promoted == len(kept_roll.contents)
    assert set(stages(catalogue, kept_roll).values()) == {Stage.PROMOTED}
    detail = promoted_event(catalogue)
    assert (detail["sidecars_written"], detail["stars_not_sent"]) == (4, [])
    assert "Immich gets no stars" not in result.message


def test_a_keeper_without_stars_gets_no_sidecar(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    promote_roll(catalogue, settings, ROLL)

    assert outbox(settings) == kept_roll.contents
    assert promoted_event(catalogue)["sidecars_written"] == 0


@pytest.mark.requires_exiftool
def test_exiftool_reads_the_stars_back_from_the_sidecar(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    """Immich reads a sidecar's tags with exiftool. The sidecar is valid XMP to it."""
    rate(catalogue, kept_roll, {RENDERED_ONLY: 3, RAW_ONLY: 5})

    promote_roll(catalogue, settings, ROLL)

    folder = settings.outbox / ROLL / "DCIM/100TEST"
    read = subprocess.run(
        [
            EXIFTOOL,
            *("-json", "-G1", "-n", "-XMP-xmp:Rating", "-FileType", "-validate"),
            *(str(folder / name) for name in ("IMG_0003.HEIC.xmp", "IMG_0002.DNG.xmp")),
        ],
        capture_output=True,
        check=True,
        text=True,
    )
    tags = {Path(each["SourceFile"]).name: each for each in json.loads(read.stdout)}
    assert tags["IMG_0003.HEIC.xmp"]["XMP-xmp:Rating"] == 3
    assert tags["IMG_0002.DNG.xmp"]["XMP-xmp:Rating"] == 5
    assert {each["File:FileType"] for each in tags.values()} == {"XMP"}
    assert {each["ExifTool:Validate"] for each in tags.values()} == {"0 0 0"}


def test_the_inbox_is_identical_after_promoting_a_rated_roll(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    rate(catalogue, kept_roll, {RAW_RENDERED: 4, RENDERED_ONLY: 3, VIDEO: 5})
    before = snapshot(settings.inbox)

    promote_roll(catalogue, settings, ROLL)

    assert snapshot(settings.inbox) == before
    assert not any(path.name.endswith(".HEIC.xmp") for path in settings.inbox.rglob("*"))
    assert "DCIM/100TEST/IMG_0003.HEIC.xmp" in outbox(settings)  # and the promote did write


def test_a_shot_with_its_own_xmp_keeps_it_untouched_and_goes_without_stars(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    rate(catalogue, kept_roll, {RAW_RENDERED: 4, RENDERED_ONLY: 2})

    result = promote_roll(catalogue, settings, ROLL)

    now = outbox(settings)
    # The camera's sidecar is the catalogued copy, byte for byte, and nothing joins it.
    assert now[CAMERA_XMP] == kept_roll.contents[CAMERA_XMP]
    assert "DCIM/100TEST/IMG_0001.JPG.xmp" not in now
    assert "DCIM/100TEST/IMG_0001.RAF.xmp.xmp" not in now
    assert now["DCIM/100TEST/IMG_0003.HEIC.xmp"] == rating_packet(2)
    assert promoted_event(catalogue)["stars_not_sent"] == [RAW_RENDERED]
    assert "1 rated shot holds an XMP sidecar of its own" in result.message
    assert "IMG_0001" in result.message
    assert "Immich gets no stars for it" in result.message


def test_the_message_names_five_shots_with_their_own_xmp_and_counts_the_rest() -> None:
    own = tuple(
        Shot(number, 1, f"DCIM/100TEST/IMG_{number:04d}", ShotShape.RAW_RENDERED, Decision.KEEP)
        for number in range(1, 8)
    )

    several = promote_module._stars_sentence(StarPlan(own_sidecar=own))

    assert "7 rated shots hold an XMP sidecar of their own" in several
    assert "Immich gets no stars for them: IMG_0001, IMG_0002, IMG_0003, IMG_0004, IMG_0005" in (
        several
    )
    assert "and 2 more. Set their stars in Immich after the upload." in several
    assert "IMG_0006" not in several
    assert promote_module._stars_sentence(StarPlan()) == ""


def test_a_sidecar_is_never_written_over_a_file_that_is_there(
    settings: Settings, tmp_path: Path
) -> None:
    """The create fails when the name is taken: nothing is ever replaced."""
    staged = tmp_path / "staged"
    (staged / "A").mkdir(parents=True)
    taken = staged / "A/S1.JPG.xmp"
    taken.write_bytes(b"the camera's own")

    with pytest.raises(PromoteError) as caught:
        promote_module._write_sidecars(
            staged, {PurePosixPath("A/S1.JPG.xmp"): rating_packet(3)}, ROLL
        )

    assert taken.read_bytes() == b"the camera's own"
    assert str(taken) in caught.value.message
    assert caught.value.hint


# --- stars frozen with the decisions -------------------------------------------------------


def test_stars_changed_while_the_copy_runs_are_what_reaches_the_outbox(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The copy runs before the approval, so the stars are read once they are frozen."""
    rate(catalogue, kept_roll, {RENDERED_ONLY: 2})
    real = promote_module._sync_tree
    changed: list[bool] = []

    def owner_changes_the_stars(root: Path) -> None:
        if not changed:
            changed.append(True)
            with Catalogue.open(settings.catalogue_db) as other:
                rate(other, kept_roll, {RENDERED_ONLY: 5, RAW_ONLY: 1})
        real(root)

    monkeypatch.setattr(promote_module, "_sync_tree", owner_changes_the_stars)

    promote_roll(catalogue, settings, ROLL)

    assert changed
    now = outbox(settings)
    assert now["DCIM/100TEST/IMG_0003.HEIC.xmp"] == rating_packet(5)
    assert now["DCIM/100TEST/IMG_0002.DNG.xmp"] == rating_packet(1)


# --- a rerun after a crash -----------------------------------------------------------------


def crash_before_ready(
    settings: Settings, catalogue: Catalogue, monkeypatch: pytest.MonkeyPatch
) -> Path:
    with monkeypatch.context() as patch:
        crash_in(patch, promote_module, "_write_ready")
        with pytest.raises(Crash):
            promote_roll(catalogue, settings, ROLL)
    folder = settings.outbox / ROLL
    assert not (folder / READY_MARKER).exists()
    assert catalogue.get_roll(ROLL).state is RollState.APPROVED
    return folder


def test_a_rerun_after_the_rename_accepts_the_sidecars_and_finishes(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate(catalogue, kept_roll, {RENDERED_ONLY: 3})
    folder = crash_before_ready(settings, catalogue, monkeypatch)
    before = outbox(settings)
    assert before["DCIM/100TEST/IMG_0003.HEIC.xmp"] == rating_packet(3)

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert (folder / READY_MARKER).is_file()
    assert outbox(settings) == before
    assert not [e for e in catalogue.events() if e.action == "promote_restarted"]


@pytest.mark.parametrize("damage", ["removed", "changed"])
def test_a_sidecar_lost_or_changed_before_ready_is_written_again_by_a_rerun(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    rate(catalogue, kept_roll, {RENDERED_ONLY: 3, VIDEO: 4})
    folder = crash_before_ready(settings, catalogue, monkeypatch)
    sidecar = folder / "DCIM/100TEST/MOV_0005.MP4.xmp"
    if damage == "removed":
        sidecar.unlink()
    else:
        sidecar.write_bytes(rating_packet(1))

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert sidecar.read_bytes() == rating_packet(4)
    restarted = [e for e in catalogue.events() if e.action == "promote_restarted"]
    assert [event.detail for event in restarted] == [{"cleared": ["outbox"]}]


def test_a_sidecar_that_cannot_be_read_is_not_taken_for_promote_s_own(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Promote removes from an unmarked folder only what it can show is its own."""
    rate(catalogue, kept_roll, {RENDERED_ONLY: 3})
    folder = crash_before_ready(settings, catalogue, monkeypatch)
    sidecar = folder / "DCIM/100TEST/IMG_0003.HEIC.xmp"
    sidecar.chmod(0)
    before = sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))

    with pytest.raises(OutboxConflictError) as refused:
        promote_roll(catalogue, settings, ROLL)

    assert "DCIM/100TEST/IMG_0003.HEIC.xmp" in str(refused.value)
    assert sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*")) == before
    sidecar.chmod(0o644)
    assert sidecar.read_bytes() == rating_packet(3)


def test_a_sidecar_where_none_belongs_before_ready_is_cleared_by_a_rerun(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = crash_before_ready(settings, catalogue, monkeypatch)
    stray = folder / "DCIM/100TEST/IMG_0002.DNG.xmp"
    stray.write_bytes(rating_packet(5))  # what promote writes, for a shot with no stars

    promote_roll(catalogue, settings, ROLL)

    assert not stray.exists()
    assert outbox(settings) == kept_roll.contents


def test_an_xmp_that_is_not_ours_in_an_unmarked_outbox_folder_is_refused_and_kept(
    settings: Settings,
    catalogue: Catalogue,
    kept_roll: BuiltRoll,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    folder = crash_before_ready(settings, catalogue, monkeypatch)
    (folder / "DCIM/100TEST/IMG_0001.RAF").unlink()  # incomplete, so a rerun would rebuild it
    stranger = folder / "DCIM/100TEST/IMG_0003.HEIC.xmp"
    stranger.write_bytes(b"<x:xmpmeta>someone's edits</x:xmpmeta>")
    before = snapshot(folder)

    with pytest.raises(OutboxConflictError) as caught:
        promote_roll(catalogue, settings, ROLL)

    assert "IMG_0003.HEIC.xmp" in caught.value.message
    assert snapshot(folder) == before


def test_a_roll_under_review_with_a_leftover_folder_of_its_files_and_sidecars_starts_again(
    settings: Settings, catalogue: Catalogue, kept_roll: BuiltRoll
) -> None:
    folder = settings.outbox / ROLL
    (folder / "DCIM/100TEST").mkdir(parents=True)
    (folder / "DCIM/100TEST/IMG_0003.HEIC").write_bytes(b"a stale copy")
    (folder / "DCIM/100TEST/IMG_0003.HEIC.xmp").write_bytes(rating_packet(2))
    rate(catalogue, kept_roll, {RENDERED_ONLY: 4})

    result = promote_roll(catalogue, settings, ROLL)

    assert result.status is PromoteStatus.PROMOTED
    assert outbox(settings)["DCIM/100TEST/IMG_0003.HEIC.xmp"] == rating_packet(4)
    restarted = [e for e in catalogue.events() if e.action == "promote_restarted"]
    assert [event.detail for event in restarted] == [{"cleared": ["outbox"]}]
