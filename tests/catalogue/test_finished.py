"""The store's part of the finished photos: which are due, and what may follow what."""

from __future__ import annotations

import sqlite3
import zlib
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from image_roll.catalogue.edit import Crop, Edit
from image_roll.catalogue.finished import (
    PAUSES,
    Fault,
    FinishedPhoto,
    Frozen,
    FrozenOriginal,
    Lies,
    PackedLut,
    PhotoDraft,
    PhotoState,
)
from image_roll.catalogue.look import Look
from image_roll.catalogue.models import FileKind, Roll, RollState
from image_roll.catalogue.store import FINISHED_PHOTO_CHANGED, Catalogue, PhotoMovedOnError
from tests.catalogue.test_store import draft

NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
SHA1 = "a" * 40
LUT = PackedLut.of(b"a LUT")
FROZEN = Frozen(
    edit=Edit(preset="Warm", exposure=3, crop=Crop(0.1, 0.2, 0.3, 0.4), ratio="free"),
    reads="1" * 64,
    originals=(FrozenOriginal("1" * 64, "A.RAF", FileKind.RAW),),
    look=Look(shadows=10),
    rule={"light": {"middle": 1.0}},
    recipe="a recipe",
    lies=Lies((10, 20), True, (3, 4), (0.0, 0.1, 0.9, 0.8)),
    rating=5,
    capture_time=datetime(2026, 12, 1, 23, 30, 15, 250000),
    utc_offset=-210,
    make="Demo",
    model="Demo Camera",
)


def photo_draft(shot: str = "A", lut: PackedLut | None = LUT) -> PhotoDraft:
    return PhotoDraft(shot, "edited-A.jpg", FROZEN, lut)


def approved(catalogue: Catalogue, name: str, *drafts: PhotoDraft) -> Roll:
    roll = catalogue.create_roll(name, "test", [draft(name)], actor="test")
    return catalogue.approve_roll(roll.id, lambda _: drafts, actor="promote")


@pytest.fixture
def catalogue(tmp_path: Path) -> Iterator[Catalogue]:
    with Catalogue.open(tmp_path / "catalogue.db") as opened:
        yield opened


@pytest.fixture
def photo(catalogue: Catalogue) -> FinishedPhoto:
    approved(catalogue, "r", photo_draft())
    [frozen] = catalogue.finished_photos("r")
    return frozen


def set_state(catalogue: Catalogue, name: str, state: str) -> None:
    with closing(sqlite3.connect(catalogue.path, autocommit=True)) as plain:
        plain.execute("UPDATE rolls SET state = ? WHERE name = ?", (state, name))


def test_what_is_frozen_comes_back_as_it_was(catalogue: Catalogue, photo: FinishedPhoto) -> None:
    assert photo.frozen == FROZEN
    assert (photo.roll, photo.shot, photo.name) == ("r", "A", "edited-A.jpg")
    assert photo.lut_sha256 is not None
    assert catalogue.finished_lut(photo.lut_sha256).content() == b"a LUT"


def test_a_lut_is_kept_once(catalogue: Catalogue) -> None:
    approved(catalogue, "r", photo_draft("A"), photo_draft("B"), photo_draft("C", None))
    approved(catalogue, "s", photo_draft("A"))
    with closing(sqlite3.connect(catalogue.path)) as plain:
        assert plain.execute("SELECT count(*) FROM finished_luts").fetchall() == [(1,)]


def test_a_damaged_lut_is_never_used() -> None:
    for packed in (b"nothing", zlib.compress(b"another")):
        with pytest.raises(ValueError, match="damaged"):
            replace(LUT, packed=packed).content()


def test_a_second_approval_freezes_nothing_more(catalogue: Catalogue, photo: FinishedPhoto) -> None:
    def never(roll: Roll) -> Sequence[PhotoDraft]:
        raise AssertionError

    again = catalogue.approve_roll(catalogue.get_roll("r").id, never, actor="promote")
    assert again.state is RollState.APPROVED


def test_the_event_of_an_approval_is_none_that_the_store_writes_itself(
    catalogue: Catalogue,
) -> None:
    """The log would hold a change that nobody made."""
    roll = catalogue.create_roll("r", "test", [draft("r")], actor="test")
    with pytest.raises(ValueError, match="cannot be recorded"):
        catalogue.approve_roll(
            roll.id, lambda _: [], actor="promote", event=(FINISHED_PHOTO_CHANGED, {})
        )
    assert catalogue.get_roll("r").state is not RollState.APPROVED


def test_a_photo_is_due_once_its_roll_is_closed_or_has_left(
    catalogue: Catalogue, photo: FinishedPhoto
) -> None:
    def due(*, made: bool = False, at: datetime = NOW) -> list[int]:
        return [each.id for each in catalogue.due_photos(at, made=made)]

    for state in ("approved", "uploaded"):
        set_state(catalogue, "r", state)
        assert due() == []
    set_state(catalogue, "r", "closed")
    assert (due(), due(made=True)) == ([photo.id], [])
    catalogue.photo_made(photo.id, SHA1, actor="test")
    assert (due(), due(made=True)) == ([], [photo.id])
    catalogue.photo_failed(photo.id, Fault.NO_ANSWER, "No.", now=NOW, actor="test")
    assert due(made=True) == [] == due(at=NOW + PAUSES[0])
    assert due(made=True, at=NOW + PAUSES[0]) == [photo.id]


def test_the_pauses_grow_and_start_over_after_a_success(
    catalogue: Catalogue, photo: FinishedPhoto
) -> None:
    def pause() -> timedelta | None:
        failed = catalogue.photo_failed(photo.id, Fault.DISK, "No.", now=NOW, actor="test")
        return None if failed.next_try_at is None else failed.next_try_at - NOW

    assert [pause() for _ in range(5)] == [*PAUSES, PAUSES[-1]]
    catalogue.photo_made(photo.id, SHA1, actor="test")
    assert pause() == PAUSES[0]
    stays = catalogue.photo_failed(photo.id, Fault.IN_TRASH, "No.", now=NOW, actor="test")
    assert stays.next_try_at is None


@pytest.mark.parametrize(
    ("state", "change"),
    [
        ("waiting", lambda c, id: c.photo_in_immich(id, "x", actor="test")),
        ("waiting", lambda c, id: c.photo_file_gone(id, actor="test")),
        ("waiting", lambda c, id: c.refreeze_photo(id, FROZEN, LUT, actor="test")),
        ("made", lambda c, id: c.photo_made(id, SHA1, actor="test")),
        ("in_immich", lambda c, id: c.photo_file_gone(id, actor="test")),
        ("in_immich", lambda c, id: c.photo_in_immich(id, "y", actor="test")),
    ],
)
def test_a_change_from_another_state_is_refused_and_told(
    catalogue: Catalogue,
    photo: FinishedPhoto,
    state: str,
    change: Callable[[Catalogue, int], object],
) -> None:
    if state != "waiting":
        catalogue.photo_made(photo.id, SHA1, actor="test")
    if state == "in_immich":
        catalogue.photo_in_immich(photo.id, "x", actor="test")
    before, events = catalogue.finished_photo(photo.id), len(catalogue.events())
    with pytest.raises(PhotoMovedOnError, match=f"it is '{state}'"):
        change(catalogue, photo.id)
    assert (catalogue.finished_photo(photo.id), len(catalogue.events())) == (before, events)


def test_every_change_of_state_is_one_event(catalogue: Catalogue, photo: FinishedPhoto) -> None:
    catalogue.photo_started(photo.id)
    catalogue.photo_made(photo.id, SHA1, actor="maker")
    catalogue.note_sha1s(photo.id, {"1" * 64: "b" * 40})
    catalogue.photo_file_gone(photo.id, actor="sender")
    catalogue.photo_failed(photo.id, Fault.RECIPE, "Why.", now=NOW, actor="maker")
    catalogue.refreeze_photo(photo.id, replace(FROZEN, recipe="new"), None, actor="someone")
    catalogue.photo_made(photo.id, SHA1, actor="maker")
    done = catalogue.photo_in_immich(photo.id, "x", actor="sender")
    events = [each for each in catalogue.events() if each.action == FINISHED_PHOTO_CHANGED]
    assert [(each.new, each.actor) for each in events] == [
        ("waiting", "promote"),
        ("made", "maker"),
        ("waiting", "sender"),
        ("failed", "maker"),
        ("waiting", "someone"),
        ("made", "maker"),
        ("in_immich", "sender"),
    ]
    assert events[3].detail["why"] == "Why."
    assert events[4].detail["recipe"] == ["a recipe", "new"]
    assert (done.state, done.sha1s) == (PhotoState.IN_IMMICH, {"1" * 64: "b" * 40})
    assert (done.frozen.recipe, done.lut_sha256, done.starts) == ("new", None, 0)


@pytest.mark.parametrize(
    ("damage", "is_lost"),
    [
        ("frozen = '{}'", True),
        ("frozen = json_set(frozen, '$.reads', 'x')", True),
        ("frozen = json_set(frozen, '$.originals', 5)", True),
        ("frozen = json_set(frozen, '$.capture_time', 'soon')", True),
        ("frozen = json_set(frozen, '$.capture_time', 5)", True),
        ("frozen = json_set(frozen, '$.originals[0].name', 5)", True),
        ("frozen = json_set(frozen, '$.originals[0].name', '')", True),
        ("frozen = json_set(frozen, '$.originals[0].kind', 'video')", True),
        ("frozen = json_set(frozen, '$.originals[0].more', 1)", True),
        ("frozen = json_set(frozen, '$.rule', 5)", True),
        ("frozen = json_set(frozen, '$.rule', json('{\"light\": 5}'))", True),
        ('frozen = json_set(frozen, \'$.rule\', json(\'{"light": {"middle": "x"}}\'))', True),
        ("frozen = json_set(frozen, '$.recipe', 5)", True),
        ("frozen = json_set(frozen, '$.lies', json('[1]'))", True),
        ("frozen = json_set(frozen, '$.lies.measured', 1)", True),
        ("frozen = json_set(frozen, '$.lies.raw_size', json('[1]'))", True),
        ("frozen = json_set(frozen, '$.lies.raw_size', 'xy')", True),
        ("frozen = json_set(frozen, '$.lies.raw_size', json('[1, 0]'))", True),
        ("frozen = json_set(frozen, '$.lies.camera_size', json('[1, 2, 3]'))", True),
        ("frozen = json_set(frozen, '$.lies.place', json('[0, 0, 1]'))", True),
        ("frozen = json_set(frozen, '$.lies.place', json('[0, 0, 1, true]'))", True),
        ("frozen = json_set(frozen, '$.lies.place', json('[0, 0, 1, 1e999]'))", True),
        (f"frozen = json_set(frozen, '$.lies.place', json('[0, 0, 1, {'9' * 400}]'))", True),
        ("frozen = json_set(frozen, '$.rating', 'x')", True),
        ("frozen = json_set(frozen, '$.rating', 6)", True),
        ("frozen = json_set(frozen, '$.utc_offset', 1440)", True),
        ("frozen = json_set(frozen, '$.make', 5)", True),
        ("frozen = json_set(frozen, '$.model', json('[]'))", True),
        ("sha1s = '{\"a\": 5}'", False),
        ("approved_at = 'x'", False),
        ("changed_at = ''", False),
    ],
)
def test_a_damaged_row_is_told_and_the_others_are_as_they_were(
    catalogue: Catalogue, damage: str, is_lost: bool
) -> None:
    approved(catalogue, "r", photo_draft("A"), photo_draft("B"))
    set_state(catalogue, "r", "closed")
    whole = catalogue.finished_photos()[1]
    with closing(sqlite3.connect(catalogue.path, autocommit=True)) as plain:
        plain.execute(f"UPDATE finished_photos SET {damage} WHERE shot = 'A'")
    [damaged, other] = catalogue.finished_photos()
    # Without a time or a checksum of an original a photo can still be made as it was approved.
    assert (damaged.damaged, other.damaged, other) == (is_lost, False, whole)
    assert (damaged.roll, damaged.shot, damaged.name) == ("r", "A", "edited-A.jpg")
    assert catalogue.due_photos(NOW, made=False) == [damaged, other]
    failed = catalogue.photo_failed(damaged.id, Fault.NO_PICTURE, "No.", now=NOW, actor="test")
    assert (failed.state, failed.damaged) == (PhotoState.FAILED, is_lost)
    again = catalogue.retry_photos("r", recipe="a recipe", actor="test")
    assert [photo.shot for photo in again] == ([] if is_lost else ["A"])


def test_a_failure_of_immich_as_a_whole_is_no_failure_of_the_photo(
    catalogue: Catalogue, photo: FinishedPhoto
) -> None:
    set_state(catalogue, "r", "closed")
    catalogue.photo_made(photo.id, SHA1, actor="test")
    catalogue.photo_failed(photo.id, Fault.DISK, "No.", now=NOW, actor="test")
    events = len(catalogue.events())
    for hour in range(5):
        now = NOW + timedelta(hours=hour)
        failed = catalogue.photo_failed(
            photo.id, Fault.NO_ANSWER, "Away.", now=now, actor="test", its_own=False
        )
        # Due with the next run, and no longer pause than before.
        assert (failed.tries, failed.next_try_at) == (1, now)
        assert catalogue.due_photos(now, made=True) == [failed]
    # The same thing again is no change.
    assert len(catalogue.events()) == events + 1


def test_a_change_needs_an_actor(catalogue: Catalogue, photo: FinishedPhoto) -> None:
    with pytest.raises(ValueError, match="actor"):
        catalogue.photo_made(photo.id, SHA1, actor=" ")
    assert catalogue.finished_photo(photo.id).state is PhotoState.WAITING


def test_where_the_archived_files_are_is_told_for_many_at_once(catalogue: Catalogue) -> None:
    assert catalogue.library_copies(f"{number:064}" for number in range(1200)) == {}
